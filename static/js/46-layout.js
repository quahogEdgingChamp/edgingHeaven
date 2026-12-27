/* ==========================================================================
   Layout: the header, the mode list, and what sits under the picture

   Every mode is laid out the same way: the picture, what the mode is doing,
   its buttons, then one bottom row with the mode's name, undo, full screen
   and options. A phone gives a page about 780 px of height, so everything
   under the picture is two rows; what the mode says lies on the picture.
   The styles are the last section of styles.css.
   ========================================================================== */

/* ---- the mode list: one list, on the start screen and in the switcher ---- */

const GROUP_NAMES = { "Sort & rate": "Sort", "Dangerous": "Dangerous", "Sit back": "Sit back", "Your best": "Best", "Your library": "Library" };

// "Library  Library health" would say it twice.
const shortModeName = (mode) => (mode === "health" ? "Health" : workspaceNames[mode]);

function modeLink(mode) {
  const card = MODE_CARDS.find((entry) => entry.mode === mode);
  const button = document.createElement("button");
  button.type = "button";
  button.className = "mode-link";
  button.dataset.mode = mode;
  button.title = card.blurb;
  button.innerHTML = `${modeIcon(card)}<span class="mode-link-name"></span><small></small>`;
  button.querySelector("span").textContent = shortModeName(mode);
  button.querySelector("small").textContent = card.stat();
  if (mode === state.currentMode) {
    button.classList.add("active");
    button.setAttribute("aria-current", "page");
  }
  button.addEventListener("click", () => {
    closeModeLauncher();
    setMode(mode);
  });
  return button;
}

function modeIndex() {
  return MODE_GROUPS.map(({ label, modes }) => {
    const group = document.createElement("section");
    group.className = "mode-group";
    group.dataset.group = label;
    const heading = document.createElement("h3");
    heading.textContent = GROUP_NAMES[label];
    const list = document.createElement("div");
    list.className = "mode-list";
    list.append(...modes.map(modeLink));
    group.append(heading, list);
    return group;
  });
}

/* ---- the header ---- */

function buildHeader() {
  el("navGroups").replaceChildren(...MODE_GROUPS.map(({ label }) => {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "nav-group";
    button.dataset.group = label;
    button.setAttribute("aria-haspopup", "dialog");
    button.innerHTML = "<span></span><b></b>";
    button.querySelector("span").textContent = GROUP_NAMES[label];
    button.addEventListener("click", toggleModeLauncher);
    return button;
  }));
  el("navSearch").addEventListener("click", () => openModeLauncher(true));
  el("navLock").addEventListener("click", () => el("pinLockNow").click());
}

function syncHeader() {
  const mode = state.currentMode;
  document.querySelectorAll(".nav-group").forEach((button) => {
    const active = MODE_GROUPS.find((group) => group.label === button.dataset.group).modes.includes(mode);
    button.classList.toggle("active", active);
    button.querySelector("b").textContent = active ? shortModeName(mode) : "";
    if (active) button.setAttribute("aria-current", "page");
    else button.removeAttribute("aria-current");
  });
  const card = MODE_CARDS.find((entry) => entry.mode === mode);
  if (card) el("modeMenuIcon").firstElementChild.setAttribute("d", card.icon);
}

function openSettings() {
  closeModeLauncher();
  // Whatever was running pauses, as it does when you leave a mode.
  if (state.currentMode !== "home") setMode("home");
  state.themePanelVisible = true;
  state.setupVisible = false;
  syncLibraryChrome();
}

/* ---- searching from the mode list ---- */

function filterModeList() {
  const words = el("launcherSearch").value.trim();
  const wanted = words.toLowerCase();
  controls.launcherGrid.querySelectorAll(".mode-group").forEach((group) => {
    let shown = 0;
    group.querySelectorAll(".mode-link").forEach((button) => {
      button.hidden = !!wanted && !button.querySelector("span").textContent.toLowerCase().includes(wanted);
      shown += !button.hidden;
    });
    group.hidden = !shown;
  });
  el("launcherFiles").hidden = !wanted;
  el("launcherFiles").querySelector("span").textContent = `Find files named "${words}"`;
}

function searchFiles() {
  const words = el("launcherSearch").value.trim();
  closeModeLauncher();
  // The whole library, whatever the Gallery was narrowed to.
  clearGalleryFilters();
  state.settings.galleryFolders = [];
  state.folderCleared.gallery = false;
  invalidateMediaPools();
  renderFolderFilter("gallery");
  queueSettingsSave();
  controls.gallerySearch.value = words;
  state.gallery.search = words;
  setMode("gallery");
  renderGallery(true);
}

function bindModeSearch() {
  const field = el("launcherSearch");
  field.addEventListener("input", filterModeList);
  field.addEventListener("keydown", (event) => {
    if (event.key !== "Enter" || !field.value.trim()) return;
    event.preventDefault();
    const match = controls.launcherGrid.querySelector(".mode-link:not([hidden])");
    if (match) match.click();
    else searchFiles();
  });
  el("launcherFiles").addEventListener("click", searchFiles);
  el("launcherHome").addEventListener("click", () => { closeModeLauncher(); setMode("home"); });
  el("launcherSettings").addEventListener("click", openSettings);
}

/* ---- the modes used last, on this device ---- */

const RECENT_KEY = "heaven-recent";

function recentModes() {
  let list = [];
  try { list = JSON.parse(localStorage.getItem(RECENT_KEY)) || []; } catch { /* private window */ }
  const last = state.settings.lastMode || "swipe";
  return [...new Set([...list, "dgrid", "beat", "session", "feed"])].filter((mode) => mode !== last && ALL_MODES.includes(mode)).slice(0, 3);
}

function noteRecentMode(mode) {
  const last = state.settings.lastMode;
  if (!last || last === mode) return;
  try { localStorage.setItem(RECENT_KEY, JSON.stringify([last, ...recentModes()].filter((entry) => entry !== mode).slice(0, 4))); } catch { /* private window */ }
}

/* ---- buttons under the picture ----

   The timed modes had Start, Stop and Edge at the top, out of reach, and some
   actions only on the keyboard. They get a row of their own; the buttons
   keep their ids, so each mode's code still runs them. */

function rowButton(id, label, icon, run) {
  const button = document.createElement("button");
  button.type = "button";
  button.id = id;
  button.className = "tool-button";
  button.innerHTML = `<svg aria-hidden="true"><use href="#i-${icon}" /></svg><span class="label"></span>`;
  setButtonLabel(button, label);
  button.addEventListener("click", run);
  return button;
}

const smallButton = (...args) => {
  const button = rowButton(...args);
  button.classList.add("is-small");
  return button;
};
const loveButtonFor = (mode) => smallButton(`${mode}LoveButton`, "Love this one", "heart", () => loveCurrentPlayItem(mode));
const nextButtonFor = (mode) => smallButton(`${mode}NextButton`, "Next picture", "skip", () => MODE_HANDLERS[mode].next?.());

const ACTION_ROWS = {
  session: () => ["sessionToggleButton", "sessionHudStart", "sessionEdgeButton"],
  beat: () => ["beatToggleButton", loveButtonFor("beat"), nextButtonFor("beat"), "beatHudStart", "beatEdgeButton"],
  redlight: () => ["redlightToggleButton", loveButtonFor("redlight"), nextButtonFor("redlight"), "redlightHudStart", "redlightEdgeButton"],
  dice: () => ["diceToggleButton", loveButtonFor("dice"),
    smallButton("diceDrawButton", "New card", "shuffle", () => dice.running && !dice.stage.frozen && drawDiceCard()), "diceHudStart", "diceEdgeButton"],
  ladder: () => ["ladderToggleButton", loveButtonFor("ladder"), "ladderHudStart",
    rowButton("ladderPauseButton", "Pause", "pause", () => toggleLadderPause())],
  spotlight: () => ["spotlightToggleButton", loveButtonFor("spotlight"), "spotlightHudStart",
    rowButton("spotlightModelButton", "New model", "shuffle", () => newSpotlightModel())],
  highlights: () => ["highlightsRemoveButton", loveButtonFor("highlights"), "highlightsPrevButton", "highlightsNextButton"],
  mosaic: () => [rowButton("mosaicPauseTool", "Pause", "pause", () => toggleMosaicPause()), "mosaicShuffleButton"],
};
// The one button in each row that carries the mode on.
const MAIN_BUTTONS = ["sessionHudStart", "sessionEdgeButton", "beatHudStart", "beatEdgeButton", "redlightHudStart", "redlightEdgeButton",
  "diceHudStart", "diceEdgeButton", "ladderHudStart", "ladderPauseButton", "spotlightHudStart", "spotlightModelButton", "highlightsNextButton", "mosaicShuffleButton"];

function buildActionRows() {
  Object.entries(ACTION_ROWS).forEach(([mode, parts]) => {
    const row = document.createElement("div");
    row.className = "act-row";
    row.append(...parts().map((part) => (typeof part === "string" ? el(part) : part)));
    el(`${mode}Stage`).after(row);
  });
  MAIN_BUTTONS.forEach((id) => el(id).classList.add("is-main"));
  // Gallery on a phone: the search field only when it is wanted.
  document.querySelector('.stage-toolbar:has(#galleryDrawerToggle)').prepend(rowButton("galleryFindButton", "Search files", "search", () => {
    document.querySelector(".gallery-toolbar").classList.add("is-finding");
    controls.gallerySearch.focus();
  }));
  // PC: the key next to the word.
  const keys = { dislikeButton: "←", skipButton: "↓", loveButton: "↑", likeButton: "→", toktinderDislikeButton: "←", toktinderSkipButton: "↓", toktinderLoveButton: "↑", toktinderLikeButton: "→",
    rediscoverPass: "←", rediscoverSkip: "↓", rediscoverLove: "↑", rediscoverKeep: "→", dangerousDelete: "←", dangerousSkip: "↓", dangerousLove: "↑", dangerousKeep: "→" };
  Object.entries(keys).forEach(([id, key]) => {
    const button = el(id);
    if (!button || button.querySelector("kbd")) return;
    button.append(Object.assign(document.createElement("kbd"), { textContent: key }));
  });
}

function syncPlayLove(mode) {
  const button = el(`${mode}LoveButton`);
  if (!button) return;
  const loved = playStageFor(mode)?.item?.rating === "love";
  button.classList.toggle("active", loved);
  setButtonLabel(button, loved ? "Loved" : "Love this one");
}

/* ---- the climb: how fast it is now, and how far there is to go ---- */

// The same curves the modes use to speed up (29-beat.js, 28-spotlight.js, 04-escalation.js).
const CLIMBS = { beat: (at) => at ** 1.15, spotlight: (at) => 1 - (1 - at) ** 2, escalation: (at) => 1 - (1 - at) ** 2 };

function buildClimbs() {
  Object.entries(CLIMBS).forEach(([mode, curve]) => {
    const line = Array.from({ length: 25 }, (_, i) => `${i ? "L" : "M"}${((i / 24) * 100).toFixed(1)} ${(96 - curve(i / 24) * 92).toFixed(1)}`).join("");
    const climb = document.createElement("div");
    climb.className = "climb";
    climb.setAttribute("aria-hidden", "true");
    climb.innerHTML = `<svg viewBox="0 0 100 100" preserveAspectRatio="none"><path d="${line}" /></svg><svg class="climb-done" viewBox="0 0 100 100" preserveAspectRatio="none"><path d="${line}" /></svg><i></i>`;
    (el(`${mode}BarFill`)?.parentElement || document.querySelector(".escalation-progress")).before(climb);
    drawClimb(mode, 0);
  });
}

function drawClimb(mode, at) {
  const climb = CLIMBS[mode] && document.querySelector(`#${mode}Stage .climb`);
  if (!climb) return;
  const where = clampNumber(at, 0, 1);
  climb.style.setProperty("--at", `${(where * 100).toFixed(1)}%`);
  climb.style.setProperty("--up", `${(96 - CLIMBS[mode](where) * 92).toFixed(1)}%`);
}

/* ---- a mode that waits for Start shows a picture, not a black page ---- */

function buildWaitingPictures() {
  ["session", "beat", "redlight", "dice", "ladder", "spotlight"].forEach((mode) => {
    const stage = el(`${mode}Stage`);
    const wait = document.createElement("div");
    wait.className = "wait-picture";
    stage.prepend(wait);
    const sync = () => {
      const idle = state.currentMode === mode && stage.dataset.activeKind === "idle";
      if (idle && !wait.firstChild && state.libraryReady) wait.append(cover(modeCover(mode)));
      if (!idle && wait.firstChild) wait.replaceChildren();
    };
    new MutationObserver(sync).observe(stage, { attributes: true, attributeFilter: ["data-active-kind"] });
    new MutationObserver(sync).observe(document.body, { attributes: true, attributeFilter: ["data-mode", "class"] });
  });
}

/* ---- options: the first few, the rest behind one button on a phone ---- */

const MAIN_OPTIONS = 3;

function foldOptions() {
  document.querySelectorAll(".drawer").forEach((drawer) => {
    const body = drawer.querySelector('[data-panel="tune"]') || drawer.querySelector(".drawer-body");
    const sections = [...body.querySelectorAll(":scope > .cc-section")];
    // What acts on the file on screen is never folded away.
    const extra = sections.slice(MAIN_OPTIONS).filter((section) => !section.querySelector('[id$="TrashButton"]'));
    if (!extra.length) return;
    drawer.classList.add("has-extra");
    extra.forEach((section) => section.classList.add("is-extra"));
    const more = document.createElement("button");
    more.type = "button";
    more.className = "more-options";
    more.innerHTML = '<svg aria-hidden="true"><use href="#i-chevron" /></svg>More options';
    more.addEventListener("click", () => {
      drawer.classList.add("show-extra");
      extra.find((section) => !section.hidden)?.scrollIntoView({ block: "nearest" });
    });
    sections[MAIN_OPTIONS - 1].after(more);
  });
}

/* ---- the options panel stays open beside the picture on a wide screen ---- */

const PANEL_KEY = "heaven-panel";
let panelPinned = true;
try { panelPinned = localStorage.getItem(PANEL_KEY) !== "closed"; } catch { /* private window */ }

function pinPanel(open) {
  if (!DOCK_QUERY.matches || panelPinned === open) return;
  panelPinned = open;
  try { localStorage.setItem(PANEL_KEY, open ? "open" : "closed"); } catch { /* private window */ }
}

function restorePanel(mode) {
  if (!panelPinned || !DOCK_QUERY.matches || state.focusMode || !DRAWER_MODES.includes(mode) || state.activeDrawer) return;
  state.activeDrawer = mode;
  syncDrawers();
}

function buildLayout() {
  buildHeader();
  buildActionRows();
  buildClimbs();
  buildWaitingPictures();
  foldOptions();
  bindModeSearch();
  // Jumping to a section must not leave #setTrash in the address.
  el("settingsJump").addEventListener("click", (event) => {
    const link = event.target.closest("a");
    if (!link) return;
    event.preventDefault();
    document.querySelector(link.getAttribute("href")).scrollIntoView({ behavior: REDUCED_MOTION.matches ? "auto" : "smooth", block: "start" });
  });
}
