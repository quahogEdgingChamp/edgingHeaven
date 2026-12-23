/* ==========================================================================
   Dangerous — the payoff

   Cleaning is a hundred small decisions with nothing back but a byte count.
   This is what comes back, the same in every Dangerous mode:

   - Streaks (off unless turned on): deletes in quick succession build a
     purge streak.
   - Rewards: every so much freed earns a short clip of what you Loved (your
     marked moments first). It plays over the mode, then you go on cleaning.
   - Toy: each delete pushes the toy up a step and each keep brings it down
     (or the other way round), so the cleaning itself is what drives it.

   Every mode reports its deletes and keeps through cleanupCount(), which
   calls thrillCount() here. Nothing in this file deletes or keeps anything.

   A file that goes to the trash just goes: no burn, no sound, no buzz. (Those
   were here until December 2026; the owner asked for them to be removed.)
   ========================================================================== */

const DANGEROUS_MODES = ["dangerous", "dgrid", "djunk", "dsimilar", "dfolders", "survivor"];
const THRILL_DEFAULTS = {
  rewardEveryMb: 500,
  rewardSeconds: 30,
  rewardAuto: true,
  toyCleanup: "delete",
  toyCleanupStep: 0.1,
  toyCleanupHurry: false,
};
const THRILL_KEYS = Object.keys(THRILL_DEFAULTS);
// Streaks are off until turned on, here or in Settings. Library-wide, so not
// in THRILL_KEYS: a mode reset leaves it alone. The day streak in the session
// stats (32-models.js) follows it too.
Object.assign(MODE_DEFAULTS, THRILL_DEFAULTS, { thrillBestStreak: 0, showStreaks: false });
Object.assign(PLAY_SETTING_RANGES, { toyCleanupStep: [0.05, 0.25] });
Object.assign(PLAY_SETTING_CHOICES, {
  rewardEveryMb: [0, 250, 500, 1000, 2000],
  rewardSeconds: [15, 30, 60],
  toyCleanup: ["off", "delete", "keep"],
});
PLAY_SETTING_SWITCHES.push("rewardAuto", "toyCleanupHurry", "showStreaks");
// Survivor registers itself after this file and adds the keys there.
["dangerous", "dgrid", "djunk", "dsimilar", "dfolders"].forEach((mode) => MODE_SETTING_KEYS[mode].push(...THRILL_KEYS));

const thrill = {
  streak: 0, lastAt: 0, comboTimer: 0,
  rewardsGiven: 0, banked: 0, autoTimer: 0, reward: null,
  toyLevel: 0, toyIdle: false, hurryTimer: 0,
};
// Deletes this close together keep a streak going. Grid and the other page
// modes take longer per decision than a swipe does.
const STREAK_WINDOW = { dangerous: 5000, survivor: 6000 };
const STREAK_PAGE_WINDOW = 25000;
const STREAK_MILESTONES = [5, 10, 25, 50, 100, 250, 500];
const HURRY_MS = 3000;

/* ---- the shared controls, in every Dangerous control center ---- */

const THRILL_SECTION = `
  <section class="cc-section">
    <h3>Rewards</h3>
    <p class="subtle">Every time you free this much, a short clip of what you Loved plays. Your marked moments come first.</p>
    <div class="segmented" role="group" aria-label="A reward every" data-setting="rewardEveryMb"><button type="button" class="segment" data-value="0">Off</button><button type="button" class="segment" data-value="250">250 MB</button><button type="button" class="segment" data-value="500">500 MB</button><button type="button" class="segment" data-value="1000">1 GB</button><button type="button" class="segment" data-value="2000">2 GB</button></div>
    <div class="segmented" role="group" aria-label="Reward length" data-setting="rewardSeconds"><button type="button" class="segment" data-value="15">15 s</button><button type="button" class="segment" data-value="30">30 s</button><button type="button" class="segment" data-value="60">1 min</button></div>
    <button class="switch-row" role="switch" aria-checked="true" data-setting="rewardAuto"><span>Play a reward as soon as it is earned</span><i aria-hidden="true"></i></button>
    <p class="subtle" data-thrill-reward></p>
  </section>
  <section class="cc-section">
    <h3>Streaks</h3>
    <button class="switch-row" role="switch" aria-checked="false" data-setting="showStreaks"><span>Count deletes close together</span><i aria-hidden="true"></i></button>
    <p class="subtle" data-thrill-streak></p>
  </section>
  <section class="cc-section">
    <h3>Toy</h3>
    <div class="segmented" role="group" aria-label="What pushes the toy up" data-setting="toyCleanup"><button type="button" class="segment" data-value="off">Off</button><button type="button" class="segment" data-value="delete">Deletes</button><button type="button" class="segment" data-value="keep">Keeps</button></div>
    <label class="range-row"><span>Step per file</span><strong data-value-for="toyCleanupStep" data-format="pct"></strong><input type="range" min="0.05" max="0.25" step="0.05" data-setting="toyCleanupStep" /></label>
    <button class="switch-row" role="switch" aria-checked="false" data-setting="toyCleanupHurry"><span>Toy stops if you wait more than 3 s</span><i aria-hidden="true"></i></button>
    <p class="subtle" data-thrill-toy></p>
  </section>`;

// Deferred scripts run once the page is parsed and before DOMContentLoaded,
// so the sections are in place when bindCleanup() binds every data-setting.
// Each mode's tool bar also gets the Reward button, shown while one waits.
DANGEROUS_MODES.forEach((mode) => {
  const tune = document.querySelector(`#${mode}Drawer [data-panel="tune"]`);
  const keys = tune?.querySelector(".cc-keys");
  if (keys) keys.insertAdjacentHTML("beforebegin", THRILL_SECTION);
  const tools = document.querySelector(`#${mode}Mode .stage-toolbar .tool-button`);
  tools?.insertAdjacentHTML("beforebegin", '<button class="tool-button reward-tool" data-reward-play hidden aria-label="Play a reward (R)"><svg aria-hidden="true"><use href="#i-heart" /></svg><span class="label">Reward</span></button>');
});

function thrillSettingChanged(key) {
  if (key === "rewardEveryMb") {
    // A new rate counts from here: no pile of rewards for what was freed before.
    const every = rewardEvery();
    thrill.rewardsGiven = every ? Math.floor(cleanup.freed / every) : 0;
  }
  if (key === "showStreaks") {
    if (!state.settings.showStreaks) {
      thrill.streak = 0;
      window.clearTimeout(thrill.comboTimer);
      const node = el("thrillCombo");
      if (node) node.hidden = true;
    }
    renderSessionHistory();
  }
  if (key.startsWith("toyCleanup")) {
    if (state.settings.toyCleanup === "off") {
      thrill.toyLevel = 0;
      if (!thrill.reward) toyStop();
    }
    armHurry();
    applyThrillToy();
  }
  syncThrillNotes();
  renderCleanupMeters();
}

function syncThrillNotes() {
  const every = rewardEvery();
  const rewardNote = !every
    ? "Rewards are off."
    : rewardSource()
      ? `${thrill.banked ? `${plural(thrill.banked, "reward", "rewards")} waiting. ` : ""}Clips come from your ${rewardSource().level === "love" ? "Loved" : "liked"} files.`
      : "Nothing is Loved yet, so there is nothing to play. ↑ in Swipe keeps and Loves a file.";
  const best = Number(state.settings.thrillBestStreak) || 0;
  const streakNote = !state.settings.showStreaks
    ? "Streaks are off."
    : best ? `Best purge streak: ×${best}. Deletes close together build one; a keep does not break it.` : "Deletes close together build a purge streak; a keep does not break it.";
  const toyNote = state.settings.toyCleanup === "off"
    ? "The toy is left alone here."
    : !toyConnected()
      ? "No toy connected. Connect one in Settings → Toy."
      : `Now at ${Math.round((thrill.toyIdle ? 0 : thrill.toyLevel) * 100)}% (Max intensity in Settings scales it).`;
  document.querySelectorAll("[data-thrill-reward]").forEach((node) => (node.textContent = rewardNote));
  document.querySelectorAll("[data-thrill-streak]").forEach((node) => (node.textContent = streakNote));
  document.querySelectorAll("[data-thrill-toy]").forEach((node) => (node.textContent = toyNote));
}

/* ---- what every delete and keep reports ---- */

function thrillCount(action, bytes, count) {
  if (!DANGEROUS_MODES.includes(state.currentMode) || !count) return;
  const now = Date.now();
  if (action === "delete") {
    const milestone = state.settings.showStreaks ? growStreak(now, count) : undefined;
    showCombo(milestone);
  } else if (action === "keep") {
    // A keep is a decision too: it keeps the streak alive without adding to it.
    if (thrill.streak) thrill.lastAt = now;
  } else if (action === "restore") {
    thrill.streak = Math.max(0, thrill.streak - count);
  }
  stepThrillToy(action, count);
  if (action === "delete" || action === "restore") checkRewards();
  syncThrillNotes();
}

/* ---- the purge streak ---- */

// Only with streaks on: off, thrill.streak stays 0, so there is no combo and
// no milestone. Returns the milestone just passed, if any.
function growStreak(now, count) {
  const gap = STREAK_WINDOW[state.currentMode] || STREAK_PAGE_WINDOW;
  const before = now - thrill.lastAt <= gap ? thrill.streak : 0;
  thrill.streak = before + count;
  thrill.lastAt = now;
  const best = Number(state.settings.thrillBestStreak) || 0;
  if (thrill.streak > best) {
    state.settings.thrillBestStreak = thrill.streak;
    queueSettingsSave();
  }
  return STREAK_MILESTONES.filter((step) => before < step && thrill.streak >= step).pop();
}

function comboNode() {
  let node = el("thrillCombo");
  if (!node) {
    node = document.createElement("div");
    node.id = "thrillCombo";
    node.className = "thrill-combo";
    node.setAttribute("aria-hidden", "true");
    node.hidden = true;
    node.innerHTML = "<strong></strong><span></span>";
    document.body.append(node);
  }
  return node;
}

function showCombo(milestone) {
  if (thrill.streak < 2) return;
  const node = comboNode();
  node.querySelector("strong").textContent = `×${thrill.streak}`;
  node.querySelector("span").textContent = milestone ? "Purge streak!" : "purge streak";
  node.classList.toggle("is-milestone", !!milestone);
  node.hidden = false;
  // Restart the pop on every delete.
  node.classList.remove("is-pop");
  void node.offsetWidth;
  node.classList.add("is-pop");
  window.clearTimeout(thrill.comboTimer);
  thrill.comboTimer = window.setTimeout(() => (node.hidden = true), milestone ? 2200 : 1400);
}

/* ---- toy ---- */

function stepThrillToy(action, count) {
  const mode = state.settings.toyCleanup;
  if (mode === "off") return;
  const direction = (mode === "delete"
    ? { delete: 1, keep: -1, restore: -1, unkeep: 1 }
    : { keep: 1, delete: -1, unkeep: -1, restore: 1 })[action];
  if (!direction) return;
  // Back from a pause for waiting too long: pick up at half of where it was.
  if (thrill.toyIdle) {
    thrill.toyIdle = false;
    thrill.toyLevel *= 0.5;
  }
  const step = Number(state.settings.toyCleanupStep) || 0.1;
  thrill.toyLevel = clampNumber(thrill.toyLevel + direction * step * count, 0, 1);
  armHurry();
  applyThrillToy();
}

function applyThrillToy() {
  if (thrill.reward || state.settings.toyCleanup === "off" || !DANGEROUS_MODES.includes(state.currentMode)) return;
  toySet(thrill.toyIdle ? 0 : thrill.toyLevel);
}

// "Stops if you wait": every decision restarts a 3 s clock.
function armHurry() {
  window.clearTimeout(thrill.hurryTimer);
  if (!state.settings.toyCleanupHurry || state.settings.toyCleanup === "off" || !thrill.toyLevel) return;
  thrill.hurryTimer = window.setTimeout(() => {
    if (thrill.reward || !DANGEROUS_MODES.includes(state.currentMode)) return;
    thrill.toyIdle = true;
    toySet(0);
    syncThrillNotes();
  }, HURRY_MS);
}

// A Dangerous mode came on screen (again): the toy picks up where it was.
function thrillEnter() {
  if (!DANGEROUS_MODES.includes(state.currentMode)) return;
  applyThrillToy();
  armHurry();
  syncThrillNotes();
  syncRewardReady();
}

// Leaving or hiding the tab: everything stops (quietAllModes).
function thrillQuiet() {
  window.clearTimeout(thrill.hurryTimer);
  window.clearTimeout(thrill.autoTimer);
  endReward();
  syncRewardReady();
}

/* ---- rewards ---- */

function rewardEvery() {
  return (Number(state.settings.rewardEveryMb) || 0) * MB;
}

function checkRewards() {
  const every = rewardEvery();
  if (!every) return;
  // Counted from what is freed now, not from deletes: deleting and undoing
  // the same file again never earns twice.
  const earned = Math.floor(cleanup.freed / every);
  if (earned <= thrill.rewardsGiven) return;
  thrill.banked += earned - thrill.rewardsGiven;
  thrill.rewardsGiven = earned;
  syncRewardReady();
  if (state.settings.rewardAuto !== false) {
    window.clearTimeout(thrill.autoTimer);
    // A beat later, so the next file is on screen before the reward covers it.
    thrill.autoTimer = window.setTimeout(() => playReward(true), 900);
  }
}

// Progress to the next reward, for the "freed this visit" line.
function rewardMeterText() {
  const every = rewardEvery();
  if (!every) return "";
  return `next reward in ${formatSize(every - (cleanup.freed % every))}`;
}

// Loved first, then liked. Marked moments beat whole clips, clips beat photos.
function rewardSource() {
  for (const level of ["love", "like"]) {
    const videos = (state.library.videos || []).filter((item) => item.rating === level);
    const moments = videos.flatMap((item) => (marksFor(item.path) || []).map(([start, end]) => ({ item: { ...item, kind: "video" }, start, end })));
    if (moments.length) return { level, list: moments };
    if (videos.length) return { level, list: videos.map((item) => ({ item: { ...item, kind: "video" }, start: null, end: null })) };
    const photos = (state.library.images || []).filter((item) => item.rating === level);
    if (photos.length) return { level, list: photos.map((item) => ({ item: { ...item, kind: "photo" } })) };
  }
  return null;
}

function syncRewardReady() {
  const show = thrill.banked > 0 && !thrill.reward && !!rewardEvery();
  document.querySelectorAll("[data-reward-play]").forEach((button) => {
    button.hidden = !show;
    button.querySelector(".label").textContent = thrill.banked > 1 ? `Reward ×${thrill.banked}` : "Reward";
  });
}

function playReward(auto) {
  if (thrill.reward || !thrill.banked || !DANGEROUS_MODES.includes(state.currentMode) || state.locked || document.hidden) return;
  if (blitz.running) {
    // A Blitz round is on the clock; its reward waits for the end.
    if (!auto) toast("Your reward waits until the Blitz is over.");
    return;
  }
  const source = rewardSource();
  if (!source) {
    if (!auto) toast("Nothing is Loved yet, so there is nothing to play. ↑ in Swipe keeps and Loves a file.");
    return;
  }
  thrill.banked -= 1;
  const seconds = Number(state.settings.rewardSeconds) || 30;
  // Whatever plays in the mode underneath pauses, and comes back after.
  const paused = [...document.querySelectorAll(".mode-panel.active video, #cleanupViewerVideo")].filter((video) => !video.paused);
  paused.forEach((video) => video.pause());
  const list = [...source.list];
  shuffleArray(list);
  thrill.reward = {
    list,
    index: 0,
    seconds,
    endsAt: Date.now() + seconds * 1000,
    paused,
    timer: window.setInterval(tickReward, 200),
    photoTimer: 0,
    entry: null,
  };
  el("rewardTitle").textContent = auto ? "Reward earned" : "Reward";
  el("rewardOverlay").hidden = false;
  syncRewardReady();
  nextRewardEntry();
  tickReward();
  el("rewardDone").focus({ preventScroll: true });
}

function nextRewardEntry() {
  const reward = thrill.reward;
  if (!reward) return;
  const entry = reward.list[reward.index % reward.list.length];
  reward.index += 1;
  reward.entry = entry;
  window.clearTimeout(reward.photoTimer);
  const image = el("rewardImage"), video = el("rewardVideo");
  const isVideo = entry.item.kind === "video";
  image.hidden = isVideo;
  video.hidden = !isVideo;
  el("rewardNote").textContent = entry.item.name || "";
  if (isVideo) {
    image.removeAttribute("src");
    video.muted = !state.audioUnlocked;
    playerFor(video).load(entry.item, {
      start: duration => entry.start ?? (duration > 8 ? duration * (0.2 + Math.random() * 0.5) : 0),
      autoplay: () => thrill.reward === reward && reward.entry === entry,
    });
  } else {
    playerFor(video).release();
    image.src = mediaUrl(entry.item.path);
    // Photos change every few seconds; one photo alone just stays.
    if (reward.list.length > 1) reward.photoTimer = window.setTimeout(nextRewardEntry, 5000);
  }
}

function rewardVideoTime(video) {
  const reward = thrill.reward;
  const entry = reward?.entry;
  if (!entry || entry.item.kind !== "video" || entry.end == null) return;
  // A marked moment ends where you marked it; the next one follows.
  if (video.currentTime >= entry.end - 0.06) {
    if (reward.list.length > 1) nextRewardEntry();
    else video.currentTime = entry.start;
  }
}

// A clip that cannot be played is reported broken by the player; the reward
// goes on with the rest of its list, or ends if that was the only one.
function dropBrokenReward(item) {
  const reward = thrill.reward;
  if (!reward) return;
  reward.list = reward.list.filter((entry) => entry.item.path !== item?.path);
  if (reward.list.length) nextRewardEntry();
  else endReward();
}

function tickReward() {
  const reward = thrill.reward;
  if (!reward) return;
  const left = Math.max(0, reward.endsAt - Date.now());
  const progress = 1 - left / (reward.seconds * 1000);
  el("rewardClock").textContent = formatClock(Math.ceil(left / 1000));
  el("rewardFill").style.width = `${Math.round(progress * 100)}%`;
  // The toy builds through the reward, whatever cleaning had it at.
  if (state.settings.toyCleanup !== "off") toySet(lerp(0.35, 1, progress));
  if (!left) endReward();
}

function endReward() {
  const reward = thrill.reward;
  if (!reward) return;
  thrill.reward = null;
  window.clearInterval(reward.timer);
  window.clearTimeout(reward.photoTimer);
  el("rewardOverlay").hidden = true;
  playerFor(el("rewardVideo")).release();
  el("rewardImage").removeAttribute("src");
  if (DANGEROUS_MODES.includes(state.currentMode) && !document.hidden) {
    reward.paused.forEach((video) => video.isConnected && video.getAttribute("src") && video.play().catch(() => {}));
    if (state.settings.toyCleanup !== "off") {
      // Back to where cleaning had it.
      toySet(0);
      applyThrillToy();
      armHurry();
    }
  }
  syncRewardReady();
  syncThrillNotes();
}

// While a reward plays it owns the keyboard, so an arrow meant to end it
// never deletes the file underneath.
function rewardKeys(event) {
  if (thrill.reward) {
    event.preventDefault();
    event.stopImmediatePropagation();
    if (event.key === "Escape" || event.key === "Enter") endReward();
    else if (event.key === " ") {
      if (!el("rewardVideo").hidden) playerFor(el("rewardVideo")).toggle();
    }
    return;
  }
  if (event.key.toLowerCase() === "r" && thrill.banked && DANGEROUS_MODES.includes(state.currentMode)
    && !isTyping() && !event.metaKey && !event.ctrlKey && !event.altKey && !state.activeDrawer) {
    event.preventDefault();
    event.stopImmediatePropagation();
    playReward(false);
  }
}

document.addEventListener("DOMContentLoaded", () => {
  window.addEventListener("keydown", rewardKeys, true);
  document.querySelectorAll("[data-reward-play]").forEach((button) => button.addEventListener("click", () => playReward(false)));
  el("rewardDone").addEventListener("click", endReward);
  // Sound follows the app-wide switch (set in nextRewardEntry), so no volumeKey.
  attachPlayer(el("rewardVideo"), {
    onTime: rewardVideoTime,
    onEnded: () => thrill.reward && nextRewardEntry(),
    onBroken: dropBrokenReward,
  });
  document.addEventListener("visibilitychange", () => {
    if (!document.hidden && !state.locked) thrillEnter();
  });
  syncThrillNotes();
});
