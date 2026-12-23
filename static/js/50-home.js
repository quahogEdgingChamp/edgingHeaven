/* ==========================================================================
   Overview, covers and the glow behind pictures

   The overview is made of your own pictures: one loved photo fills the top and
   tints the page, then shelves of covers. The mode picker wears the same
   covers, and the decks show a blurred glow of the picture instead of black
   bars. Loaded last; nothing here runs before the page is ready.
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

const homeLook = { signature: "", poolsFor: "", pools: null, hero: null };

function homePools() {
  const photos = (state.library.images || []).map((item) => ({ ...item, kind: "photo" }));
  const videos = (state.library.videos || []).map((item) => ({ ...item, kind: "video" }));
  const all = [...photos, ...videos];
  const kept = all.filter(isKept);
  const loved = kept.filter((item) => item.rating === "love");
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
    photos, videos, all, kept, loved, models: [...models.values()],
    unkept: photos.filter((item) => !isKept(item)),
    newest: [...all].sort((a, b) => (b.mtime || 0) - (a.mtime || 0)).slice(0, 24),
  };
}

function librarySignature() {
  const counts = state.library.counts || {};
  return [state.library.mediaDirectory, state.library.scanId, counts.images, counts.videos, counts.liked, counts.loved].join("|");
}

// Sorting 50,000 files takes a moment, so only when the library changed.
function currentPools() {
  const signature = librarySignature();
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

/* ---- pieces ---- */

function modeTile(mode) {
  const card = MODE_CARDS.find((entry) => entry.mode === mode);
  const tile = document.createElement("button");
  tile.type = "button";
  tile.className = "m-tile is-poster";
  tile.dataset.mode = mode;
  const name = document.createElement("span");
  name.className = "m-name";
  const stat = document.createElement("small");
  stat.textContent = card.stat();
  name.append(card.name, stat);
  tile.title = card.blurb;
  tile.append(cover(modeCover(mode)), name);
  tile.addEventListener("click", () => setMode(mode));
  return tile;
}

function fileTile(list, index) {
  const item = list[index];
  const tile = document.createElement("button");
  tile.type = "button";
  tile.className = "m-tile";
  tile.setAttribute("aria-label", `Open ${item.name}`);
  tile.append(cover(item));
  if (item.kind === "video") tile.append(Object.assign(document.createElement("span"), { className: "m-play" }));
  tile.addEventListener("click", () => {
    state.gallery.items = list;
    openLightbox(index);
  });
  return tile;
}

function modelTile(model) {
  const tile = document.createElement("button");
  tile.type = "button";
  tile.className = "m-model";
  const face = document.createElement("span");
  face.className = "m-face";
  face.append(cover(dayPick(model.kept.length ? model.kept : model.photos, model.name)));
  const name = document.createElement("b");
  name.textContent = model.name;
  tile.append(face, name);
  tile.addEventListener("click", () => openModelFromHome(model.name));
  return tile;
}

function openModelFromHome(name) {
  setMode("ranked");
  openModelPage(name);
}

function shelf(title, shape, tiles, more) {
  const section = document.createElement("section");
  section.className = "m-shelf";
  const head = document.createElement("div");
  head.className = "m-shelf-head";
  const heading = document.createElement("h3");
  heading.textContent = title;
  head.append(heading);
  if (more) {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "m-more";
    button.textContent = more.label;
    button.addEventListener("click", more.run);
    head.append(button);
  }
  const row = document.createElement("div");
  row.className = "m-row";
  row.dataset.shape = shape;
  row.append(...tiles);
  section.append(head, row);
  return section;
}

/* ---- the big picture, and the page taking its colour ---- */

function washFrom(image) {
  const canvas = document.createElement("canvas");
  canvas.width = canvas.height = 12;
  const context = canvas.getContext("2d", { willReadFrequently: true });
  // The lower half: that is what the page has to blend into.
  context.drawImage(image, 0, image.naturalHeight / 2, image.naturalWidth, image.naturalHeight / 2, 0, 0, 12, 12);
  const data = context.getImageData(0, 0, 12, 12).data;
  const sum = [0, 0, 0];
  for (let i = 0; i < data.length; i += 4) for (let c = 0; c < 3; c += 1) sum[c] += data[i + c];
  const average = sum.map((value) => value / 144);
  // Keep the hue, calm the rest: always dark (or light) enough for the text.
  const light = document.body.dataset.theme === "light";
  const mean = (average[0] + average[1] + average[2]) / 3 || 1;
  const base = light ? 226 : 34;
  return average.map((value) => Math.round(Math.max(light ? 205 : 14, Math.min(light ? 246 : 62, base + (value - mean) * (light ? 0.16 : 0.34))))).join(" ");
}

function pickHero() {
  const pools = homeLook.pools;
  const photos = (list) => list.filter((item) => item.kind === "photo");
  const list = [photos(pools.loved), photos(pools.kept), pools.photos].find((entry) => entry.length) || [];
  const others = list.filter((item) => item.path !== homeLook.hero?.path);
  homeLook.hero = (others.length ? others : list)[Math.floor(Math.random() * (others.length || list.length))] || null;
}

function paintHero() {
  const item = homeLook.hero;
  const files = homeLook.pools.all.length;
  const image = el("heroImage");
  el("homeHero").classList.toggle("no-picture", !item);
  el("heroOpen").hidden = el("heroNext").hidden = !item;
  el("continueButton").hidden = !files;
  const name = item ? (item.folder || "").split("/")[0] : "";
  const model = homeLook.pools.models.find((entry) => entry.name === name);
  el("heroModel").hidden = !model;
  el("heroTitle").textContent = name || (files ? "Your library" : "Your library is empty");
  el("heroMeta").textContent = model
    ? [model.kept.length && `${model.kept.length.toLocaleString()} kept`, `${model.files.toLocaleString()} files`].filter(Boolean).join(" · ")
    : files ? `${files.toLocaleString()} files` : "Choose a folder in Settings to begin.";
  image.classList.remove("ready");
  if (!item) {
    image.removeAttribute("src");
    document.documentElement.style.removeProperty("--wash");
    return;
  }
  image.onload = () => {
    image.classList.add("ready");
    document.documentElement.style.setProperty("--wash", washFrom(image));
  };
  image.src = mediaUrl(item.path);
}

function renderOverview() {
  el("heroOpen").addEventListener("click", () => {
    state.gallery.items = [homeLook.hero];
    openLightbox(0);
  });
  el("heroModel").addEventListener("click", () => openModelFromHome((homeLook.hero.folder || "").split("/")[0]));
  el("heroNext").addEventListener("click", () => { pickHero(); paintHero(); });
  const scroller = document.querySelector("#homeMode .home-scroll");
  // Past the picture, the header needs a ground of its own.
  scroller.addEventListener("scroll", () => {
    document.documentElement.classList.toggle("m-scrolled", scroller.scrollTop > el("homeHero").offsetHeight - 210);
  }, { passive: true });
}

/* ---- home ---- */

// Hidden pages hold no media. The covers are kept as small blobs, so coming
// back shows them again without loading anything.
function releaseHome() {
  document.querySelectorAll("#homeMode .m-cover[src]").forEach((image) => {
    image.onload = null;
    image.classList.remove("ready");
    image.removeAttribute("src");
  });
}

function restoreHome() {
  document.querySelectorAll("#homeMode .m-cover:not([src])").forEach((image) => {
    if (image.coverItem) coverObserver.observe(image);
  });
  if (homeLook.hero && !el("heroImage").hasAttribute("src")) paintHero();
}

function buildShelves() {
  const pools = homeLook.pools;
  const group = (label) => MODE_GROUPS.find((entry) => entry.label === label).modes;
  const loved = [...pools.loved].sort((a, b) => (b.mtime || 0) - (a.mtime || 0)).slice(0, 24);
  const models = [...pools.models].sort((a, b) => b.kept.length - a.kept.length || b.files - a.files);
  const tools = document.createElement("section");
  tools.className = "m-tools";
  tools.append(Object.assign(document.createElement("h3"), { textContent: "Library" }), ...group("Your library").map((mode) => {
    const card = MODE_CARDS.find((entry) => entry.mode === mode);
    const button = document.createElement("button");
    button.type = "button";
    button.dataset.mode = mode;
    const stat = document.createElement("span");
    stat.textContent = card.stat();
    button.append(card.name, stat);
    button.addEventListener("click", () => setMode(mode));
    return button;
  }));
  el("homeModes").replaceChildren(...[
    loved.length && shelf("Loved", "photo", loved.map((_, index) => fileTile(loved, index)), { label: "All", run: () => setMode("ranked") }),
    shelf("Sort", "wide", group("Sort & rate").map(modeTile)),
    shelf("Dangerous", "tall", group("Dangerous").map(modeTile)),
    models.length && shelf("Models", "model", models.map(modelTile), { label: `${models.length}`, run: () => setMode("ranked") }),
    shelf("Sit back", "square", group("Sit back").map(modeTile)),
    pools.newest.length && shelf("New", "photo", pools.newest.map((_, index) => fileTile(pools.newest, index)), { label: "All", run: () => setMode("gallery") }),
    shelf("Your best", "wide", group("Your best").map(modeTile)),
    tools,
  ].filter(Boolean));
}

function syncOverview() {
  if (finderLook) {
    syncFinder();
    return;
  }
  const last = MODE_CARDS.find((card) => card.mode === state.settings.lastMode) || MODE_CARDS[0];
  el("continueButton").innerHTML = '<svg aria-hidden="true" viewBox="0 0 14 14"><path d="M2 1v12l11-6z"/></svg>';
  el("continueButton").append(last.name);
  el("continueButton").setAttribute("aria-label", `Continue in ${last.name}`);
  if (state.currentMode !== "home") {
    releaseHome();
    return;
  }
  if (!state.libraryReady) return;
  const signature = `${librarySignature()}|${new Date().toDateString()}`;
  if (signature === homeLook.signature) {
    restoreHome();
    return;
  }
  homeLook.signature = signature;
  currentPools();
  if (!homeLook.hero || !homeLook.pools.all.some((item) => item.path === homeLook.hero.path)) pickHero();
  paintHero();
  buildShelves();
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
    // Only what is on screen gives its colour, not the next clip getting ready.
    if (finderLook && media.getClientRects().length && Math.abs(host.getBoundingClientRect().top) < window.innerHeight / 2) tintFrom(canvas);
  };
  ["load", "loadeddata", "timeupdate"].forEach((type) => host.addEventListener(type, paint, true));
}

document.addEventListener("DOMContentLoaded", () => {
  document.querySelectorAll(finderLook ? ".swipe-card, .dangerous-card, .stream-stage, .duel-side" : ".swipe-card, .dangerous-card, .stake-stage").forEach(addGlow);
  // The tint is dark or light with the theme, so it is mixed again when that changes.
  new MutationObserver(() => {
    if (el("heroImage").classList.contains("ready")) document.documentElement.style.setProperty("--wash", washFrom(el("heroImage")));
  }).observe(document.body, { attributes: true, attributeFilter: ["data-theme"] });
});
