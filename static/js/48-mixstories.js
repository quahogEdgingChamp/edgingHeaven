/* ==========================================================================
   Mix — Stories row and viewer

   A row of round bubbles above the Mix feed, one per model (the first
   folder of a file's path). Each model's story is its 10 newest files,
   played oldest to newest and starting at the first one not seen yet, the
   way Instagram's stories start where you left off. A bubble has a coloured
   ring while any of those 10 is unseen and a muted one once all are seen.

   Contract with 47-mix.js:
     renderMixStories(container, pool)  fill the row; hide it when empty
     mixStoryOpen() → true while the viewer is up
     closeMixStory()                    close and release its clip
     mixStoryKey(key, lower) → true when the viewer used the key
     mixStoryQuiet()                    the mode is leaving: close
   It rates through mixRate(item, rating) from 47-mix.js.

   The viewer (#mixStory) covers the screen: photos stay 5 s, clips play
   through the shared player for up to 30 s. Tap right = next, tap left =
   previous, hold = pause, swipe down = close, swipe sideways = next or
   previous model.
   ========================================================================== */

const STORY_FILES = 10;
const STORY_BUBBLES = 30;
const STORY_PHOTO_MS = 5000;
const STORY_CLIP_MAX_S = 30;
const STORY_HOLD_MS = 250;
// How far a finger has to travel before it is a swipe rather than a tap.
const STORY_MOVE_PX = 12;
const STORY_SWIPE_PX = 60;

const stories = {
  container: null,
  pool: [],
  models: [],        // [{ name, files (oldest → newest), newest }]
  signature: "",
  open: false,
  modelIndex: 0,
  fileIndex: 0,
  elapsed: 0,        // ms the current photo has been on screen (not paused)
  ready: false,      // the current photo has loaded, so its 5 s can start
  paused: false,     // Space
  held: false,       // a finger is down (hold or drag)
  frame: 0,          // requestAnimationFrame id
  lastTick: 0,
  ui: null,
  player: null,
  returnFocus: null,
};

/* ---- grouping ---- */

function storyModelOf(item) {
  const folder = item.folder || "";
  return folder ? folder.split("/")[0] : "";
}

function storyUnseen(model) {
  return model.files.some(item => !seenAt(item.path));
}

// Models with their 10 newest files, unseen models first, then the one
// with the newest file first.
function groupStories(pool) {
  const byModel = new Map();
  pool.forEach(item => {
    const name = storyModelOf(item);
    if (!name) return;
    if (!byModel.has(name)) byModel.set(name, []);
    byModel.get(name).push(item);
  });
  const models = [...byModel].map(([name, items]) => {
    const files = items.sort((a, b) => (b.mtime || 0) - (a.mtime || 0)).slice(0, STORY_FILES).reverse();
    return { name, files, newest: files.at(-1)?.mtime || 0 };
  });
  const unseen = new Map(models.map(model => [model, storyUnseen(model)]));
  models.sort((a, b) => (unseen.get(b) - unseen.get(a)) || (b.newest - a.newest));
  return models.slice(0, STORY_BUBBLES);
}

/* ---- avatars: initials on a colour from the name, no image ---- */

function storyInitials(name) {
  const words = name.split(/[\s_\-.]+|(?<=[a-z])(?=[A-Z0-9])/).filter(Boolean);
  const letters = words.length > 1 ? [words[0], words[1]].map(word => Array.from(word)[0]) : Array.from(words[0] || name).slice(0, 2);
  return letters.join("").toUpperCase() || "?";
}

function storyHue(name) {
  let hash = 2166136261;
  for (const char of name) hash = Math.imul(hash ^ char.codePointAt(0), 16777619);
  return (hash >>> 0) % 360;
}

function paintAvatar(node, name) {
  node.textContent = storyInitials(name);
  node.style.setProperty("--hue", String(storyHue(name)));
  if (finderLook) faceFor(node, name);
}

/* ---- the row ---- */

function renderMixStories(container, pool) {
  if (!container) return;
  stories.container = container;
  stories.pool = pool || [];
  bindStoryRow(container);
  if (!seenState.loaded) {
    // Rings need the server's seen list; draw now and again once it is in.
    loadSeen().then(() => {
      if (stories.container === container && stories.pool === pool) drawStoryRow();
    });
  }
  drawStoryRow();
}

function drawStoryRow() {
  if (stories.open) return; // the open story keeps its own list until closed
  const container = stories.container;
  const models = groupStories(stories.pool);
  // Only rebuild when something visible changed: the mode calls this on
  // every refresh.
  const signature = models.map(model => `${model.name}:${storyUnseen(model) ? 1 : 0}:${model.files.length}:${model.newest}`).join("|");
  stories.models = models;
  container.hidden = !models.length;
  if (signature === stories.signature && container.childElementCount === models.length) return;
  stories.signature = signature;
  container.replaceChildren(...models.map((model, index) => storyBubble(model, index)));
}

function storyBubble(model, index) {
  const unseen = storyUnseen(model);
  const cell = document.createElement("div");
  cell.setAttribute("role", "listitem");
  cell.className = "mix-bubble-cell";
  const button = document.createElement("button");
  button.type = "button";
  button.className = "mix-bubble";
  button.dataset.index = String(index);
  button.dataset.model = model.name;
  button.dataset.unseen = String(unseen);
  button.setAttribute("aria-label", `${model.name}${unseen ? ", new" : ""}`);
  button.innerHTML = '<span class="mix-bubble-ring"><span class="mix-avatar" aria-hidden="true"></span></span><span class="mix-bubble-name" aria-hidden="true"></span>';
  paintAvatar(button.querySelector(".mix-avatar"), model.name);
  button.querySelector(".mix-bubble-name").textContent = model.name;
  cell.append(button);
  return cell;
}

function bindStoryRow(container) {
  if (container.dataset.storiesBound) return;
  container.dataset.storiesBound = "1";
  container.addEventListener("click", event => {
    const button = event.target.closest(".mix-bubble");
    if (!button) return;
    stories.returnFocus = button;
    openStoryModel(Number(button.dataset.index));
  });
}

/* ---- the viewer ---- */

function buildStoryViewer() {
  if (stories.ui) return stories.ui;
  const root = document.getElementById("mixStory");
  root.tabIndex = -1;
  root.innerHTML = `
    <div class="mix-story-frame">
      <div class="mix-story-bars" aria-hidden="true"></div>
      <header class="mix-story-head">
        <span class="mix-avatar mix-story-avatar" aria-hidden="true"></span>
        <div class="mix-story-who"><strong class="mix-story-name"></strong><span class="mix-story-when"></span></div>
        <button type="button" class="mix-story-close" aria-label="Close story"><svg aria-hidden="true"><use href="#i-close" /></svg></button>
      </header>
      <div class="mix-story-stage">
        <img class="mix-story-photo" alt="" draggable="false" hidden>
        <div class="mix-story-clip player-host" hidden><video playsinline preload="auto"></video></div>
        <span class="loading-ring mix-story-wait" aria-hidden="true" hidden></span>
        <span class="mix-story-burst" aria-hidden="true"></span>
        <span class="mix-story-paused" aria-hidden="true" hidden><svg><use href="#i-pause" /></svg></span>
      </div>
      <footer class="mix-story-actions">
        <button type="button" class="mix-story-rate" data-rating="dislike" aria-pressed="false"><svg aria-hidden="true"><use href="#i-x" /></svg><span>Pass</span></button>
        <button type="button" class="mix-story-rate" data-rating="like" aria-pressed="false"><svg aria-hidden="true"><use href="#i-heart" /></svg><span>Keep</span></button>
        <button type="button" class="mix-story-rate" data-rating="love" aria-pressed="false"><svg aria-hidden="true"><use href="#i-star" /></svg><span>Love</span></button>
      </footer>
    </div>`;
  const pick = selector => root.querySelector(selector);
  const ui = {
    root,
    frame: pick(".mix-story-frame"),
    bars: pick(".mix-story-bars"),
    avatar: pick(".mix-story-avatar"),
    name: pick(".mix-story-name"),
    when: pick(".mix-story-when"),
    close: pick(".mix-story-close"),
    stage: pick(".mix-story-stage"),
    photo: pick(".mix-story-photo"),
    clipHost: pick(".mix-story-clip"),
    video: pick("video"),
    wait: pick(".mix-story-wait"),
    burst: pick(".mix-story-burst"),
    pausedBadge: pick(".mix-story-paused"),
    rates: [...root.querySelectorAll(".mix-story-rate")],
  };
  stories.ui = ui;
  // Sound follows the app switch and Mix's own volume; a clip that cannot
  // be played is hidden from the library by the player and dropped here.
  stories.player = attachPlayer(ui.video, {
    mode: "mix",
    volumeKey: "mixVolume",
    onEnded: () => stepStory(1),
    onBroken: dropStoryFile,
    onSkip: () => stepStory(1),
    onTime: video => { if (video.currentTime >= STORY_CLIP_MAX_S) stepStory(1); },
  });
  ui.photo.addEventListener("load", () => {
    stories.ready = true;
    ui.wait.hidden = true;
    noteMediaLoaded();
  });
  ui.photo.addEventListener("error", storyPhotoFailed);
  // Off once played: an animation left on would replay when the viewer
  // is shown again.
  ui.burst.addEventListener("animationend", () => ui.burst.classList.remove("is-on"));
  ui.close.addEventListener("click", closeMixStory);
  ui.rates.forEach(button => button.addEventListener("click", () => {
    ui.root.focus({ preventScroll: true });
    rateStory(button.dataset.rating);
  }));
  bindStoryGestures(ui);
  return ui;
}

function mixStoryOpen() {
  return stories.open;
}

// Start a model's story at its first unseen file, or from the start when
// every one has been seen.
function openStoryModel(index) {
  const model = stories.models[index];
  if (!model) return;
  const ui = buildStoryViewer();
  const first = model.files.findIndex(item => !seenAt(item.path));
  if (!stories.open) {
    stories.open = true;
    stories.paused = false;
    stories.held = false;
    ui.root.hidden = false;
      // The dialog itself takes focus, not a button in it, so Space pauses
    // instead of pressing that button.
    ui.root.focus({ preventScroll: true });
    stories.lastTick = performance.now();
    stories.frame = requestAnimationFrame(tickStory);
  }
  stories.modelIndex = index;
  ui.frame.classList.remove("is-entering");
  if (!REDUCED_MOTION.matches) {
    void ui.frame.offsetWidth; // restart the entrance animation
    ui.frame.classList.add("is-entering");
  }
  buildStoryBars(model);
  showStoryFile(Math.max(0, first));
}

function buildStoryBars(model) {
  const ui = stories.ui;
  ui.bars.replaceChildren(...model.files.map(() => {
    const bar = document.createElement("span");
    bar.className = "mix-story-bar";
    bar.append(document.createElement("i"));
    return bar;
  }));
  ui.avatar.textContent = "";
  paintAvatar(ui.avatar, model.name);
  ui.name.textContent = model.name;
}

function currentStoryModel() {
  return stories.models[stories.modelIndex];
}

function currentStoryItem() {
  return currentStoryModel()?.files[stories.fileIndex];
}

function showStoryFile(index) {
  const ui = stories.ui, model = currentStoryModel();
  const item = model.files[index];
  stories.fileIndex = index;
  stories.elapsed = 0;
  stories.ready = false;
  ui.burst.classList.remove("is-on");
  ui.when.textContent = item.mtime ? timeAgo(item.mtime) : "";
  [...ui.bars.children].forEach((bar, at) => paintStoryBar(bar, at < index ? 1 : 0));
  const clip = item.kind === "video";
  if (clip) {
    ui.photo.hidden = true;
    ui.photo.removeAttribute("src");
    ui.wait.hidden = true;
    ui.clipHost.hidden = false;
    stories.player.load(item, { start: 0, loop: false, autoplay: () => !storyPaused() });
  } else {
    if (ui.video.getAttribute("src")) stories.player.release();
    ui.clipHost.hidden = true;
    ui.photo.hidden = false;
    ui.photo.dataset.path = item.path;
    ui.photo.src = mediaUrl(item.path);
    stories.ready = ui.photo.complete && ui.photo.naturalWidth > 0;
    ui.wait.hidden = stories.ready;
    preloadNextStoryPhoto();
  }
  markSeen(item.path);
  watchBegin("mixstory", item.path, clip ? ui.video : ui.photo);
  syncStoryRating();
}

// One photo ahead, so the next tap does not wait. Clips are left alone:
// on phone data a clip nobody watches is a lot of bytes.
function preloadNextStoryPhoto() {
  const next = currentStoryModel().files[stories.fileIndex + 1];
  if (next && next.kind !== "video") new Image().src = mediaUrl(next.path);
}

function paintStoryBar(bar, fraction) {
  bar.firstChild.style.transform = `scaleX(${clampNumber(fraction, 0, 1)})`;
}

function storyPaused() {
  return stories.paused || stories.held;
}

// One loop while the viewer is up: the photo's 5 s and the bar of
// whatever is showing.
function tickStory(now) {
  if (!stories.open) return;
  // A background tab stops the loop; do not count that gap as viewing.
  const step = Math.min(100, now - stories.lastTick);
  stories.lastTick = now;
  const item = currentStoryItem();
  const bar = stories.ui.bars.children[stories.fileIndex];
  if (item && bar) {
    if (item.kind === "video") {
      const video = stories.ui.video;
      const length = Math.min(Number.isFinite(video.duration) && video.duration > 0 ? video.duration : STORY_CLIP_MAX_S, STORY_CLIP_MAX_S);
      paintStoryBar(bar, video.currentTime / length);
    } else {
      if (stories.ready && !storyPaused()) stories.elapsed += step;
      paintStoryBar(bar, stories.elapsed / STORY_PHOTO_MS);
      if (stories.elapsed >= STORY_PHOTO_MS) {
        stepStory(1);
      }
    }
  }
  if (stories.open) stories.frame = requestAnimationFrame(tickStory);
}

/* ---- moving through ---- */

function stepStory(direction) {
  if (!stories.open) return;
  const model = currentStoryModel();
  const next = stories.fileIndex + direction;
  if (next >= model.files.length) {
    nextUnseenStory();
  } else if (next < 0) {
    if (stories.modelIndex > 0) openStoryModel(stories.modelIndex - 1);
    else showStoryFile(0); // the very first file: start it again
  } else {
    showStoryFile(next);
  }
}

// After a model's last file: the next model that still has something
// unseen (later in the row first, then earlier), or close.
function nextUnseenStory() {
  const count = stories.models.length;
  // modelIndex is -1 when the model before was dropped as broken.
  for (let step = 1; step <= count; step += 1) {
    const index = (stories.modelIndex + step) % count;
    if (index !== stories.modelIndex && storyUnseen(stories.models[index])) {
      openStoryModel(index);
      return;
    }
  }
  closeMixStory();
}

function jumpStoryModel(direction) {
  const index = stories.modelIndex + direction;
  if (index >= 0 && index < stories.models.length) openStoryModel(index);
  else if (direction > 0) closeMixStory();
  else showStoryFile(0);
}

function setStoryPaused(paused) {
  stories.paused = paused;
  applyStoryPause();
}

function setStoryHeld(held) {
  if (stories.held === held) return;
  stories.held = held;
  stories.ui.root.classList.toggle("is-held", held);
  applyStoryPause();
}

function applyStoryPause() {
  const ui = stories.ui;
  const paused = storyPaused();
  ui.pausedBadge.hidden = !stories.paused;
  if (currentStoryItem()?.kind !== "video") return;
  if (paused) stories.player.pause();
  else stories.player.play();
}

/* ---- broken files ---- */

function storyPhotoFailed() {
  const photo = stories.ui.photo;
  if (!stories.open || !photo.getAttribute("src")) return;
  if (brokenStreakExhausted("mix")) {
    stepStory(1);
    return;
  }
  // One retry, then it is reported broken and left out of the story.
  retryOrCondemn(photo, dropStoryFile);
}

function dropStoryFile() {
  if (!stories.open) return;
  const model = currentStoryModel();
  model.files.splice(stories.fileIndex, 1);
  if (!model.files.length) {
    stories.models.splice(stories.modelIndex, 1);
    stories.modelIndex -= 1;
    nextUnseenStory();
    return;
  }
  buildStoryBars(model);
  if (stories.fileIndex >= model.files.length) nextUnseenStory();
  else showStoryFile(stories.fileIndex);
}

/* ---- rating ---- */

async function rateStory(rating) {
  const item = currentStoryItem();
  if (!item) return;
  const saved = await mixRate(item, rating);
  if (!saved) return;
  watchNoteRated("mixstory");
  if (currentStoryItem() === item) {
    syncStoryRating();
    if (rating !== "dislike") storyBurst(rating);
    // Keep and Love are a like: you stay. Pass is a verdict: move on.
    else stepStory(1);
  }
}

function syncStoryRating() {
  const rating = currentStoryItem()?.rating || "";
  stories.ui.rates.forEach(button => button.setAttribute("aria-pressed", String(button.dataset.rating === rating)));
}

function storyBurst(rating) {
  const burst = stories.ui.burst;
  if (REDUCED_MOTION.matches) return;
  burst.dataset.rating = rating;
  burst.classList.remove("is-on");
  void burst.offsetWidth; // restart the animation
  burst.classList.add("is-on");
}

/* ---- touch: tap sides, hold, swipe ---- */

function bindStoryGestures(ui) {
  let touch = null;
  const stage = ui.stage;
  // Firefox on Android opens its image menu on a long press.
  stage.addEventListener("contextmenu", event => event.preventDefault());
  stage.addEventListener("pointerdown", event => {
    if (event.button > 0 || touch) return;
    if (event.target.closest("button")) return; // the player's Retry / Skip
    try { stage.setPointerCapture(event.pointerId); } catch (error) { /* already gone */ }
    touch = { id: event.pointerId, x: event.clientX, y: event.clientY, dx: 0, dy: 0, moved: false, held: false };
    touch.timer = setTimeout(() => {
      if (!touch) return;
      touch.held = true;
      setStoryHeld(true);
    }, STORY_HOLD_MS);
  });
  stage.addEventListener("pointermove", event => {
    if (!touch || event.pointerId !== touch.id) return;
    touch.dx = event.clientX - touch.x;
    touch.dy = event.clientY - touch.y;
    if (!touch.moved && Math.hypot(touch.dx, touch.dy) > STORY_MOVE_PX) {
      touch.moved = true;
      clearTimeout(touch.timer);
      setStoryHeld(true); // the story waits while it is being dragged
    }
    // Swiping down drags the story with the finger, as a hint it will close.
    if (touch.moved && touch.dy > 0 && touch.dy > Math.abs(touch.dx) && !REDUCED_MOTION.matches) {
      ui.frame.style.transform = `translateY(${touch.dy}px)`;
      ui.frame.style.opacity = String(Math.max(0.4, 1 - touch.dy / 600));
    }
  });
  const finish = (event, cancelled) => {
    if (!touch || event.pointerId !== touch.id) return;
    const { dx, dy, moved, held } = touch;
    clearTimeout(touch.timer);
    touch = null;
    ui.frame.style.transform = "";
    ui.frame.style.opacity = "";
    setStoryHeld(false);
    if (cancelled || (held && !moved)) return; // a hold is not a tap
    if (moved) {
      if (dy > STORY_SWIPE_PX && dy > Math.abs(dx)) closeMixStory();
      else if (Math.abs(dx) > STORY_SWIPE_PX && Math.abs(dx) > Math.abs(dy)) jumpStoryModel(dx < 0 ? 1 : -1);
      return;
    }
    const box = stage.getBoundingClientRect();
    stepStory(event.clientX - box.left < box.width / 3 ? -1 : 1);
  };
  stage.addEventListener("pointerup", event => finish(event, false));
  stage.addEventListener("pointercancel", event => finish(event, true));
}

/* ---- closing, keys, leaving the mode ---- */

function closeMixStory() {
  if (!stories.open) return;
  const ui = stories.ui;
  stories.open = false;
  cancelAnimationFrame(stories.frame);
  watchEnd("mixstory", "left");
  stories.player.release();
  ui.photo.removeAttribute("src");
  ui.photo.hidden = true;
  ui.clipHost.hidden = true;
  ui.root.hidden = true;
  ui.root.classList.remove("is-held");
  stories.held = false;
  stories.paused = false;
  // Rings change as files are seen.
  if (stories.container) drawStoryRow();
  const model = stories.returnFocus?.dataset.model;
  const bubble = model && stories.container?.querySelector(`.mix-bubble[data-model="${CSS.escape(model)}"]`);
  bubble?.focus({ preventScroll: true });
}

function mixStoryKey(key, lower) {
  if (!stories.open) return false;
  const actions = {
    ArrowRight: () => stepStory(1),
    ArrowLeft: () => stepStory(-1),
    Escape: closeMixStory,
    " ": () => setStoryPaused(!stories.paused),
    l: () => rateStory("love"),
    ArrowUp: () => rateStory("like"),
    x: () => rateStory("dislike"),
  };
  const action = actions[key] || actions[lower];
  if (!action) return false;
  action();
  return true;
}

function mixStoryQuiet() {
  closeMixStory();
}
