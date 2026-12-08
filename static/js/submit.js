const form = document.getElementById("slam-form");
const button = document.getElementById("submit-button");
const statusEl = document.getElementById("status");
const photoInput = document.getElementById("photos");
const previewEl = document.getElementById("photo-preview");
const progressText = document.getElementById("progress-text");
const progressCount = document.getElementById("progress-count");
const progressBar = document.getElementById("progress-bar");
const progressFill = document.getElementById("progress-fill");
const trackedFields = Array.from(form.querySelectorAll("input[name], textarea[name]"));
let previewUrls = [];

function updateProgress() {
  const completed = trackedFields.filter(field => field.value.trim().length > 0).length;
  const total = trackedFields.length;
  progressCount.textContent = `${completed} / ${total}`;
  progressText.textContent = completed === 0
    ? "Your page is waiting to be filled"
    : completed === total ? "Your page is full of memories" : "Your page is taking shape";
  progressFill.style.width = `${(completed / total) * 100}%`;
  progressBar.setAttribute("aria-valuenow", String(completed));
}

trackedFields.forEach(field => field.addEventListener("input", updateProgress));

function clearPreviews() {
  previewUrls.forEach(url => URL.revokeObjectURL(url));
  previewUrls = [];
  previewEl.replaceChildren();
}

photoInput.addEventListener("change", () => {
  clearPreviews();
  const files = Array.from(photoInput.files || []);
  if (files.length > 2) {
    statusEl.textContent = "Please choose no more than two photographs.";
    photoInput.value = "";
    return;
  }
  if (files.some(file => !["image/jpeg", "image/png", "image/webp"].includes(file.type) || file.size > 4 * 1024 * 1024)) {
    statusEl.textContent = "Use JPG, PNG or WebP photographs, each no larger than 4 MB.";
    photoInput.value = "";
    return;
  }
  files.forEach(file => {
    const url = URL.createObjectURL(file);
    previewUrls.push(url);
    const figure = document.createElement("figure");
    const image = document.createElement("img");
    image.src = url;
    image.alt = "Selected photo preview";
    const caption = document.createElement("figcaption");
    caption.textContent = file.name;
    figure.append(image, caption);
    previewEl.append(figure);
  });
  statusEl.textContent = "";
});

function fileAsDataURL(file) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve({name: file.name, type: file.type, data: reader.result});
    reader.onerror = () => reject(new Error("Could not read one of the photographs."));
    reader.readAsDataURL(file);
  });
}

form.addEventListener("submit", async event => {
  event.preventDefault();
  if (!document.getElementById("consent").checked) {
    statusEl.textContent = "Please confirm the note before sealing your page.";
    return;
  }

  const photos = Array.from(photoInput.files || []);
  if (photos.length > 2 || photos.some(file =>
    !["image/jpeg", "image/png", "image/webp"].includes(file.type) || file.size > 4 * 1024 * 1024
  )) {
    statusEl.textContent = "Please check the photo limit: up to 2 JPG, PNG or WebP files, 4 MB each.";
    return;
  }

  button.disabled = true;
  statusEl.textContent = "Sealing your page securely…";
  try {
    const answers = {};
    trackedFields.forEach(field => { answers[field.name] = field.value.trim(); });
    const photoData = await Promise.all(photos.map(fileAsDataURL));
    const envelope = await DearCrypto.encryptObject({
      schema: 1,
      submittedAt: new Date().toISOString(),
      answers,
      photos: photoData
    });

    const response = await fetch("/api/submit", {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify(envelope)
    });
    const result = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(result.error || "Your page could not be submitted. Please try again.");

    form.reset();
    clearPreviews();
    updateProgress();
    statusEl.textContent = "Your page has been sealed. Thank you for leaving a memory.";
    statusEl.classList.add("status-success");
  } catch (error) {
    statusEl.textContent = error.message || "Something went wrong. Please try again.";
  } finally {
    button.disabled = false;
  }
});

updateProgress();
