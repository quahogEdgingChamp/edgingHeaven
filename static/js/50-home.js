/* ==========================================================================
   Start screen, covers and the glow behind pictures

   The start screen is where you left off, the modes used last and every mode
   by name. Covers are small stills made once per file. A blurred glow of the
   picture fills what would be black bars. Loaded last; nothing here runs
   before the page is ready.
   ========================================================================== */

const COVER_WIDTH = 480;
const COVERS_AT_ONCE = 4;
const covers = new Map(); // path -> promise of an object URL
const coverQueue = [];
let coversActive = 0;

/* ---- covers: a small still per file, made once ---- */

async function photoStill(path) {
  const image = new Image();
  image.src = mediaUrl(path);
  await image.decode();
  const width = Math.min(COVER_WIDTH, image.naturalWidth);
  const canvas = document.createElement("canvas");
  canvas.width = width;
  canvas.height = Math.max(1, Math.round((width * image.naturalHeight) / image.naturalWidth));
  canvas.getContext("2d").drawImage(image, 0, 0, canvas.width, canvas.height);
  return new Promise((resolve, reject) => canvas.toBlob((blob) => (blob ? resolve(blob) : reject(new Error("encode failed"))), "image/jpeg", 0.78));
}

async function makeCover(item) {
  const stored = await fetch(thumbUrl(item.path));
  if (stored.status === 200) return URL.createObjectURL(await stored.blob());
  if (stored.status !== 204) throw new Error("no cover");
  const video = item.kind === "video";
  const blob = await (video ? generateThumb(item.path) : photoStill(item.path));
  if (video || state.features.has("photo-stills")) {
    fetch(`/api/thumb?path=${encodeURIComponent(item.path)}`, { method: "POST", headers: { "Content-Type": "image/jpeg" }, body: blob }).catch(() => {});
  }
  return URL.createObjectURL(blob);
}

function pumpCovers() {
  while (coversActive < COVERS_AT_ONCE && coverQueue.length) {
    const { image, item } = coverQueue.shift();
    // Scrolled past or left before its turn: look again when it is next seen.
    if (!image.isConnected || state.locked || !image.getClientRects().length) continue;
    if (!covers.has(item.path)) covers.set(item.path, makeCover(item));
    coversActive += 1;
    covers.get(item.path)
      .then((url) => {
        if (!image.getClientRects().length) return;
        image.onload = () => image.classList.add("ready");
        image.src = url;
      })
      .catch(() => covers.delete(item.path))
      .finally(() => { coversActive -= 1; pumpCovers(); });
  }
}

const coverObserver = new IntersectionObserver((entries) => entries.forEach((entry) => {
  if (!entry.isIntersecting) return;
  coverObserver.unobserve(entry.target);
  coverQueue.push({ image: entry.target, item: entry.target.coverItem });
  pumpCovers();
}));

function cover(item) {
  const image = document.createElement("img");
  image.className = "m-cover";
  image.alt = "";
  image.decoding = "async";
  if (item) {
    image.coverItem = item;
    coverObserver.observe(image);
  }
  return image;
}

/* ---- which picture goes where: the same all day, new ones tomorrow ---- */

function dayPick(list, key) {
  if (!list.length) return null;
  let hash = 2166136261;
  for (const char of `${new Date().toDateString()}|${key}`) hash = Math.imul(hash ^ char.charCodeAt(0), 16777619);
  return list[(hash >>> 0) % list.length];
}

const homeLook = { poolsFor: "", pools: null };

function homePools() {
  const photos = (state.library.images || []).map((item) => ({ ...item, kind: "photo" }));
  const videos = (state.library.videos || []).map((item) => ({ ...item, kind: "video" }));
  const all = [...photos, ...videos];
  const kept = all.filter(isKept);
  const models = new Map();
  all.forEach((item) => {
    const name = (item.folder || "").split("/")[0];
    if (!name) return;
    const model = models.get(name) || { name, files: 0, photos: [], kept: [] };
    model.files += 1;
    if (item.kind === "photo") (isKept(item) ? model.kept : model.photos).push(item);
    models.set(name, model);
  });
  return {
    photos, videos, all, kept, models: [...models.values()],
    unkept: photos.filter((item) => !isKept(item)),
  };
}

function poolSignature() {
  const counts = state.library.counts || {};
  return [state.library.mediaDirectory, state.library.scanId, counts.images, counts.videos, counts.liked, counts.loved].join("|");
}

// Sorting 50,000 files takes a moment, so only when the library changed.
function currentPools() {
  const signature = poolSignature();
  if (!homeLook.pools || homeLook.poolsFor !== signature) {
    homeLook.poolsFor = signature;
    homeLook.pools = homePools();
  }
  return homeLook.pools;
}

// The pictures that suit a mode.
function modeCoverPool(mode) {
  const pools = currentPools();
  const group = MODE_GROUPS.find((entry) => entry.modes.includes(mode))?.label;
  const wanted = ["toktinder", "feed"].includes(mode) ? pools.videos
    : group === "Dangerous" ? pools.unkept
    : group === "Your best" || mode === "ranked" || mode === "duel" ? pools.kept.filter((item) => item.kind === "photo")
    : pools.photos;
  return wanted.length ? wanted : pools.all;
}

function modeCover(mode) {
  return dayPick(modeCoverPool(mode), mode);
}

/* ---- covers in pages ---- */

// A model's own face where there would only be initials or a number.
function faceFor(host, model) {
  const entry = currentPools().models.find((item) => item.name === model);
  const item = entry && dayPick(entry.kept.length ? entry.kept : entry.photos, model);
  if (!item) return;
  host.classList.add("has-face");
  host.append(cover(item));
}

// Hidden pages hold no pictures; coming back asks for them again. The covers
// are kept as small blobs, so that loads nothing.
function restCovers() {
  document.querySelectorAll(".mode-panel .m-cover").forEach((image) => {
    const shown = image.closest(".mode-panel").classList.contains("active");
    if (!shown && image.hasAttribute("src")) {
      image.onload = null;
      image.classList.remove("ready");
      image.removeAttribute("src");
    } else if (shown && image.coverItem && !image.hasAttribute("src")) coverObserver.observe(image);
  });
}

/* ---- the start screen: carry on, the modes used last, every mode ---- */

function paintResume(mode) {
  const card = MODE_CARDS.find((entry) => entry.mode === mode);
  el("resumeName").textContent = card.name;
  el("resumeStat").textContent = card.stat();
  el("continueButton").setAttribute("aria-label", `Carry on in ${card.name}`);
  const item = modeCover(mode);
  const still = cover(item);
  el("resumePicture").replaceChildren(still);
  // The small still first, the photo itself once it is here.
  if (item?.kind !== "photo") return;
  const full = Object.assign(new Image(), { alt: "", decoding: "async", className: "resume-full" });
  full.onload = () => full.classList.add("ready");
  full.src = mediaUrl(item.path);
  el("resumePicture").append(full);
}

function recentTile(mode) {
  const card = MODE_CARDS.find((entry) => entry.mode === mode);
  const tile = document.createElement("button");
  tile.type = "button";
  tile.className = "recent";
  tile.dataset.mode = mode;
  const picture = document.createElement("span");
  picture.className = "recent-picture";
  picture.append(cover(modeCover(mode)));
  const name = document.createElement("strong");
  name.textContent = card.name;
  const stat = document.createElement("small");
  stat.textContent = card.stat();
  tile.append(picture, name, stat);
  tile.addEventListener("click", () => setMode(mode));
  return tile;
}

function syncOverview() {
  restCovers();
  if (state.currentMode !== "home") {
    el("resumePicture").querySelector(".resume-full")?.remove();
    return;
  }
  if (!state.libraryReady) return;
  const files = countOf("images") + countOf("videos");
  el("homeEmpty").hidden = files > 0;
  el("homeTop").hidden = !files;
  if (files) {
    paintResume(state.settings.lastMode || "swipe");
    el("homeRecent").replaceChildren(...recentModes().map(recentTile));
  }
  el("homeModes").replaceChildren(...modeIndex());
}

/* ---- a glow of the picture behind the picture ---- */

function addGlow(host) {
  const canvas = document.createElement("canvas");
  canvas.className = "m-glow";
  canvas.width = canvas.height = 24;
  canvas.setAttribute("aria-hidden", "true");
  host.prepend(canvas);
  let painted = 0;
  const paint = (event) => {
    const media = event.target;
    if (!media.matches?.("img, video") || media.hidden || media.classList.contains("m-cover")) return;
    if (event.type === "timeupdate" && performance.now() - painted < 1500) return;
    painted = performance.now();
    try { canvas.getContext("2d").drawImage(media, 0, 0, 24, 24); } catch { /* not decodable yet */ }
  };
  ["load", "loadeddata", "timeupdate"].forEach((type) => host.addEventListener(type, paint, true));
}

document.addEventListener("DOMContentLoaded", () => {
  document.querySelectorAll(".swipe-card, .dangerous-card, .stream-stage, .duel-side").forEach(addGlow);
});
