# Dear Memories — setup and privacy guide

This application encrypts each friend's answers and photos in their browser before sending an encrypted envelope to your server. Your archive decrypts each envelope locally in your browser using your private key.

## Updating an existing installation

1. Stop Flask with `Ctrl + C`.
2. Make a copy of your current `database` folder and your `keys/private-key.json` file.
3. Extract the updated project ZIP into your existing `dear-memories` folder and allow the application files to be replaced.
4. Do **not** delete or replace `database/memories.db`, `static/public-key.json`, or `keys/private-key.json`.
5. Open the VS Code terminal in the project folder and run:

```powershell
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

The updated app uses the same envelope format and public/private key format as the previous version. Existing submissions should remain readable with the same private key.

## First-time setup

### 1. Requirements
- Windows 10/11
- Python 3.10 or newer
- A modern browser (Chrome, Edge, Firefox)

### 2. Create the environment

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

### 3. Generate your encryption keys

1. Open `tools/keygen.html` in your browser.
2. Click **Generate my keys**.
3. Put `public-key.json` in `static/`.
4. Put `private-key.json` in `keys/`.
5. Make at least two offline backups of `private-key.json`. Keep it separate from the hosted application.

Never share the private key, upload it to hosting, or commit it to Git. If you lose it, existing submissions cannot be decrypted.

### 4. Configure Flask and the archive password

Generate a Flask secret:

```powershell
$env:FLASK_SECRET_KEY = (python -c "import secrets; print(secrets.token_hex(32))")
```

Generate a password hash. This command hides the password while you type it and prints only the hash:

```powershell
$env:ADMIN_PASSWORD_HASH = (python -c "import getpass; from werkzeug.security import generate_password_hash; print(generate_password_hash(getpass.getpass('Choose archive password: ')))")
```

Both variables must be set in the same terminal session before starting Flask. When you open a new terminal, set them again.

### 5. Start locally

```powershell
python app.py
```

Open:
- Landing page: http://127.0.0.1:5000/
- Friend submission page: http://127.0.0.1:5000/slam
- Private archive login: http://127.0.0.1:5000/admin/login

The app creates `database/memories.db` automatically. The updated app also creates a `request_limits` table in that database for basic abuse controls. It stores a keyed hash of the client address, not the raw address.

## Archive and backups

- The archive's **Download readable backup** button creates a JSON file containing decrypted answers and embedded photos. This file is readable and sensitive; keep it in a protected location.
- The SQLite database contains encrypted submission envelopes. Stop Flask before copying `database/memories.db` so the SQLite WAL data is checkpointed.
- Keep two kinds of backups: the encrypted database and the private key. Store them separately.
- Periodically test that a backup can be restored and decrypted.

## Before sharing a public link

Do not expose Flask's built-in development server directly to the internet. Use a production WSGI server (Waitress is included) behind a correctly configured HTTPS reverse proxy or hosting platform. Enable `COOKIE_SECURE=1` only after HTTPS works end-to-end.

For production, set these environment variables in the hosting environment:
- `FLASK_SECRET_KEY`: a long random value unique to this installation
- `ADMIN_PASSWORD_HASH`: the Werkzeug password hash, not the raw password
- `COOKIE_SECURE=1`: only when HTTPS is enabled

The built-in rate limits are useful baseline controls, not a substitute for edge protection, monitoring, or a professionally reviewed deployment. If you expect a large number of friends to submit at once, tune the 30-submissions-per-10-minutes limit in `app.py` to suit your audience.

## Privacy and security limitations

- Answers and photo data are encrypted in the visitor's browser with AES-256-GCM. The generated AES key is wrapped using your RSA-OAEP public key.
- The server stores the encrypted envelope. The private key is read locally by your archive browser and is not uploaded by this application.
- The server/host can still observe connection metadata such as request time, approximate size and IP address through infrastructure logs. This application does not store raw client addresses in its rate-limit table, but the web server or hosting provider may log them.
- Client-side encryption depends on the JavaScript served by the website being genuine. A compromised host or altered JavaScript could undermine privacy. HTTPS, deployment integrity, code review and keeping the host secure matter.
- This is a personal project starter, not a professionally audited security product. Do not promise absolute anonymity or absolute privacy to contributors.
- Ask permission before including photos of other people. Friends should submit only information they are comfortable sharing with you.
