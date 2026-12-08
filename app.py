
import os
import json
import hmac
import hashlib
import secrets
import time

from datetime import datetime, timezone, timedelta
from functools import wraps

from dotenv import load_dotenv
load_dotenv()

from flask import (
    Flask, render_template, request, jsonify, session,
    redirect, url_for, abort, send_from_directory
)
from werkzeug.security import check_password_hash

from sqlalchemy import (
    create_engine, MetaData, Table, Column, Integer, Text,
    Index, select, insert, delete, func
)

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, "database", "memories.db")
PUBLIC_KEY_PATH = os.path.join(BASE_DIR, "static", "public-key.json")

# Use Neon when DATABASE_URL exists; otherwise use local SQLite.
DATABASE_URL = os.environ.get("DATABASE_URL")

if DATABASE_URL:
    if DATABASE_URL.startswith("postgres://"):
        DATABASE_URL = DATABASE_URL.replace(
            "postgres://", "postgresql+psycopg://", 1
        )
    elif DATABASE_URL.startswith("postgresql://"):
        DATABASE_URL = DATABASE_URL.replace(
            "postgresql://", "postgresql+psycopg://", 1
        )
    engine = create_engine(DATABASE_URL, pool_pre_ping=True)
else:
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    engine = create_engine(
        f"sqlite:///{DB_PATH.replace(os.sep, '/')}",
        connect_args={"check_same_thread": False}
    )

metadata = MetaData()

submissions = Table(
    "submissions",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("created_at", Text, nullable=False),
    Column("envelope", Text, nullable=False),
)

request_limits = Table(
    "request_limits",
    metadata,
    Column("scope", Text, nullable=False),
    Column("client_hash", Text, nullable=False),
    Column("occurred_at", Integer, nullable=False),
)

Index(
    "idx_request_limits_lookup",
    request_limits.c.scope,
    request_limits.c.client_hash,
    request_limits.c.occurred_at,
)

metadata.create_all(engine)

app = Flask(__name__)
app.secret_key = os.environ.get("FLASK_SECRET_KEY")

if not app.secret_key:
    raise RuntimeError("Set FLASK_SECRET_KEY before starting the app.")

COOKIE_SECURE = os.environ.get("COOKIE_SECURE", "0") == "1"

app.config.update(
    MAX_CONTENT_LENGTH=20 * 1024 * 1024,
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Strict",
    SESSION_COOKIE_SECURE=COOKIE_SECURE,
    PERMANENT_SESSION_LIFETIME=timedelta(hours=8),
)


def rate_limit(scope, max_requests, window_seconds, methods=None):
    """Rate limiter storing a keyed hash, never the raw client address."""

    def decorator(fn):
        @wraps(fn)
        def wrapped(*args, **kwargs):
            if methods and request.method not in methods:
                return fn(*args, **kwargs)

            address = request.remote_addr or "unknown"

            client_hash = hmac.new(
                app.secret_key.encode("utf-8"),
                address.encode("utf-8"),
                hashlib.sha256,
            ).hexdigest()

            now = int(time.time())
            cutoff = now - window_seconds

            with engine.begin() as conn:
                conn.execute(
                    delete(request_limits).where(
                        request_limits.c.occurred_at < now - 7 * 86400
                    )
                )

                count = conn.execute(
                    select(func.count())
                    .select_from(request_limits)
                    .where(
                        request_limits.c.scope == scope,
                        request_limits.c.client_hash == client_hash,
                        request_limits.c.occurred_at >= cutoff,
                    )
                ).scalar_one()

                if count >= max_requests:
                    if request.path.startswith("/api/"):
                        return jsonify({
                            "error": "Too many attempts from this network. Please try again later."
                        }), 429

                    return render_template(
                        "error.html",
                        title="A little pause",
                        message="There have been too many attempts. Please wait a little and try again.",
                    ), 429

                conn.execute(
                    insert(request_limits).values(
                        scope=scope,
                        client_hash=client_hash,
                        occurred_at=now,
                    )
                )

            return fn(*args, **kwargs)

        return wrapped

    return decorator


def admin_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        if not session.get("admin"):
            return jsonify({"error": "Authentication required"}), 401
        return fn(*args, **kwargs)

    return wrapper


@app.after_request
def security_headers(response):
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Permissions-Policy"] = (
        "camera=(), microphone=(), geolocation=()"
    )
    response.headers["Cross-Origin-Opener-Policy"] = "same-origin"
    response.headers["X-Permitted-Cross-Domain-Policies"] = "none"
    response.headers["Cache-Control"] = "no-store"

    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; img-src 'self' data: blob:; "
        "style-src 'self'; script-src 'self'; font-src 'self'; "
        "connect-src 'self'; base-uri 'self'; object-src 'none'; "
        "form-action 'self'; frame-ancestors 'none'"
    )

    if COOKIE_SECURE:
        response.headers["Strict-Transport-Security"] = (
            "max-age=31536000; includeSubDomains"
        )

    return response


@app.route("/")
def home():
    return render_template("index.html")


@app.route("/slam")
def slam():
    return render_template("submit.html")


@app.route("/public-key.json")
def public_key():
    if not os.path.exists(PUBLIC_KEY_PATH):
        return jsonify({
            "error": "Public key not configured yet. Follow SETUP.md."
        }), 503

    return send_from_directory(
        os.path.dirname(PUBLIC_KEY_PATH),
        os.path.basename(PUBLIC_KEY_PATH),
        mimetype="application/json",
        max_age=0,
    )


@app.post("/api/submit")
@rate_limit("public-submission", max_requests=30, window_seconds=600)
def submit():
    if not request.is_json:
        return jsonify({
            "error": "Send an encrypted JSON submission."
        }), 400

    data = request.get_json(silent=True) or {}

    required = ("version", "wrappedKey", "iv", "ciphertext")

    if data.get("version") != 1 or any(
        not isinstance(data.get(key), str) or not data.get(key)
        for key in required[1:]
    ):
        return jsonify({
            "error": "Invalid encrypted submission."
        }), 400

    if any(len(data[key]) > 18_000_000 for key in required[1:]):
        return jsonify({"error": "Submission is too large."}), 413

    envelope = json.dumps(
        {key: data[key] for key in required},
        separators=(",", ":"),
    )

    with engine.begin() as conn:
        submission_id = conn.execute(
            insert(submissions)
            .values(
                created_at=datetime.now(timezone.utc).isoformat(),
                envelope=envelope,
            )
            .returning(submissions.c.id)
        ).scalar_one()

    return jsonify({"ok": True, "id": submission_id})


@app.route("/admin/login", methods=["GET", "POST"])
@rate_limit(
    "admin-login",
    max_requests=5,
    window_seconds=900,
    methods=("POST",),
)
def admin_login():
    if session.get("admin"):
        return redirect(url_for("admin"))

    if request.method == "POST":
        expected_hash = os.environ.get("ADMIN_PASSWORD_HASH", "")

        if not expected_hash:
            return "ADMIN_PASSWORD_HASH is not configured. See SETUP.md.", 500

        submitted_csrf = request.form.get("csrf", "")
        stored_csrf = session.get("login_csrf", "")

        if not stored_csrf or not secrets.compare_digest(
            submitted_csrf, stored_csrf
        ):
            abort(400)

        password = request.form.get("password", "")

        try:
            password_ok = check_password_hash(expected_hash, password)
        except (ValueError, TypeError):
            app.logger.exception("ADMIN_PASSWORD_HASH is malformed")
            return "The archive password configuration is invalid.", 500

        if password_ok:
            session.clear()
            session.permanent = True
            session["admin"] = True
            session["admin_csrf"] = secrets.token_urlsafe(32)
            return redirect(url_for("admin"))

        csrf = secrets.token_urlsafe(24)

        session["login_csrf"] = csrf

        return render_template(
            "login.html",
            csrf=csrf,
            error="That password didn't unlock the archive.",
        )

    csrf = secrets.token_urlsafe(24)
    session["login_csrf"] = csrf

    return render_template("login.html", csrf=csrf, error=None)


@app.post("/admin/logout")
def admin_logout():
    if not session.get("admin"):
        return redirect(url_for("admin_login"))

    submitted_csrf = request.form.get("csrf", "")
    stored_csrf = session.get("admin_csrf", "")

    if not stored_csrf or not secrets.compare_digest(
        submitted_csrf, stored_csrf
    ):
        abort(400)

    session.clear()
    return redirect(url_for("home"))


@app.route("/admin")
def admin():
    if not session.get("admin"):
        return redirect(url_for("admin_login"))

    return render_template(
        "archive.html",
        csrf=session.get("admin_csrf", ""),
    )


@app.get("/api/admin/submissions")
@admin_required
def admin_submissions():
    with engine.connect() as conn:
        rows = conn.execute(
            select(
                submissions.c.id,
                submissions.c.created_at,
                submissions.c.envelope,
            ).order_by(submissions.c.id.desc())
        ).mappings().all()

    return jsonify([
        {
            "id": row["id"],
            "created_at": row["created_at"],
            "envelope": json.loads(row["envelope"]),
        }
        for row in rows
    ])


@app.errorhandler(413)
def too_large(_error):
    return jsonify({
        "error": "Upload too large. Reduce the photo size and try again."
    }), 413


@app.errorhandler(400)
def bad_request(_error):
    return render_template(
        "error.html",
        title="That page didn't open",
        message="The request could not be verified. Go back and try again.",
    ), 400


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000, debug=False)
