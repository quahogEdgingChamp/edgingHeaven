/* ==========================================================================
   Viewfinder: a preview of a new look, shown with ?look=finder

   The start screen is one picture that takes the shape of the mode you are
   about to open: two halves for Duel, a wall for Gallery, one photo for a
   deck. A strip under the thumb picks the mode, one big button starts it, and
   the five groups are always in view. The app takes its colour from the
   picture on screen: only the hue, never the brightness, so text stays as
   readable on every photo. Nothing here runs without ?look=finder.
   ========================================================================== */

const FINDER_GROUPS = [
  { label: "Sort", group: "Sort & rate" },
  { label: "Dangerous", group: "Dangerous" },
  { label: "Watch", group: "Sit back" },
  { label: "Best", group: "Your best" },
  { label: "Library", group: "Your library" },
];
// What the picture turns into: [shape, how many pictures].
const FINDER_SHAPES = {
  duel: ["two", 2], survivor: ["two", 2], dsimilar: ["two", 1], mix: ["three", 3], ladder: ["steps", 4],
  mosaic: ["four", 4], dgrid: ["four", 4], djunk: ["four", 4], dfolders: ["six", 6], gallery: ["wall", 15], ranked: ["wall", 15],
  bookmarks: ["soft", 1], downloads: ["soft", 1], storage: ["soft", 1], health: ["soft", 1],
};
// These wait on a Start button of their own; pressing Start here is that press.
// Grip, Fuse and Verdict are not in it: they put a file at stake.
const FINDER_RUNS = ["session", "beat", "redlight", "dice", "ladder", "spotlight"];
const FINDER_SIDE = window.matchMedia("(min-width: 960px) and (min-height: 501px)"); // the strip is a list there

const finder = { mode: "", view: null, turn: 0, settle: 0, jumping: 0, last: {} };

/* ---- colour from the picture ---- */

function oklabOf(r, g, b) {
  const [lr, lg, lb] = [r, g, b].map((v) => ((v /= 255) <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4));
  const l = Math.cbrt(0.4122214708 * lr + 0.5363325363 * lg + 0.0514459929 * lb);
  const m = Math.cbrt(0.2119034982 * lr + 0.6806995451 * lg + 0.1073969566 * lb);
  const s = Math.cbrt(0.0883024619 * lr + 0.2817188376 * lg + 0.6299787005 * lb);
  return [0.2104542553 * l + 0.793617785 * m - 0.0040720468 * s, 1.9779984951 * l - 2.428592205 * m + 0.4505937099 * s, 0.0259040371 * l + 0.7827717662 * m - 0.808675766 * s];
}

// The strongest hue in the picture and how much of it to use (0 to 1).
function hueOf(data) {
  const bins = Array.from({ length: 24 }, () => [0, 0, 0]);
  for (let i = 0; i < data.length; i += 4) {
    const [light, a, b] = oklabOf(data[i], data[i + 1], data[i + 2]);
    if (light < 0.12 || light > 0.97) continue;
    const hue = ((Math.atan2(b, a) * 180) / Math.PI + 360) % 360;
    // Skin fills most pictures here; what is around it gives the better colour.
    const weight = Math.hypot(a, b) * (hue > 25 && hue < 85 ? 0.5 : 1);
    const bin = bins[Math.floor(hue / 15) % 24];
    bin[0] += weight; bin[1] += a * weight; bin[2] += b * weight;
  }
  const near = (i) => [bins[(i + 23) % 24], bins[i], bins[(i + 1) % 24]];
  const total = (i) => near(i).reduce((sum, bin) => sum + bin[0], 0);
  const best = bins.reduce((top, _, i) => (total(i) > total(top) ? i : top), 0);
  const strength = total(best) / (data.length / 4);
  if (strength < 0.012) return { hue: 70, amount: 0.3 }; // a grey picture: a warm neutral
  const [a, b] = [1, 2].map((k) => near(best).reduce((sum, bin) => sum + bin[k], 0));
  const hue = ((Math.atan2(b, a) * 180) / Math.PI + 360) % 360;
  // Dark yellow-green reads as mud, so use less of it.
  return { hue, amount: Math.min(1, Math.max(0.45, strength / 0.06)) * (hue > 88 && hue < 128 ? 0.55 : 1) };
}

function tintFrom(source) {
  if (!finderLook) return;
  try {
    const canvas = document.createElement("canvas");
    canvas.width = canvas.height = 24;
    const context = canvas.getContext("2d", { willReadFrequently: true });
    context.drawImage(source, 0, 0, 24, 24);
    const { hue, amount } = hueOf(context.getImageData(0, 0, 24, 24).data);
    document.documentElement.style.setProperty("--h", hue.toFixed(0));
    document.documentElement.style.setProperty("--c", amount.toFixed(2));
  } catch { /* not decodable: keep the colour there is */ }
}

/* ---- the picture ---- */

const groupOf = (mode) => FINDER_GROUPS.find((entry) => MODE_GROUPS.find((group) => group.label === entry.group).modes.includes(mode)) || FINDER_GROUPS[0];
const modesOf = (entry) => MODE_GROUPS.find((group) => group.label === entry.group).modes;
const cardOf = (mode) => MODE_CARDS.find((card) => card.mode === mode);

function finderItems(mode, count) {
  const pools = currentPools();
  if (mode === "gallery") return pools.newest.slice(0, count);
  let list = modeCoverPool(mode);
  if (mode === "ranked" && pools.loved.length >= count) list = pools.loved;
  if (mode === "dfolders" || mode === "survivor") {
    const first = dayPick(list, mode);
    const model = (first?.folder || "").split("/")[0];
    list = list.filter((item) => (item.folder || "").split("/")[0] === model);
  }
  const picked = [];
  for (let i = 0; picked.length < Math.min(count, list.length) && i < count * 6; i += 1) {
    const item = dayPick(list, `${mode}${i || ""}${finder.turn ? `|${finder.turn}` : ""}`);
    if (!picked.some((entry) => entry.path === item.path)) picked.push(item);
  }
  return picked;
}

function finderCell(item, large) {
  const cell = document.createElement("div");
  cell.className = "f-cell";
  const still = cover(item);
  still.addEventListener("load", () => { if (cell.parentNode?.firstChild === cell && finder.view === cell.parentNode) tintFrom(still); });
  cell.append(still);
  if (large && item.kind === "video") {
    // A clip plays silently: the small still is too soft for a whole screen.
    const video = Object.assign(document.createElement("video"), { muted: true, loop: true, playsInline: true, preload: "metadata", className: "f-full" });
    video.addEventListener("playing", () => video.classList.add("ready"), { once: true });
    video.src = mediaUrl(item.path);
    video.play().catch(() => {});
    cell.append(video);
  } else if (large) {
    const full = Object.assign(new Image(), { alt: "", decoding: "async", className: "f-full" });
    full.onload = () => full.classList.add("ready");
    full.src = mediaUrl(item.path);
    cell.append(full);
  }
  return cell;
}

function dropLayer(layer) {
  layer.querySelectorAll("video").forEach((video) => { video.pause(); video.removeAttribute("src"); video.load(); });
  layer.querySelectorAll("img").forEach((image) => { image.onload = null; image.removeAttribute("src"); });
  layer.remove();
}

function paintFinder() {
  if (state.currentMode !== "home" || !state.libraryReady || state.locked) return;
  const [shape, count] = FINDER_SHAPES[finder.mode] || ["one", 1];
  let items = finderItems(finder.mode, count);
  if (shape === "two" && items.length === 1) items = [items[0], items[0]]; // Look-alikes
  const layer = document.createElement("div");
  layer.className = "f-layer";
  layer.dataset.shape = shape;
  layer.append(...items.map((item) => finderCell(item, shape === "one")));
  const before = [...el("finderView").children];
  finder.view = layer;
  el("finderView").append(layer);
  requestAnimationFrame(() => requestAnimationFrame(() => layer.classList.add("in")));
  window.setTimeout(() => before.forEach(dropLayer), REDUCED_MOTION.matches ? 0 : 420);
  const model = (items[0]?.folder || "").split("/")[0];
  const same = items.length && items.every((item) => (item.folder || "").split("/")[0] === model);
  el("finderWho").hidden = !(model && same) || shape === "soft";
  el("finderWho").textContent = model;
}

// A model's face where the older look has initials or a number.
function faceFor(host, model) {
  const entry = currentPools().models.find((item) => item.name === model);
  const item = entry && dayPick(entry.kept.length ? entry.kept : entry.photos, model);
  if (item) host.append(cover(item));
}

// Hidden pages hold no pictures; coming back asks for them again.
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

// Pages without one big picture take the colour of their own cover.
async function tintPage(mode) {
  const item = modeCover(mode);
  if (!item) return;
  if (!covers.has(item.path)) covers.set(item.path, makeCover(item));
  try {
    const image = new Image();
    image.src = await covers.get(item.path);
    await image.decode();
    if (state.currentMode === mode) tintFrom(image);
  } catch { covers.delete(item.path); }
}

/* ---- the strip ---- */

function syncFinderWords() {
  const { mode } = finder;
  const card = cardOf(mode);
  const deletes = groupOf(mode).group === "Dangerous";
  const root = el("finder");
  root.classList.toggle("is-danger", deletes);
  root.querySelectorAll(".f-name").forEach((button) => {
    const on = button.dataset.mode === mode;
    button.setAttribute("aria-checked", String(on));
    button.tabIndex = on ? 0 : -1;
  });
  root.querySelectorAll(".f-group").forEach((button) => button.setAttribute("aria-pressed", String(button.dataset.group === groupOf(mode).group)));
  el("finderStat").textContent = card.stat();
  el("finderSay").textContent = card.blurb;
  const page = groupOf(mode).group === "Your library" && mode !== "duel";
  el("finderStart").setAttribute("aria-label", `${page ? "Open" : "Start"} ${workspaceNames[mode]}`);
  el("finderStart").querySelector("use").setAttribute("href", page ? "#i-right" : "#i-play");
  el("finderAdjust").classList.toggle("is-none", !document.querySelector(`.stage-toolbar[data-mode="${mode}"] .drawer-toggle`));
}

function centreName(smooth) {
  const strip = el("finderStrip");
  const name = strip.querySelector(`[data-mode="${finder.mode}"]`);
  if (!name || FINDER_SIDE.matches) return;
  finder.jumping = performance.now() + (smooth ? 500 : 80);
  strip.scrollTo({ left: name.offsetLeft + name.offsetWidth / 2 - strip.clientWidth / 2, behavior: smooth && !REDUCED_MOTION.matches ? "smooth" : "instant" });
}

function buildStrip() {
  el("finderStrip").replaceChildren(...modesOf(groupOf(finder.mode)).map((mode) => {
    const button = Object.assign(document.createElement("button"), { type: "button", className: "f-name", textContent: workspaceNames[mode] });
    button.dataset.mode = mode;
    button.setAttribute("role", "radio");
    button.addEventListener("click", () => {
      if (mode === finder.mode) startFinder();
      else chooseFinder(mode, { smooth: true });
    });
    return button;
  }));
}

function chooseFinder(mode, { smooth = false, scrolled = false } = {}) {
  const newGroup = !finder.mode || groupOf(mode) !== groupOf(finder.mode);
  if (mode === finder.mode && !newGroup) return;
  finder.mode = mode;
  finder.turn = 0;
  finder.last[groupOf(mode).group] = mode;
  if (newGroup || !el("finderStrip").childElementCount) buildStrip();
  syncFinderWords();
  if (!scrolled) centreName(smooth && !newGroup);
  // Names fly by while the strip moves; the picture waits until it rests.
  window.clearTimeout(finder.settle);
  finder.settle = window.setTimeout(paintFinder, scrolled ? 160 : 0);
}

function followStrip() {
  if (performance.now() < finder.jumping || state.currentMode !== "home") return;
  const strip = el("finderStrip");
  const middle = strip.scrollLeft + strip.clientWidth / 2;
  const names = [...strip.children];
  const nearest = names.reduce((best, name) => (Math.abs(name.offsetLeft + name.offsetWidth / 2 - middle) < Math.abs(best.offsetLeft + best.offsetWidth / 2 - middle) ? name : best), names[0]);
  if (nearest) chooseFinder(nearest.dataset.mode, { scrolled: true });
}

/* ---- going places ---- */

function startFinder() {
  const { mode } = finder;
  setMode(mode);
  if (FINDER_RUNS.includes(mode) && el(`${mode}Stage`)?.dataset.phase === "idle") el(`${mode}HudStart`)?.click();
}

function adjustFinder() {
  setMode(finder.mode);
  document.querySelector(".stage-toolbar.active .drawer-toggle")?.click();
}

function groupButtons(className, pick) {
  return FINDER_GROUPS.map((entry) => {
    const button = Object.assign(document.createElement("button"), { type: "button", className, textContent: entry.label });
    button.dataset.group = entry.group;
    button.addEventListener("click", () => pick(entry));
    return button;
  });
}

const enterGroup = (entry) => chooseFinder(finder.last[entry.group] || modesOf(entry)[0]);

// Called by syncOverview (50-home.js) whenever the page or the library changes.
function syncFinder() {
  restCovers();
  if (state.currentMode !== "home" || state.locked) {
    [...el("finderView").children].forEach(dropLayer);
    finder.view = null;
    if (state.locked) return;
    finder.away = true;
    if (state.libraryReady && !state.locked && finder.tinted !== state.currentMode && (FINDER_SHAPES[state.currentMode] || ["session"])[0] !== "two") tintPage(state.currentMode);
    finder.tinted = state.currentMode;
    return;
  }
  finder.tinted = "";
  if (!state.libraryReady) return;
  const signature = `${librarySignature()}|${new Date().toDateString()}`;
  const last = ALL_MODES.includes(state.settings.lastMode) ? state.settings.lastMode : "swipe";
  // Coming from a mode, the strip stands on that mode.
  const arrived = finder.away || !finder.mode;
  finder.away = false;
  if (arrived && finder.mode !== last) chooseFinder(last);
  else if (!finder.view || finder.signature !== signature) paintFinder();
  finder.signature = signature;
  syncFinderWords();
  centreName(false);
}

function setupFinder() {
  const root = document.createElement("div");
  root.id = "finder";
  root.className = "f-finder";
  root.innerHTML = `
    <button type="button" id="finderNext" class="f-next" aria-label="Another picture"></button>
    <div id="finderView" class="f-view" aria-hidden="true"></div>
    <button type="button" id="finderWho" class="f-who" hidden></button>
    <div class="f-deck">
      <p class="f-say"><b id="finderStat"></b> <span id="finderSay"></span></p>
      <div id="finderStrip" class="f-strip" role="radiogroup" aria-label="Mode"></div>
      <div class="f-keys">
        <button type="button" id="finderAll" class="f-key">All modes</button>
        <button type="button" id="finderStart" class="f-start"><svg aria-hidden="true"><use href="#i-play" /></svg></button>
        <button type="button" id="finderAdjust" class="f-key">Adjust</button>
      </div>
      <div id="finderGroups" class="f-groups" role="group" aria-label="Groups"></div>
    </div>`;
  el("homeMode").prepend(root);
  el("finderGroups").append(...groupButtons("f-group", enterGroup));
  el("finderNext").addEventListener("click", () => { finder.turn += 1; paintFinder(); });
  el("finderWho").addEventListener("click", () => openModelFromHome(el("finderWho").textContent));
  el("finderAll").addEventListener("click", openModeLauncher);
  el("finderStart").addEventListener("click", startFinder);
  el("finderAdjust").addEventListener("click", adjustFinder);
  const strip = el("finderStrip");
  let frame = 0;
  strip.addEventListener("scroll", () => { cancelAnimationFrame(frame); frame = requestAnimationFrame(followStrip); }, { passive: true });
  // A finger on the strip takes over from a running jump.
  strip.addEventListener("pointerdown", () => { finder.jumping = 0; }, { passive: true });
  strip.addEventListener("keydown", (event) => {
    const step = { ArrowLeft: -1, ArrowUp: -1, ArrowRight: 1, ArrowDown: 1 }[event.key];
    if (!step) return;
    event.preventDefault();
    event.stopPropagation();
    const modes = modesOf(groupOf(finder.mode));
    chooseFinder(modes[(modes.indexOf(finder.mode) + step + modes.length) % modes.length], { smooth: true });
    strip.querySelector('[aria-checked="true"]').focus({ preventScroll: true });
  });
  window.addEventListener("resize", () => { if (state.currentMode === "home" && finder.mode) centreName(false); });

  // Locked: no picture stays loaded behind the PIN pad. Unlocked: it comes back.
  let locked = false;
  new MutationObserver(() => {
    if (locked === document.body.classList.contains("locked")) return;
    locked = !locked;
    syncFinder();
  }).observe(document.body, { attributes: true, attributeFilter: ["class"] });
  document.addEventListener("visibilitychange", () => {
    const clip = el("finderView").querySelector("video");
    if (document.hidden) clip?.pause();
    else if (!state.locked) clip?.play().catch(() => {});
  });

  // The same five groups under the pages you browse.
  const nav = el("bottomNav");
  nav.replaceChildren(...groupButtons("f-group", (entry) => { setMode("home"); enterGroup(entry); }));
  const mark = () => nav.querySelectorAll(".f-group").forEach((button) => button.setAttribute("aria-pressed", String(button.dataset.group === groupOf(document.body.dataset.mode).group)));
  new MutationObserver(mark).observe(document.body, { attributes: true, attributeFilter: ["data-mode"] });
  mark();

  // The sidebar: one group open at a time, the one you are in.
  const links = el("workspaceLinks");
  const open = (label) => MODE_GROUPS.forEach(({ label: name, modes }) => {
    links.querySelector(`.f-fold[data-group="${name}"]`)?.setAttribute("aria-expanded", String(name === label));
    modes.forEach((mode) => links.querySelector(`[data-mode="${mode}"]`)?.classList.toggle("is-open", name === label));
  });
  links.querySelectorAll(".nav-label").forEach((heading) => {
    const fold = Object.assign(document.createElement("button"), { type: "button", className: "f-fold", innerHTML: '<span></span><svg aria-hidden="true"><use href="#i-chevron" /></svg>' });
    fold.firstChild.textContent = heading.textContent;
    fold.dataset.group = heading.textContent;
    fold.addEventListener("click", () => open(fold.getAttribute("aria-expanded") === "true" ? "" : fold.dataset.group));
    heading.replaceWith(fold);
  });
  const follow = () => { if (document.body.dataset.mode !== "home") open(groupOf(document.body.dataset.mode).group); };
  new MutationObserver(follow).observe(document.body, { attributes: true, attributeFilter: ["data-mode"] });
  follow();

  // A mode that waits for Start shows a picture, not a black page.
  FINDER_RUNS.forEach((mode) => {
    const stage = el(`${mode}Stage`);
    if (!stage) return;
    const wait = document.createElement("div");
    wait.className = "f-wait";
    stage.append(wait);
    const sync = () => {
      const idle = state.currentMode === mode && stage.dataset.activeKind === "idle";
      if (idle && !wait.firstChild && state.libraryReady) wait.append(cover(modeCover(mode)));
      if (!idle && wait.firstChild) wait.replaceChildren();
    };
    new MutationObserver(sync).observe(stage, { attributes: true, attributeFilter: ["data-active-kind"] });
    new MutationObserver(sync).observe(document.body, { attributes: true, attributeFilter: ["data-mode", "class"] });
  });
}

if (finderLook) document.addEventListener("DOMContentLoaded", setupFinder);
