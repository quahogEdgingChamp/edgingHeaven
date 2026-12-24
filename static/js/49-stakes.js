/* ==========================================================================
   Dangerous — Grip, Fuse and Verdict: one file at stake

   The other Dangerous modes clear out many files. These are played for the
   ride: a round is about one file, you see which one before anything starts,
   and at most that one file is lost.

     Grip     hold the screen to play; letting go rests you, but rest runs out
     Fuse     a fuse of hidden length; tap out to bank the time before it blows
     Verdict  every edge improves the file's odds; at the end you find out

   Rules every round keeps:
   - The odds and limits on screen are the real ones. No staged near misses.
   - Stop, leaving, a locked screen or an open sheet never cost the file. Time
     stands still and the toy is off until you go on.
   - Only stakeLose() deletes. It moves the file into .heaven-trash like the
     other modes, without sound or effects, and Undo brings it back.
   - A round keeps the settings it started with.
   ========================================================================== */

const STAKE_MODES = ["grip", "fuse", "verdict"];
// The first seconds of every rest are free, so a slip or a touch the browser
// takes away costs nothing.
const GRIP_FREE_SECONDS = 2;
// A Fuse cannot blow in the first quarter of its longest time.
const FUSE_SAFE = 0.25;
// Every next fuse is a tenth shorter, down to this share of the first.
const FUSE_SHRINK = 0.9;
const FUSE_SHORTEST = 0.4;
// A second tap this soon after the first is a double tap, not a decision.
const STAKE_TAP_GAP = 0.6;
// An edge counts for the verdict after this much play since the last one.
const VERDICT_EDGE_GAP = 30;
const VERDICT_TOP_ODDS = 95;
const VERDICT_REVEAL_SECONDS = 3;

const STAKE_DEFAULTS = { stakesPool: "open", stakesLoss: "trash", stakesKind: "all", stakesTap: false, stakesVolume: 0.4 };

Object.assign(PLAY_SETTING_RANGES, {
  stakesVolume: [0, 1],
  gripMinutes: [1, 15], gripRest: [20, 300], gripClimb: [10, 120],
  fuseMinutes: [1, 15], fuseLongest: [20, 240], fuseRest: [5, 60],
  verdictMinutes: [2, 45], verdictStart: [0, 80], verdictPerEdge: [2, 30], verdictRest: [5, 60],
});
Object.assign(PLAY_SETTING_CHOICES, {
  stakesPool: ["open", "liked", "loved"], stakesLoss: ["trash", "bluff"], stakesKind: ["all", "photos", "videos"],
});
PLAY_SETTING_SWITCHES.push("stakesTap", "verdictCompany");
SETTING_FORMATS.percent = (value) => `${value}%`;

const STAKE_POOL_WORDS = { open: "a file you have not kept yet", liked: "a file you kept", loved: "a file you Love" };

function stakeStory(sentence) {
  const s = state.settings;
  const loss = s.stakesLoss === "bluff" ? "If you lose, nothing is deleted." : "If you lose, it goes to the trash; Undo brings it back.";
  return `At stake: ${STAKE_POOL_WORDS[s.stakesPool] || STAKE_POOL_WORDS.open}. ${sentence} ${loss}`;
}

registerModeUI("grip", {
  card: {
    name: "Grip",
    blurb: "Hold the screen to play and to save one file. Letting go rests you, but rest runs out.",
    icon: "M7 11V8h3v3M10 11V6h3v5M13 11V6h3v5M16 11V8h3v7l-3 6H9l-5-7 3-2",
    stat: () => `hold ${state.settings.gripMinutes ?? 4} min`,
  },
  defaults: { ...STAKE_DEFAULTS, gripMinutes: 4, gripRest: 90, gripClimb: 40 },
  presets: {
    gentle: { gripMinutes: 2, gripRest: 120, gripClimb: 60 },
    firm: { gripMinutes: 4, gripRest: 90, gripClimb: 40 },
    brutal: { gripMinutes: 8, gripRest: 60, gripClimb: 25 },
  },
  summary: () => stakeStory(`Hold for ${state.settings.gripMinutes} min in total to save it, with ${SETTING_FORMATS.ramp(state.settings.gripRest)} of rest to spend.`),
});

registerModeUI("fuse", {
  card: {
    name: "Fuse",
    blurb: "A fuse of hidden length. Tap out at the edge to bank the time before it burns through.",
    icon: "M10 9a6 6 0 1 0 5 5M14 10l3-3M17 7c0-3 3-1 3-4M20 8l1 1M15 3l-1-1",
    stat: () => `bank ${state.settings.fuseMinutes ?? 4} min`,
  },
  defaults: { ...STAKE_DEFAULTS, fuseMinutes: 4, fuseLongest: 90, fuseRest: 25 },
  presets: {
    gentle: { fuseMinutes: 2, fuseLongest: 120, fuseRest: 30 },
    tricky: { fuseMinutes: 4, fuseLongest: 90, fuseRest: 25 },
    brutal: { fuseMinutes: 6, fuseLongest: 45, fuseRest: 15 },
  },
  summary: () => {
    const { low, high } = fuseBounds(state.settings.fuseLongest, 0);
    return stakeStory(`Bank ${state.settings.fuseMinutes} min to save it. The first fuse blows somewhere between ${formatClock(low)} and ${formatClock(high)}; each next one is a tenth shorter.`);
  },
});

registerModeUI("verdict", {
  card: {
    name: "Verdict",
    blurb: "A timed session with one file on trial. Every edge improves its odds; then you find out.",
    icon: "M12 4v16M7 20h10M5 7h14M5 7l-3 7h6zM19 7l-3 7h6z",
    stat: () => `${state.settings.verdictMinutes ?? 10} min`,
  },
  defaults: { ...STAKE_DEFAULTS, verdictMinutes: 10, verdictStart: 20, verdictPerEdge: 12, verdictRest: 20, verdictCompany: true },
  presets: {
    gentle: { verdictMinutes: 6, verdictStart: 50, verdictPerEdge: 15, verdictRest: 30 },
    fair: { verdictMinutes: 10, verdictStart: 20, verdictPerEdge: 12, verdictRest: 20 },
    harsh: { verdictMinutes: 15, verdictStart: 5, verdictPerEdge: 8, verdictRest: 15 },
  },
  summary: () => {
    const s = state.settings;
    return stakeStory(`${s.verdictMinutes} min. It stays with ${s.verdictStart}% odds, plus ${s.verdictPerEdge}% for every edge, up to ${VERDICT_TOP_ODDS}%.`);
  },
});

/* ---- the panels ----
   Three modes, one layout: a scoreboard, the stage with the whole picture as
   one button, and a bar of actions before and after a round. Built here, before
   the app starts, so tabs, folders and sheets attach to them like to any mode. */

function stakeRange(label, key, format, min, max, step = 1) {
  return `<label class="range-row"><span>${label}</span><strong data-value-for="${key}" data-format="${format}"></strong><input type="range" min="${min}" max="${max}" step="${step}" data-setting="${key}" /></label>`;
}

function stakeSegments(label, key, options) {
  return `<div class="segmented" role="group" aria-label="${label}" data-setting="${key}">${options.map(([value, text]) => `<button type="button" class="segment" data-value="${value}">${text}</button>`).join("")}</div>`;
}

const STAKE_TUNE = {
  grip: {
    presets: [["gentle", "Gentle", "2 min, long rests"], ["firm", "Firm", "4 min"], ["brutal", "Brutal", "8 min, little rest"]],
    rows: [["Hold in total", "gripMinutes", "min", 1, 15], ["Rest you can spend", "gripRest", "ramp", 20, 300, 5], ["Full power after", "gripClimb", "s", 10, 120, 5]],
    keys: "Enter start · Space hold · → another file · L love · U undo",
  },
  fuse: {
    presets: [["gentle", "Gentle", "long fuses"], ["tricky", "Tricky", "anything goes"], ["brutal", "Brutal", "short fuses"]],
    rows: [["Time to bank", "fuseMinutes", "min", 1, 15], ["Longest fuse", "fuseLongest", "ramp", 20, 240, 5], ["Rest after each", "fuseRest", "s", 5, 60, 5]],
    keys: "Enter start · Space light it, tap out · → another file · L love · U undo",
  },
  verdict: {
    presets: [["gentle", "Gentle", "good odds"], ["fair", "Fair", "you earn it"], ["harsh", "Harsh", "earn every bit"]],
    rows: [["Session", "verdictMinutes", "min", 2, 45], ["Odds to begin with", "verdictStart", "percent", 0, 80, 5], ["Each edge adds", "verdictPerEdge", "percent", 2, 30], ["Rest after an edge", "verdictRest", "s", 5, 60, 5]],
    keys: "Enter start · Space edge, or hold for the verdict · → another file · L love · U undo",
  },
};

function stakePanel(mode) {
  const { name } = MODE_CARDS.find((card) => card.mode === mode);
  const tune = STAKE_TUNE[mode];
  const icon = (id) => `<svg aria-hidden="true"><use href="#i-${id}" /></svg>`;
  return `
  <section id="${mode}Mode" class="mode-panel" aria-label="${name}">
    <div class="stream-layout stake-layout">
      <div class="stage-toolbar">
        <button id="${mode}FocusToggle" class="tool-button focus-toggle" aria-label="Focus">${icon("focus")}<span class="label">Focus</span></button>
        <button id="${mode}DrawerToggle" class="tool-button drawer-toggle" aria-label="Controls">${icon("adjust")}<span class="label">Adjust</span></button>
      </div>
      <div class="stake-board">
        <div class="stake-cell"><span id="${mode}LabelA"></span><strong id="${mode}ValueA"></strong><div class="stake-bar"><i id="${mode}BarFill"></i></div></div>
        <div class="stake-cell"><span id="${mode}LabelB"></span><strong id="${mode}ValueB"></strong><div class="stake-bar is-${mode}"><i id="${mode}BarB"></i></div></div>
        <p id="${mode}Hint" class="stake-hint"></p>
      </div>
      <div id="${mode}Stage" class="stream-stage play-stage stake-stage" data-active-kind="idle" data-phase="idle" data-hud="full" data-stake="idle">
        <img class="ps-photo" alt="" draggable="false" />
        <div class="ps-video-shell"><video class="ps-video" playsinline preload="metadata"></video></div>
        <div class="play-hud" role="status">
          <p id="${mode}Cue" class="play-cue"></p>
          <p id="${mode}Big" class="play-big" aria-hidden="true"></p>
          <p id="${mode}Sub" class="play-sub"></p>
        </div>
        <div class="stage-meta">
          <h2 id="${mode}Name"></h2>
          <div class="meta-line"><span id="${mode}Folder" class="subtle"></span><span id="${mode}Status" class="subtle meta-status"></span></div>
        </div>
        <div id="${mode}Empty" class="play-empty" hidden><h2>Nothing to put at stake.</h2><p>Widen the folders, or change what is at stake under Options.</p></div>
      </div>
      <div id="${mode}Actions" class="dangerous-actions stake-actions">
        <button id="${mode}Another" class="deck-button" type="button">${icon("shuffle")}<span>Another</span></button>
        <button id="${mode}Risk" class="deck-button delete" type="button"><span>Risk it</span></button>
        <button id="${mode}Undo" class="deck-button" type="button" hidden>${icon("undo")}<span>Undo</span></button>
        <button id="${mode}Love" class="deck-button" type="button" hidden>${icon("heart")}<span>Love it</span></button>
        <button id="${mode}Next" class="deck-button keep" type="button" hidden><span>Next file</span></button>
      </div>
      <div id="${mode}Run" class="act-row stake-run" hidden>
        <button id="${mode}ToggleButton" class="tool-button session-toggle" aria-label="Stop" hidden>${icon("stop")}<span class="label">Stop</span></button>
        <span id="${mode}Do" class="stake-do" aria-hidden="true"></span>
      </div>
      <button id="${mode}Pad" type="button" class="stake-pad" hidden></button>

      <aside id="${mode}Drawer" class="drawer control-panel" data-mode="${mode}" aria-hidden="true">
        <header class="drawer-header">
          <div class="drawer-title"><span class="drawer-kicker">Controls</span><h2>${name}</h2></div>
          <button id="${mode}DrawerClose" class="icon-button" aria-label="Close controls">${icon("close")}</button>
        </header>
        <div class="drawer-body" data-panel="tune">
          <p id="${mode}Summary" class="drawer-summary"></p>
          <section class="cc-section">
            <h3>Feel</h3>
            <div id="${mode}Preset" class="preset-grid" role="group" aria-label="Feel">${tune.presets.map(([key, title, note]) => `<button type="button" class="preset" data-preset="${key}"><strong>${title}</strong><small>${note}</small></button>`).join("")}</div>
          </section>
          <section class="cc-section">
            <h3>At stake</h3>
            ${stakeSegments("What is at stake", "stakesPool", [["open", "Not kept yet"], ["liked", "Liked"], ["loved", "Loved"]])}
            ${stakeSegments("If you lose", "stakesLoss", [["trash", "Lose it"], ["bluff", "Only a bluff"]])}
            <p class="subtle">Lose it: the file goes to the trash, and Undo brings it back. Only a bluff: nothing is ever deleted.</p>
          </section>
          <section class="cc-section">
            <h3>The round</h3>
            ${tune.rows.map((row) => stakeRange(...row)).join("")}
            ${mode === "verdict" ? '<button class="switch-row" role="switch" aria-checked="false" data-setting="verdictCompany"><span>Mix in others from the same model</span><i aria-hidden="true"></i></button>' : ""}
            ${mode === "fuse" ? "" : `<button class="switch-row" role="switch" aria-checked="false" data-setting="stakesTap"><span>${mode === "grip" ? "Tap to hold, tap to let go" : "Tap for the verdict, no holding"}</span><i aria-hidden="true"></i></button>`}
            <p class="subtle">A round keeps the settings it started with.</p>
          </section>
          <section class="cc-section">
            <h3>Media</h3>
            ${stakeSegments("Media kind", "stakesKind", [["all", "Both"], ["photos", "Photos"], ["videos", "Videos"]])}
          </section>
          <section class="cc-section">
            <h3>Clip sound</h3>
            <button class="sound-toggle" data-global-sound aria-pressed="false">Sound off</button>
            ${stakeRange("Clip volume", "stakesVolume", "pct", 0, 1, 0.01)}
          </section>
          <p class="cc-keys">${tune.keys}</p>
        </div>
        <footer class="drawer-footer">
          <button id="${mode}Restart" class="primary-button">${icon("shuffle")}Another file</button>
          <button id="${mode}ResetSettingsButton" class="text-button">${icon("reset")}Defaults</button>
        </footer>
      </aside>
    </div>
  </section>`;
}

document.getElementById("survivorMode").insertAdjacentHTML("afterend", STAKE_MODES.map(stakePanel).join(""));

/* ---- a round ----
   phase: idle   the file is shown, nothing is at stake
          ready  the round waits for you (time stands still)
          on     playing, the level climbs
          rest   hands off
          reveal Verdict only: hold to find out
          won, lost, bluff */

function newStake(mode) {
  return { mode, stage: null, clock: null, bound: false, item: null, phase: "idle", paused: false, pressed: false, busy: false,
    last: 0, level: 0, edges: 0, rules: {}, held: 0, restLeft: 0, since: 0, bank: 0, burn: 0, fuse: 0, cycle: 0, odds: 0, revealing: 0, nextSwap: 0, swaps: 0, note: "" };
}

const stakes = Object.fromEntries(STAKE_MODES.map((mode) => [mode, newStake(mode)]));

function stakeRunning(round) {
  return ["ready", "on", "rest", "reveal"].includes(round.phase);
}

function stakePool(mode) {
  const { stakesKind, stakesPool } = state.settings;
  const wanted = { liked: (item) => item.rating === "like", loved: (item) => item.rating === "love" }[stakesPool]
    || ((item) => item.rating !== "like" && item.rating !== "love" && !keptHere(item));
  return cleanupItems(mode, stakesKind || "all").filter(wanted);
}

// Clips first: a round looks at one file for minutes. Photos still come up.
function pickStake(round) {
  const pool = stakePool(round.mode);
  const clips = pool.filter((item) => item.kind === "video");
  const photos = pool.filter((item) => item.kind === "photo");
  return round.stage.pick(clips.length && (!photos.length || Math.random() < 0.65) ? clips : photos);
}

function dealStake(round) {
  round.phase = "idle";
  round.paused = false;
  round.stage.freeze(false);
  round.item = pickStake(round);
  if (round.item) round.stage.show(round.item);
  else round.stage.clear();
  stakeLevel(round, 0);
  renderStake(round);
}

function startStake(round) {
  if (!round.item || round.busy || stakeRunning(round)) return;
  const s = state.settings;
  Object.assign(round, { pointer: undefined, paused: false, pressed: false, last: 0, edges: 0, held: 0, since: 0, bank: 0, burn: 0, cycle: 0, revealing: 0, swaps: 0, note: "", failed: false });
  // A read-only drive cannot lose anything, so the round says so from the start.
  round.rules = {
    bluff: s.stakesLoss === "bluff" || !state.canTrash, tap: s.stakesTap,
    goal: (round.mode === "grip" ? s.gripMinutes : round.mode === "fuse" ? s.fuseMinutes : s.verdictMinutes) * 60,
    rest: round.mode === "grip" ? s.gripRest : round.mode === "fuse" ? s.fuseRest : s.verdictRest,
    climb: s.gripClimb, longest: s.fuseLongest, perEdge: s.verdictPerEdge, company: s.verdictCompany,
  };
  round.restLeft = round.rules.rest;
  round.odds = s.verdictStart;
  round.clock.start();
  if (round.mode === "fuse") lightNextFuse(round);
  setStakePhase(round, round.mode === "verdict" ? "on" : "ready");
  round.nextSwap = 12;
  el(`${round.mode}Pad`).focus({ preventScroll: true });
}

function setStakePhase(round, phase) {
  round.phase = phase;
  round.since = 0;
  const still = ["ready", "rest", "reveal"].includes(phase);
  if (round.stage.frozen !== still) round.stage.freeze(still);
  if (phase !== "on") stakeLevel(round, 0);
  renderStake(round);
}

// How hard it goes, 0 to 1: the toy, the speed of a clip, how close a photo is.
function stakeLevel(round, level) {
  round.level = level;
  if (state.currentMode === round.mode) toySet(level);
  const zoom = REDUCED_MOTION.matches ? 1 : 1 + 0.2 * level;
  round.stage.root.style.setProperty("--zoom", zoom.toFixed(3));
  const rate = Math.round((0.95 + 0.3 * level) * 20) / 20;
  if (rate !== round.stage.rate && round.stage.item?.kind === "video") round.stage.setRate(rate);
}

function fuseBounds(longest, cycle) {
  const high = longest * Math.max(FUSE_SHORTEST, FUSE_SHRINK ** cycle);
  return { low: high * FUSE_SAFE, high };
}

function lightNextFuse(round) {
  const { low, high } = fuseBounds(round.rules.longest, round.cycle);
  round.low = low;
  round.high = high;
  round.fuse = randomBetween(low, high);
  round.burn = 0;
}

/* ---- your finger ---- */

function pressStake(round) {
  if (!stakeRunning(round) || round.busy) return;
  if (round.paused) {
    resumeStake(round);
    if (round.mode !== "grip" && round.phase !== "reveal") return;
  }
  if (round.pressed && round.rules.tap) {
    round.pressed = false;
    return letGoOfStake(round);
  }
  round.pressed = true;
  if (round.mode === "grip") {
    setStakePhase(round, "on");
  } else if (round.phase === "reveal") {
    renderStake(round);
  } else if (round.mode === "fuse") {
    if (round.phase === "ready") setStakePhase(round, "on");
    else if (round.phase === "on" && round.since >= STAKE_TAP_GAP) bankFuse(round);
  } else if (round.phase === "on" && round.since >= STAKE_TAP_GAP) {
    edgeVerdict(round);
  }
}

function releaseStake(round) {
  // With "tap to hold" on, lifting the finger means nothing in Grip and at
  // the verdict; the next tap (or the verdict itself) ends it.
  if (!round.pressed || (round.rules.tap && (round.mode === "grip" || round.phase === "reveal"))) return;
  round.pressed = false;
  letGoOfStake(round);
}

function letGoOfStake(round) {
  if (round.phase === "reveal") {
    round.revealing = 0;
    stakeLevel(round, 0);
    renderStake(round);
  } else if (round.mode === "grip" && round.phase === "on") {
    // A real rest, not a slip.
    if (round.since >= 10) round.edges += 1;
    setStakePhase(round, "rest");
  }
}

function bankFuse(round) {
  round.bank += round.burn;
  round.edges += 1;
  round.cycle += 1;
  round.note = `${formatClock(round.burn)} banked.`;
  round.restLeft = round.rules.rest;
  lightNextFuse(round);
  setStakePhase(round, "rest");
}

// The rest is always yours. The odds only move after enough play, so tapping
// in a row does not buy the file.
function edgeVerdict(round) {
  const wait = VERDICT_EDGE_GAP - round.since;
  if (wait <= 0) {
    round.edges += 1;
    round.odds = Math.min(VERDICT_TOP_ODDS, round.odds + round.rules.perEdge);
    round.note = `Edge ${round.edges} counts. It stays with ${round.odds}% odds.`;
  } else {
    round.note = `Too soon to count, by ${Math.ceil(wait)}s of play. The rest is yours anyway.`;
  }
  if (round.stage.item?.path !== round.item.path) round.stage.show(round.item);
  round.restLeft = round.rules.rest;
  setStakePhase(round, "rest");
}

/* ---- time ---- */

function tickStake(round, elapsed) {
  const step = (elapsed - round.last) / 1000;
  round.last = elapsed;
  if (round.paused || !stakeRunning(round) || round.busy) return;
  // A sheet over the stage is not a rest you chose, and not a burning fuse.
  if (state.launcherOpen || (state.activeDrawer && !drawerIsDocked())) return pauseStake(round);
  round.since += step;
  TICKS[round.mode](round, step);
  if (stakeRunning(round)) syncStakeBoard(round);
}

const TICKS = {
  grip(round, step) {
    const { goal, climb } = round.rules;
    if (round.phase === "on") {
      round.held += step;
      if (round.held >= goal) return stakeWin(round);
      stakeLevel(round, lerp(0.25, 1, clampNumber(round.since / climb, 0, 1)) * lerp(0.75, 1, round.held / goal));
    } else if (round.phase === "rest" && round.since > GRIP_FREE_SECONDS) {
      round.restLeft -= step;
      if (round.restLeft <= 0) return stakeLose(round);
    }
  },
  fuse(round, step) {
    if (round.phase === "on") {
      round.burn += step;
      if (round.bank + round.burn >= round.rules.goal) {
        round.bank = round.rules.goal;
        return stakeWin(round);
      }
      if (round.burn >= round.fuse) return stakeLose(round);
      stakeLevel(round, lerp(0.35, 1, clampNumber(round.burn / round.high, 0, 1)) * lerp(0.8, 1, round.bank / round.rules.goal));
    } else if (round.phase === "rest") {
      round.restLeft -= step;
      if (round.restLeft <= 0) setStakePhase(round, "ready");
    }
  },
  verdict(round, step) {
    const { goal, company } = round.rules;
    if (round.phase === "reveal") {
      if (!round.pressed) return;
      round.revealing += step;
      stakeLevel(round, clampNumber(round.revealing / VERDICT_REVEAL_SECONDS, 0.2, 1));
      if (round.revealing >= VERDICT_REVEAL_SECONDS) (Math.random() * 100 < round.odds ? stakeWin : stakeLose)(round);
      return;
    }
    round.held += step;
    const progress = clampNumber(round.held / goal, 0, 1);
    if (round.phase === "rest") {
      round.restLeft -= step;
      if (round.restLeft > 0) return;
      if (progress < 1) return setStakePhase(round, "on");
    }
    if (progress >= 1) {
      round.pressed = false;
      if (round.stage.item?.path !== round.item.path) round.stage.show(round.item);
      return setStakePhase(round, "reveal");
    }
    stakeLevel(round, lerp(0.3, 1, progress));
    round.nextSwap -= step;
    if (company && round.nextSwap <= 0) {
      round.nextSwap = lerp(12, 5, progress);
      showCompany(round);
    }
  },
};

// Verdict is long, so others from the same model keep the file on trial
// company. It comes back every third picture and at every edge.
function showCompany(round) {
  round.swaps += 1;
  const model = (round.item.folder || "").split("/")[0];
  const others = round.swaps % 3 === 0 ? [] : cleanupItems("verdict", state.settings.stakesKind || "all")
    .filter((item) => (item.folder || "").split("/")[0] === model && item.path !== round.item.path);
  const next = others.length ? round.stage.pick(others) : round.item;
  if (next && next.path !== round.stage.item?.path) round.stage.show(next);
  renderStake(round);
}

function pauseStake(round) {
  if (!stakeRunning(round) || round.paused) return;
  // Leaving in the middle of a grip is not a rest that costs anything.
  round.pressed = false;
  round.revealing = 0;
  round.paused = true;
  round.clock.pause();
  round.stage.freeze(true);
  stakeLevel(round, 0);
  renderStake(round);
}

function resumeStake(round) {
  round.paused = false;
  round.stage.freeze(["ready", "rest", "reveal"].includes(round.phase));
  if (round.mode === "grip" && round.phase === "on") setStakePhase(round, "ready");
  round.last = round.clock.elapsed;
  round.clock.resume();
  renderStake(round);
}

/* ---- how it ends ---- */

function endStake(round, phase, ending) {
  const seconds = round.clock.elapsed / 1000;
  round.clock.stop();
  round.pressed = false;
  round.paused = false;
  round.phase = phase;
  stakeLevel(round, 0);
  toyStop();
  logSession(round.mode, seconds, round.edges, ending);
}

// Stop costs nothing, whatever the round was doing.
function stopStake(round) {
  if (!stakeRunning(round) || round.busy) return;
  endStake(round, "idle");
  if (round.stage.item?.path !== round.item.path) round.stage.show(round.item);
  round.stage.freeze(false);
  renderStake(round);
  toast("Stopped. The file is safe.");
}

async function stakeWin(round) {
  endStake(round, "won", "kept");
  if (round.stage.item?.path !== round.item.path) round.stage.show(round.item);
  round.stage.freeze(false);
  renderStake(round);
  try {
    // Saved here means kept in the other Dangerous modes too.
    await cleanupKeep([round.item]);
  } catch (error) {
    if (!(error instanceof LockedError)) toast("It stays, but that could not be saved. It may come up again.");
  }
}

// The only place a round deletes: one file, silently, with Undo.
async function stakeLose(round) {
  const { item, rules } = round;
  if (rules.bluff) {
    endStake(round, "bluff", "bluff");
    if (round.stage.item?.path !== item.path) round.stage.show(item);
    round.stage.freeze(false);
    return renderStake(round);
  }
  endStake(round, "lost", "gone");
  round.busy = true;
  round.stage.clear();
  renderStake(round);
  try {
    const result = await cleanupDelete([item]);
    if (!result.trashed.length) throw new Error(result.failed[0]?.error || "It could not be moved.");
    cleanup.history.push({ mode: round.mode, trashed: result.trashed, kept: [], library: result.library });
  } catch (error) {
    round.phase = "bluff";
    round.failed = true;
    if (!(error instanceof LockedError)) toast(error.message);
    round.stage.show(item);
  } finally {
    round.busy = false;
    renderStake(round);
  }
}

async function undoStake(round) {
  if (round.busy || round.phase !== "lost") return;
  round.busy = true;
  renderStake(round);
  const entry = await cleanupUndo(round.mode);
  round.busy = false;
  if (entry) {
    round.phase = "idle";
    round.stage.freeze(false);
    round.stage.show(round.item);
    toast(`${round.item.name} is back.`);
  }
  renderStake(round);
}

/* ---- what the page says ---- */

function stakeCue(round) {
  if (round.paused) return ["hold", "Paused", "", "Nothing is running down. Tap to go on."];
  const { mode, phase, rules } = round;
  if (phase === "won") {
    const how = mode === "grip" ? `Held for ${formatClock(rules.goal)}` : mode === "fuse" ? `${formatClock(rules.goal)} banked` : `The odds were ${round.odds}%`;
    return ["finish", "It stays", "", `${how}${round.edges ? `, ${plural(round.edges, "edge", "edges")}` : ""}.`];
  }
  // A fuse says how long it really was.
  const blew = mode === "fuse" ? `It blew at ${formatClock(round.fuse)}. ` : "";
  if (phase === "lost") return ["deny", "Gone", "", `${blew}${round.item.name} is in the trash. Undo brings it back.`];
  if (phase === "bluff") return ["deny", round.failed ? "Still here" : "Bluff", "", round.failed ? "You lost, but it could not be moved." : `${blew}You lost, and nothing was deleted.`];
  if (phase === "ready" && mode === "grip") return ["finish", rules.tap ? "Tap" : "Hold", "", rules.tap ? "Tap anywhere to take hold." : "Press anywhere and keep holding."];
  if (phase === "ready") return ["finish", "Light it", "", `Blows somewhere between ${formatClock(round.low)} and ${formatClock(round.high)}. Tap to start.`];
  if (phase === "reveal") {
    return round.pressed ? ["finish", "Wait for it", "", ""] : ["finish", "Verdict", "", `It stays with ${round.odds}% odds. ${rules.tap ? "Tap" : "Hold"} to find out.`];
  }
  if (phase === "rest" && mode === "grip") return ["hold", "Rest", "", rules.tap ? "Tap to take hold again." : "Hold to go on."];
  if (phase === "rest") return ["hold", "Rest", formatClock(Math.ceil(round.restLeft)), `Hands off. ${round.note}`];
  return ["go", "", "", ""];
}

// What pressing does right now, on the big button under the picture.
function stakeDo({ mode, phase, paused, rules }) {
  if (paused) return "Go on";
  const press = rules?.tap ? "Tap" : "Hold";
  if (mode === "grip") return phase === "on" ? (rules.tap ? "Tap to rest" : "Let go to rest") : `${press} to play`;
  if (mode === "fuse") return phase === "on" ? "Tap out" : phase === "rest" ? "Rest" : "Light the fuse";
  return phase === "reveal" ? `${press} for the verdict` : phase === "rest" ? "Rest" : "Edge";
}

const STAKE_HINTS = {
  grip: (round) => (stakeRunning(round) ? "Hold to play. Let go before you have to." : "Hold anywhere to play. Let go to rest, but rest runs out."),
  fuse: (round) => (stakeRunning(round) ? "Tap out to bank it. Red means it can blow." : "Tap out before the fuse burns through. Only banked time counts."),
  verdict: (round) => (stakeRunning(round) ? "Tap anywhere at the edge. Every edge adds to its odds." : "Every edge adds to the odds that it stays. Then you find out."),
};

function setStakeText(id, text) {
  const node = el(id);
  if (node.textContent !== text) node.textContent = text;
}

function setStakeCell(mode, side, label, value, share) {
  setStakeText(`${mode}Label${side}`, label);
  setStakeText(`${mode}Value${side}`, value);
  el(side === "A" ? `${mode}BarFill` : `${mode}BarB`).style.width = `${(clampNumber(share, 0, 1) * 100).toFixed(1)}%`;
}

function syncStakeBoard(round) {
  const { mode, rules } = round;
  const s = state.settings;
  const live = round.phase !== "idle";
  if (mode === "grip") {
    const goal = live ? rules.goal : s.gripMinutes * 60;
    const rest = live ? rules.rest : s.gripRest;
    const left = live ? Math.max(0, round.restLeft) : rest;
    setStakeCell(mode, "A", `Held, of ${formatClock(goal)}`, formatClock(live ? round.held : 0), live ? round.held / goal : 0);
    setStakeCell(mode, "B", "Rest left", formatClock(Math.ceil(left)), left / rest);
  } else if (mode === "fuse") {
    const goal = live ? rules.goal : s.fuseMinutes * 60;
    const banked = live ? Math.min(goal, round.bank + (round.phase === "on" ? round.burn : 0)) : 0;
    setStakeCell(mode, "A", `Banked, of ${formatClock(goal)}`, formatClock(banked), banked / goal);
    // The bar is the longest this fuse can be; what has burnt is covered up.
    const burning = ["on", "lost", "bluff"].includes(round.phase);
    setStakeCell(mode, "B", "This fuse", formatClock(burning ? round.burn : 0), burning ? round.burn / round.high : 0);
  } else {
    const goal = live ? rules.goal : s.verdictMinutes * 60;
    const odds = live ? round.odds : s.verdictStart;
    setStakeCell(mode, "A", "Time left", formatClock(Math.max(0, Math.ceil(goal - (live ? round.held : 0)))), live ? round.held / goal : 0);
    setStakeCell(mode, "B", "Odds it stays", `${odds}%`, odds / 100);
  }
  if (round.phase === "rest" && mode !== "grip") setStakeText(`${mode}Big`, formatClock(Math.ceil(Math.max(0, round.restLeft))));
}

function renderStake(round) {
  const { mode, phase } = round;
  const running = stakeRunning(round);
  const [tone, cue, big, sub] = phase === "idle" ? ["idle", "", "", ""] : stakeCue(round);
  setHud(mode, { phase: tone, cue, big, sub });
  const stage = el(`${mode}Stage`);
  stage.dataset.stake = round.paused ? "paused" : phase;
  el(`${mode}Empty`).hidden = !!round.item;
  const pad = el(`${mode}Pad`);
  pad.hidden = !running;
  el(`${mode}Run`).hidden = !running;
  setStakeText(`${mode}Do`, stakeDo(round));
  pad.setAttribute("aria-label", mode === "grip" ? "Hold to play" : mode === "fuse" ? "Light the fuse, or tap out" : phase === "reveal" ? "Hold for the verdict" : "Edge");
  setStakeText(`${mode}Hint`, STAKE_HINTS[mode](round));
  setStakeText(`${mode}Status`, !round.item ? "" : running ? (round.stage.item?.path === round.item.path ? "At stake" : `At stake: ${round.item.name}`)
    : phase === "idle" ? (state.settings.stakesLoss === "bluff" ? "Only a bluff" : state.canTrash ? "Goes to the trash if you lose" : "Read-only drive: nothing can be lost") : "");
  // Before a round, during it (nothing), after it.
  const actions = el(`${mode}Actions`);
  actions.hidden = running || (!round.item && phase === "idle");
  const show = { Another: phase === "idle", Risk: phase === "idle", Undo: phase === "lost", Love: phase === "won" || phase === "bluff", Next: ["won", "lost", "bluff"].includes(phase) };
  Object.entries(show).forEach(([name, on]) => {
    el(`${mode}${name}`).hidden = !on;
    el(`${mode}${name}`).disabled = round.busy;
  });
  const loved = round.stage.item?.rating === "love";
  el(`${mode}Love`).querySelector("span").textContent = loved ? "Loved" : "Love it";
  syncRunButtons(mode, running);
  el(`${mode}ToggleButton`).hidden = !running;
  syncStakeBoard(round);
}

/* ---- wiring ---- */

function bindStake(round) {
  if (round.bound) return;
  round.bound = true;
  const { mode } = round;
  round.stage = new PlayStage(mode, { volumeKey: "stakesVolume" });
  round.clock = new PlayClock((elapsed) => tickStake(round, elapsed), 100);
  round.stage.onBroken = () => {
    // Someone else's broken file is just skipped; a broken one at stake ends
    // the round without touching it.
    if (round.stage.item && round.stage.item.path !== round.item?.path) return round.stage.show(round.item);
    if (stakeRunning(round)) {
      endStake(round, "idle");
      toast("That file does not play, so the round is off. Nothing was deleted.");
    }
    dealStake(round);
  };
  const pad = el(`${mode}Pad`);
  pad.addEventListener("pointerdown", (event) => {
    // A second finger is ignored, but a lift that never arrived must not leave
    // the picture dead.
    if (event.button > 0 || (round.pointer !== undefined && round.pressed)) return;
    round.pointer = event.pointerId;
    try {
      pad.setPointerCapture(event.pointerId);
    } catch (error) {
      /* a pointer that is already gone */
    }
    pressStake(round);
  });
  const lift = (event) => {
    if (event.pointerId !== round.pointer) return;
    round.pointer = undefined;
    releaseStake(round);
  };
  ["pointerup", "pointercancel", "lostpointercapture"].forEach((type) => pad.addEventListener(type, lift));
  pad.addEventListener("contextmenu", (event) => event.preventDefault());
  // Space is handled below; without this Firefox adds a click when it lifts.
  pad.addEventListener("keyup", (event) => event.key === " " && event.preventDefault());
  // A screen reader or switch control clicks without a pointer: click takes
  // hold, the next one lets go.
  pad.addEventListener("click", (event) => {
    if (event.detail !== 0 || event.pointerType) return;
    const holding = round.pressed;
    if (holding) {
      round.pressed = false;
      letGoOfStake(round);
    } else {
      pressStake(round);
      if (round.mode !== "grip" && round.phase !== "reveal") round.pressed = false;
    }
  });
  el(`${mode}Another`).addEventListener("click", () => dealStake(round));
  el(`${mode}Risk`).addEventListener("click", () => startStake(round));
  el(`${mode}Next`).addEventListener("click", () => dealStake(round));
  el(`${mode}Undo`).addEventListener("click", () => undoStake(round));
  el(`${mode}Love`).addEventListener("click", () => loveStake(round));
  el(`${mode}ToggleButton`).addEventListener("click", () => stopStake(round));
  el(`${mode}Restart`).addEventListener("click", () => {
    stopStake(round);
    closeDrawers();
    dealStake(round);
  });
  bindSettingControls(el(`${mode}Drawer`), (key) => {
    if (key === "stakesVolume") round.stage.applyAudio();
    if ((key === "stakesPool" || key === "stakesKind") && !stakeRunning(round)) dealStake(round);
    else renderStake(round);
    syncDrawerSummaries();
  });
}

async function loveStake(round) {
  if (!round.item || round.phase === "lost") return;
  // The rating shows at once; a failed save puts it back.
  const saving = loveCurrentPlayItem(round.mode);
  renderStake(round);
  await saving;
  renderStake(round);
}

function stakeKey(round, key, event) {
  if (document.activeElement !== el(`${round.mode}Pad`) && focusOwnsKey(key)) return false;
  if (key === " " && stakeRunning(round)) {
    if (!event.repeat) {
      round.keyHeld = true;
      pressStake(round);
    }
    return true;
  }
  const over = ["won", "lost", "bluff"].includes(round.phase);
  const actions = {
    Enter: () => (over ? dealStake(round) : startStake(round)),
    ArrowRight: () => !stakeRunning(round) && !round.busy && dealStake(round),
    l: () => loveStake(round),
    u: () => undoStake(round),
  };
  const action = actions[key] || actions[key.toLowerCase()];
  if (!action) return false;
  action();
  return true;
}

function liftStakeKeys() {
  Object.values(stakes).forEach((round) => {
    if (!round.keyHeld) return;
    round.keyHeld = false;
    releaseStake(round);
  });
}
document.addEventListener("keyup", (event) => event.key === " " && liftStakeKeys());
window.addEventListener("blur", liftStakeKeys);

STAKE_MODES.forEach((mode) => {
  const round = stakes[mode];
  registerMode(mode, {
    enter() {
      bindStake(round);
      syncSettingControls(el(`${mode}Drawer`));
      renderStake(round);
      if (stakeRunning(round)) return;
      if (round.item && round.phase !== "lost") return round.stage.resume();
      if (round.phase === "lost") return;
      ensureKeptLoaded().catch(() => {}).then(() => {
        if (!round.item && state.currentMode === mode) dealStake(round);
      });
    },
    quiet() {
      if (!round.bound) return;
      pauseStake(round);
      round.stage.pause();
    },
    // Folders, Show or the library changed. A running round keeps its file.
    refresh() {
      if (!round.bound || round.busy || state.currentMode !== mode) return;
      const there = round.item && [...(state.library.images || []), ...(state.library.videos || [])].some((item) => item.path === round.item.path);
      if (stakeRunning(round)) {
        if (there) return;
        endStake(round, "idle");
        toast("The file at stake is no longer in the library, so the round is off.");
      }
      if (round.phase === "idle" && !(there && stakePool(mode).some((item) => item.path === round.item.path))) dealStake(round);
      else renderStake(round);
      syncDrawerSummaries();
    },
    // The stage could not load what it shows.
    next() {
      if (stakeRunning(round) && round.stage.item?.path !== round.item.path) return round.stage.show(round.item);
      if (stakeRunning(round)) endStake(round, "idle");
      dealStake(round);
    },
    key: (key, lower, event) => stakeKey(round, key, event),
  });
});
