const keyInput = document.getElementById("private-key");
const loadButton = document.getElementById("load-archive");
const statusEl = document.getElementById("archive-status");
const entriesEl = document.getElementById("entries");
const collectionCount = document.getElementById("collection-count");
const searchInput = document.getElementById("search-entries");
const exportButton = document.getElementById("export-archive");
let unlockedEntries = [];

function makeText(tag, text, className) {
  const element = document.createElement(tag);
  if (className) element.className = className;
  element.textContent = text || "";
  return element;
}

function renderEntry(row, data) {
  const card = document.createElement("article");
  card.className = "memory-card";
  const date = new Date(row.created_at);
  card.append(makeText("p", `PAGE No. ${String(row.id).padStart(3, "0")}  ·  ${date.toLocaleString()}`, "eyebrow memory-date"));
  card.append(makeText("h2", data.answers?.name?.trim() || "A friend left a page", "memory-title"));
  const labels = {
    relationship: "How we know each other",
    first_memory: "The first memory",
    three_words: "Three words",
    song: "A song that reminds them of you",
    funny_moment: "A moment that still makes them laugh",
    admire: "Something they appreciate",
    advice: "A piece of advice",
    message: "Something they wanted to tell you",
    future: "Ten years from now"
  };
  for (const [key, label] of Object.entries(labels)) {
    const value = data.answers?.[key];
    if (!value || !String(value).trim()) continue;
    card.append(makeText("h3", label, "memory-question"));
    card.append(makeText("p", value, "answer"));
  }

  const photos = Array.isArray(data.photos) ? data.photos : [];
  const safePhotos = photos.filter(photo =>
    photo && typeof photo.data === "string" && /^data:image\/(jpeg|png|webp);base64,/i.test(photo.data)
  );
  if (safePhotos.length) {
    card.append(makeText("h3", "Photographs", "memory-question"));
    const gallery = document.createElement("div");
    gallery.className = "photo-gallery";
    safePhotos.forEach(photo => {
      const figure = document.createElement("figure");
      const image = document.createElement("img");
      image.src = photo.data;
      image.alt = "Photograph shared in this memory";
      const caption = document.createElement("figcaption");
      caption.textContent = photo.name || "A saved photograph";
      figure.append(image, caption);
      gallery.append(figure);
    });
    card.append(gallery);
  }
  return card;
}

function downloadReadableBackup() {
  if (!unlockedEntries.length) return;
  const backup = {
    application: "Dear Memories",
    backupVersion: 1,
    exportedAt: new Date().toISOString(),
    note: "This file contains decrypted, readable personal memories and embedded photo data. Keep it private.",
    entries: unlockedEntries
  };
  const blob = new Blob([JSON.stringify(backup, null, 2)], {type: "application/json"});
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = `dear-memories-readable-backup-${new Date().toISOString().slice(0, 10)}.json`;
  document.body.append(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(url);
}

function applySearch() {
  const query = searchInput.value.trim().toLocaleLowerCase();
  entriesEl.querySelectorAll(".memory-card").forEach(card => {
    card.hidden = query && !card.textContent.toLocaleLowerCase().includes(query);
  });
}

searchInput.addEventListener("input", applySearch);
exportButton.addEventListener("click", downloadReadableBackup);

loadButton.addEventListener("click", async () => {
  const file = keyInput.files?.[0];
  if (!file) {
    statusEl.textContent = "Choose your private-key.json file first.";
    return;
  }

  loadButton.disabled = true;
  exportButton.disabled = true;
  searchInput.disabled = true;
  entriesEl.replaceChildren();
  unlockedEntries = [];
  collectionCount.textContent = "Unlocking your collection…";
  statusEl.textContent = "Unlocking encrypted pages locally…";

  try {
    const privateKeyJson = JSON.parse(await file.text());
    if (!privateKeyJson.pkcs8) throw new Error("That doesn't look like your private-key.json file.");

    const response = await fetch("/api/admin/submissions", {cache: "no-store"});
    if (!response.ok) throw new Error(response.status === 401
      ? "Your archive session expired. Please log in again."
      : "Could not load the submissions.");
    const rows = await response.json();

    let failed = 0;
    for (const row of rows) {
      try {
        const data = await DearCrypto.decryptEnvelope(row.envelope, privateKeyJson);
        unlockedEntries.push({id: row.id, created_at: row.created_at, data});
        entriesEl.append(renderEntry(row, data));
      } catch (error) {
        failed++;
        console.error("Could not decrypt entry", row.id, error);
      }
    }

    collectionCount.textContent = `${unlockedEntries.length} ${unlockedEntries.length === 1 ? "memory" : "memories"} saved`;
    statusEl.textContent = rows.length === 0
      ? "No pages yet. Your first memory is waiting."
      : `${unlockedEntries.length} of ${rows.length} pages unlocked${failed ? ` · ${failed} could not be decrypted` : ""}.`;
    exportButton.disabled = unlockedEntries.length === 0;
    searchInput.disabled = unlockedEntries.length === 0;
    if (unlockedEntries.length === 0 && rows.length > 0) {
      collectionCount.textContent = "No pages unlocked";
      statusEl.textContent = "No pages could be decrypted. Check that you selected the matching private key.";
    }
  } catch (error) {
    collectionCount.textContent = "Your collection is locked";
    statusEl.textContent = error.message || "Could not unlock the archive.";
  } finally {
    loadButton.disabled = false;
  }
});
