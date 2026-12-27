/* ==========================================================================
   One player for every video

   Every <video> in the app gets a Player, either from its mode
   (attachPlayer(video, options) when the mode is set up) or, for anything a
   mode never claimed, from the media watcher in 21-ui.js. A mode then asks
   the player to load(item); the player does the rest the same way in every
   mode:

   - start: seek to the start point, wait for a frame, then play
     (loadVideoSource + playWhenReady, 05-media.js);
   - sound: volume from state.settings[volumeKey], muted until the page has
     had a tap (state.audioUnlocked);
   - a dropped connection (MEDIA_ERR_NETWORK): reload the file and carry on
     from the same second, up to RESUME_LIMIT times in a row;
   - a file that cannot be decoded before its first frame: one retry, then
     it is reported broken (hidden from the library, restorable in Settings)
     and the mode's onBroken moves on. Decode errors after the clip has
     played are not the file's fault often enough to hide it: Retry/Skip;
   - a clip whose clock stops: nudge, nudge again, then Retry/Skip;
   - the "Loading media…" overlay, with Retry (resumes where it stopped) and
     Skip (the mode's onSkip, or the mode's usual "next");
   - each of the above is logged to playback.jsonl (/api/playback);
   - optional: a transport bar (play/pause, time, seek, sound) and
     double-tap left/right to jump 10 s.

   Contract (modes code against this; see tests/player_check.js):

     const player = attachPlayer(video, {
       mode,          // the mode that owns this element ("feed", "dangerous", …)
       volumeKey,     // state.settings key for this mode's volume; omit to
                      // leave volume and muting to the mode
       onBroken,      // (item) => … the file was reported broken; move on
       onSkip,        // () => …     Skip on the overlay; default: skipOnScreen()
       onEnded,       // () => …
       onTime,        // (video) => … every timeupdate
       onReady,       // (video) => … metadata is in (duration known)
       transport,     // element holding the transport bar: its data-pt parts
                      // (play, time, seek, duration, sound) are wired up; an
                      // empty element gets the standard bar. Or null.
       gestures,      // true: double-tap left/right third jumps ∓/±10 s
     });
     player.load(item, { start, rate, loop, autoplay, preload });
       // start: seconds, null (from 0 / where it is), or (duration) => seconds
       // autoplay: true/false, or () => boolean asked when the metadata is in
     player.play(); player.pause(); player.toggle(); player.seek(seconds);
     player.setRate(rate); player.applyAudio(); player.release();
     player.position(); player.length(); // seconds; kept while a dropped
                                         // connection reloads the clip
     player.follow(bar, paint)  // calls paint() so that a bar moves smoothly
     player.item; player.video; player.loaded (a frame has been shown)
     playerFor(video) // the Player attached to it, or undefined

   attachPlayer() on an element that already has a player merges the new
   options in and returns the same player, so the watcher and the mode can
   attach in either order.
   ========================================================================== */

const RESUME_LIMIT = 3;
const FREEZE_MS = 3000;
const SLOW_LOAD_MS = 8000;
const JUMP_SECONDS = 10;
const TIMEUPDATE_MS = 250; // about how often browsers send it
const players = new WeakMap();

function attachPlayer(video, options = {}) {
  let player = players.get(video);
  if (player) {
    player.configure(options);
    return player;
  }
  player = new Player(video, options);
  players.set(video, player);
  return player;
}

function playerFor(video) {
  return video ? players.get(video) : undefined;
}

// Skip on the overlay when the mode did not say what Skip means: whatever
// "next" is on screen.
function skipOnScreen() {
  if (!controls.galleryLightbox.hidden) stepLightbox(1);
  else if (state.currentMode === "dangerous") actDangerous("skip");
  else if (state.currentMode === "duel") nextDuel();
  else if (state.currentMode === "rediscover") actRediscover("skip");
  else if (isDeckMode(state.currentMode)) skipDeckItem(state.currentMode);
  else if (state.currentMode === "feed") scrollFeedTo(state.feed.activeIndex + 1);
  else if (MODE_HANDLERS[state.currentMode]?.next) MODE_HANDLERS[state.currentMode].next();
  else refreshMode(state.currentMode);
}

function playbackPath(media) {
  if (media.dataset.path) return media.dataset.path;
  try {
    return new URL(media.currentSrc || media.src, location.href).searchParams.get("path") || "";
  } catch (error) {
    return "";
  }
}

// One line in playback.jsonl: what the element said when something went wrong.
function reportPlayback(media, kind, extra = {}) {
  const path = playbackPath(media);
  if (!path) return;
  const round = n => (Number.isFinite(n) ? Math.round(n * 100) / 100 : null);
  const buffered = [];
  for (let i = 0; i < media.buffered.length; i += 1) buffered.push([round(media.buffered.start(i)), round(media.buffered.end(i))]);
  const quality = media.getVideoPlaybackQuality?.();
  postJson("/api/playback", {
    path, kind, mode: state.currentMode,
    time: round(media.currentTime), duration: round(media.duration),
    readyState: media.readyState, networkState: media.networkState, buffered,
    width: media.videoWidth, height: media.videoHeight,
    frames: quality?.totalVideoFrames ?? null, dropped: quality?.droppedVideoFrames ?? null,
    rate: media.playbackRate, muted: media.muted,
    error: media.error?.code ?? null, errorMessage: media.error?.message || null,
    ua: navigator.userAgent,
    ...extra,
  }).catch(() => {});
}

const OVERLAY_HOSTS = ".dangerous-card, .swipe-card, .duel-side, .video-slot, .mosaic-tile, .feed-item, .lightbox-media, .stream-stage, .player-host";

class Player {
  constructor(video, options) {
    this.video = video;
    this.options = {};
    this.item = null;
    this.loaded = false;
    this.resumes = 0;
    this.resumeAt = 0;
    this.resumeBase = null;
    this.knownLength = 0;
    this.overlay = null;
    this.slowTimer = 0;
    this.transportEl = null;
    this.configure(options);
    this.bind();
    this.watchFreeze();
  }

  configure(options) {
    Object.assign(this.options, options);
    if (options.transport && options.transport !== this.transportEl) this.buildTransport(options.transport);
    if (options.gestures && !this.gesturesBound) this.bindGestures();
    if (this.options.overlay !== false && !this.overlay) this.buildOverlay();
  }

  get mode() {
    return this.options.mode || state.currentMode;
  }

  // ---- loading ----

  load(item, { start = null, rate = 1, loop, autoplay = true, preload = "auto" } = {}) {
    const video = this.video;
    this.item = item;
    this.loaded = false;
    this.resumes = 0;
    this.resumeBase = null;
    this.start = start;
    this.rate = rate;
    this.autoplay = autoplay;
    if (loop !== undefined) video.loop = loop;
    video.playsInline = true;
    this.applyAudio();
    this.wantsPlay = false;
    this.token = loadVideoSource(video, item);
    video.preload = preload;
    return this.token;
  }

  // Every time metadata arrives for the current load: the first time, and
  // again after the one automatic retry (`&retry=1`), so a file that works
  // on the second try starts like it would have on the first. A resume
  // (`&resume=N`) sets its own position and is left alone here.
  onMetadata() {
    const video = this.video;
    if (!this.item || !isCurrentLoad(video, this.token)) return;
    if (/&resume=\d+$/.test(video.getAttribute("src") || "")) return;
    video.playbackRate = this.rate;
    this.options.onReady?.(video);
    const duration = Number.isFinite(video.duration) ? video.duration : 0;
    const at = typeof this.start === "function" ? this.start(duration) : this.start;
    const autoplay = typeof this.autoplay === "function" ? this.autoplay() : this.autoplay;
    if (autoplay) playWhenReady(video, this.token, at);
    else if (Number.isFinite(at) && at > 0) {
      try { video.currentTime = at; } catch (error) { /* stays at 0 */ }
    }
  }

  play() {
    if (!this.video.getAttribute("src")) return;
    this.applyAudio();
    playWhenReady(this.video, this.video.dataset.loadToken, null);
  }

  pause() {
    this.video.pause();
  }

  toggle() {
    if (this.video.paused) this.play();
    else this.pause();
  }

  // A reload after a dropped connection knows neither the length nor the place
  // until its metadata is in. The clip is the same, so say what was known.
  resuming() {
    const video = this.video;
    return video.readyState === 0 && /&resume=\d+$/.test(video.getAttribute("src") || "");
  }

  position() {
    return this.resuming() ? this.resumeAt : this.video.currentTime || 0;
  }

  // Some files never report a length; how far they can be sought will do.
  length() {
    const video = this.video;
    if (this.resuming()) return this.knownLength;
    const ranges = video.seekable;
    const length = Number.isFinite(video.duration) ? video.duration
      : video.duration === Infinity && ranges?.length ? ranges.end(ranges.length - 1) : 0;
    this.knownLength = Number.isFinite(length) ? length : 0;
    return this.knownLength;
  }

  seek(seconds) {
    const video = this.video;
    const length = this.length();
    if (!video.getAttribute("src") || !length) return;
    if (this.resuming()) {
      this.resumeAt = clampNumber(seconds, 0, length);
      return;
    }
    try {
      video.currentTime = clampNumber(seconds, 0, Math.max(0, length - 0.05));
    } catch (error) {
      /* not seekable yet */
    }
  }

  setRate(rate) {
    this.rate = rate;
    if (this.video.getAttribute("src")) this.video.playbackRate = rate;
  }

  applyAudio() {
    const key = this.options.volumeKey;
    if (!key) return;
    const volume = clampNumber(Number(state.settings[key] ?? 0.3), 0, 1);
    this.video.volume = volume;
    this.video.muted = !state.audioUnlocked || volume === 0;
  }

  release() {
    this.item = null;
    this.loaded = false;
    this.hideOverlay();
    releaseVideo(this.video);
  }

  // ---- events and the error policy ----

  bind() {
    const video = this.video;
    video.addEventListener("loadeddata", () => {
      this.loaded = true;
      retryCounts.delete(video.dataset.path);
      noteMediaLoaded();
    });
    video.addEventListener("loadedmetadata", () => this.onMetadata());
    // Whether the clip is meant to be playing, as opposed to what `paused`
    // says right after an error: a resume restarts only a clip that was
    // playing (or about to), never a paused neighbour in the Feed.
    video.addEventListener("play", () => { this.wantsPlay = true; });
    video.addEventListener("pause", () => { if (!video.error) this.wantsPlay = false; });
    video.addEventListener("ended", () => this.options.onEnded?.());
    video.addEventListener("timeupdate", () => {
      // Ten seconds of clean playback past the last resume: the link is fine
      // again, so the next drop gets its full set of resumes.
      if (this.resumes && video.currentTime > this.resumeAt + 10) this.resumes = 0;
      this.options.onTime?.(video);
    });
    video.addEventListener("error", () => this.onError());
  }

  onError() {
    const video = this.video;
    const code = video.error?.code;
    if (!code || code === 1) return; // 1: aborted, we switched clips
    reportPlayback(video, "error");
    if (this.resume()) return;
    if ((code === 3 || code === 4) && !this.loaded) {
      // Never showed a frame: retry once, then the file is broken.
      if (brokenStreakExhausted(this.mode)) {
        this.stalled("Several files in a row could not be played. Retry or skip.");
        return;
      }
      const src = video.getAttribute("src");
      const condemned = retryOrCondemn(video, () => {
        const item = this.item;
        this.release();
        if (this.options.onBroken) this.options.onBroken(item);
        else skipOnScreen();
      });
      // Neither retried (the src would have changed) nor condemned: say so.
      if (!condemned && video.getAttribute("src") === src) this.stalled("This file could not be played. Retry or skip.");
      return;
    }
    this.stalled("This file could not be played. Retry or skip.");
  }

  // MEDIA_ERR_NETWORK (code 2) means one byte-range request failed on the
  // way (phone link, Tailscale, a proxy reset). The file is fine, but Firefox
  // does not ask again, so reload the same file under a fresh URL and carry
  // on from the same second. 294 of the first 395 playback.jsonl entries
  // were this.
  resume({ force = false } = {}) {
    const video = this.video;
    if (!force && video.error?.code !== 2) return false;
    const src = video.getAttribute("src");
    if (!src) return false;
    const base = src.replace(/&(resume|retry)=\d+$/, "");
    if (this.resumeBase !== base) { this.resumeBase = base; this.resumes = 0; }
    if (this.resumes >= RESUME_LIMIT) return false;
    this.resumes += 1;
    const at = this.position();
    const play = force || !video.paused || this.wantsPlay;
    this.resumeAt = at;
    reportPlayback(video, "resume", { attempt: this.resumes });
    const next = `${base}&resume=${this.resumes}`;
    video.addEventListener("loadedmetadata", () => {
      if (video.getAttribute("src") !== next) return;
      // A reload resets the rate to 1; Escalation and the stages run faster.
      video.playbackRate = this.rate ?? 1;
      if (this.resumeAt > 0.1) {
        const end = Number.isFinite(video.duration) ? Math.max(0, video.duration - 0.1) : this.resumeAt;
        try { video.currentTime = Math.min(this.resumeAt, end); } catch (error) { /* plays from the start */ }
      }
      if (play) video.play().catch(() => {});
    }, { once: true });
    video.setAttribute("src", next);
    video.load();
    return true;
  }

  // ---- frozen clips ----
  //
  // A clip can sit "playing" with its clock stopped and never fire `waiting`,
  // so the loading overlay never shows. Firefox on Android does this on some
  // files. Every second while a clip plays, check that its time moved. After
  // FREEZE_MS without movement: nudge it with a tiny seek (a seek restarts the
  // decoder from the last keyframe), then a jump of a second, then give up and
  // offer Retry/Skip.

  watchFreeze() {
    const media = this.video;
    // nudgedFrom: where the last nudge put the clip, until it has played a
    // second past that (reported as "recovered") or the clip changes.
    let timer = null, lastTime = -1, stillMs = 0, nudges = 0, nudgedFrom = null;
    const stop = () => { clearInterval(timer); timer = null; stillMs = 0; };
    const tick = () => {
      if (media.paused || media.ended || media.seeking || document.hidden || !media.getAttribute("src")) {
        stillMs = 0;
        lastTime = media.currentTime;
        return;
      }
      if (media.currentTime !== lastTime) {
        lastTime = media.currentTime;
        stillMs = 0;
        if (nudgedFrom !== null && media.currentTime - nudgedFrom >= 1) {
          reportPlayback(media, "recovered", { attempt: nudges });
          nudgedFrom = null;
        }
        return;
      }
      stillMs += 1000;
      if (stillMs < FREEZE_MS) return;
      stillMs = 0;
      nudges += 1;
      reportPlayback(media, "frozen", { attempt: nudges });
      if (nudges === 1) {
        media.currentTime += 0.01;
        nudgedFrom = media.currentTime;
      } else if (nudges === 2 && media.currentTime + 1 < media.duration) {
        media.currentTime += 1;
        nudgedFrom = media.currentTime;
      } else {
        nudgedFrom = null;
        stop();
        this.stalled("This clip keeps freezing. Retry or skip.");
      }
    };
    media.addEventListener("playing", () => {
      if (!timer) { lastTime = media.currentTime; timer = setInterval(tick, 1000); }
    });
    ["pause", "ended", "emptied"].forEach(event => media.addEventListener(event, stop));
    // A new file (or Retry) starts with a clean slate.
    media.addEventListener("loadstart", () => { nudges = 0; nudgedFrom = null; });
  }

  // ---- the overlay ----

  buildOverlay() {
    const media = this.video;
    const host = media.closest(OVERLAY_HOSTS);
    if (!host || media.closest(".gallery-grid, .ranked-grid")) return;
    const overlay = document.createElement("div");
    overlay.className = "media-feedback";
    overlay.hidden = true;
    overlay.innerHTML = '<span class="loading-ring" aria-hidden="true"></span><span role="status">Loading media…</span><div hidden><button type="button" class="ghost-button">Retry</button><button type="button" class="ghost-button">Skip</button></div>';
    host.append(overlay);
    this.overlay = overlay;
    const [retry, skip] = overlay.querySelectorAll("button");
    retry.addEventListener("click", () => {
      this.pending();
      // Retry picks the clip up where it stopped, not from the start.
      this.resumes = 0;
      if (!this.resume({ force: true })) {
        media.load();
        media.play().catch(() => {});
      }
    });
    skip.addEventListener("click", () => {
      this.hideOverlay();
      if (this.options.onSkip) this.options.onSkip();
      else skipOnScreen();
    });
    ["loadeddata", "playing", "canplay"].forEach(event => media.addEventListener(event, () => this.hideOverlay()));
    media.addEventListener("waiting", () => this.pending());
    new MutationObserver(() => this.pending()).observe(media, { attributes: true, attributeFilter: ["src"] });
    if (media.getAttribute("src")) this.pending();
  }

  hideOverlay() {
    clearTimeout(this.slowTimer);
    if (this.overlay) this.overlay.hidden = true;
  }

  pending() {
    const media = this.video, overlay = this.overlay;
    this.hideOverlay();
    if (!overlay || !media.getAttribute("src") || media.hidden) return;
    overlay.hidden = false;
    overlay.querySelector('[role="status"]').textContent = "Loading media…";
    overlay.querySelector("div").hidden = true;
    this.slowTimer = setTimeout(() => {
      reportPlayback(media, "slow-load");
      this.stalled("Taking longer than usual. Retry or skip this file.");
    }, SLOW_LOAD_MS);
  }

  stalled(message) {
    const media = this.video, overlay = this.overlay;
    if (!overlay || !media.getAttribute("src") || media.hidden) return;
    clearTimeout(this.slowTimer);
    overlay.hidden = false;
    overlay.querySelector('[role="status"]').textContent = message;
    overlay.querySelector("div").hidden = false;
  }

  // ---- a bar that follows the clip ----
  //
  // timeupdate comes about four times a second, so on a short clip a bar that
  // only listens to it jumps along. In between, paint() is called about once
  // for every pixel the bar has to move. A long clip needs nothing extra, and
  // there is no loop at all while the clip is paused or the bar cannot be seen.
  follow(bar, paint) {
    const video = this.video;
    let waiting = false, gap = Infinity;
    const step = () => {
      waiting = false;
      if (video.paused || video.ended) return;
      paint();
      plan();
    };
    const plan = () => {
      if (waiting || gap >= TIMEUPDATE_MS) return;
      waiting = true;
      // A frame of a hidden page waits until the page is back.
      if (gap < 17) requestAnimationFrame(step);
      else setTimeout(() => requestAnimationFrame(step), gap);
    };
    video.addEventListener("timeupdate", () => {
      paint();
      const seen = !video.paused && !document.hidden && (bar.checkVisibility?.({ opacityProperty: true }) ?? true);
      const pixels = seen ? bar.clientWidth * (window.devicePixelRatio || 1) : 0;
      gap = pixels ? (this.length() / pixels / (video.playbackRate || 1)) * 1000 : Infinity;
      plan();
    });
  }

  // ---- transport ----
  //
  // Play/pause, elapsed time, a seek bar, length and a sound button. The
  // seek bar moves the clip only when it is let go, so a stray touch while
  // swiping does not jump the clip.
  //
  // The browser's `change` cannot be trusted to say that a touch is over.
  // Firefox sends `input` but no `change` when the touch is cancelled, when
  // the finger comes back to where it began, and when the bar is switched off
  // or hidden under the finger (the next clip loading). The bar then waited
  // for good, through every next clip, until it was pressed again. So the
  // finger itself is followed: `hold` lives from pointerdown until that
  // pointer is up or cancelled, and is spent as soon as another clip loads.

  // The parts are found by data-pt="play|time|seek|duration|sound" inside
  // the container, so a mode can keep its own markup (and its own extra
  // buttons: speed, seek marks) and still get the same behaviour. An empty
  // container gets the standard bar. Any part may be left out.
  buildTransport(container) {
    const video = this.video;
    this.transportEl = container;
    container.classList.add("player-transport");
    if (!container.querySelector("[data-pt]")) {
      container.innerHTML = `
      <button type="button" class="pt-play" data-pt="play" aria-label="Pause"><svg viewBox="0 0 24 24" aria-hidden="true"><path class="pt-icon-pause" d="M7 5h4v14H7zM13 5h4v14h-4z"/><path class="pt-icon-play" d="M8 5v14l11-7z"/></svg></button>
      <span class="pt-time" data-pt="time" aria-hidden="true">0:00</span>
      <input class="pt-seek transport-seek" data-pt="seek" type="range" min="0" max="100" step="0.1" value="0" aria-label="Position in clip">
      <span class="pt-duration" data-pt="duration" aria-hidden="true">–:––</span>
      <button type="button" class="pt-sound" data-pt="sound" aria-label="Sound on"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 9h4l5-4v14l-5-4H4z"/><path class="pt-icon-waves" d="M16 8.5a5 5 0 0 1 0 7M18.5 6a8.5 8.5 0 0 1 0 12" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"/><path class="pt-icon-muted" d="M16 9l5 6M21 9l-5 6" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"/></svg></button>`;
    }
    ["pointerdown", "pointermove", "pointerup", "touchstart", "touchmove"].forEach(type => {
      container.addEventListener(type, event => event.stopPropagation(), { passive: true });
    });
    const part = name => container.querySelector(`[data-pt="${name}"]`);
    const play = part("play"), seek = part("seek"), time = part("time"), length = part("duration"), sound = part("sound");
    // An icon button says what it would do in aria-label; a text button
    // ("Pause" / "Play") says it in its text.
    const say = (button, text) => {
      if (!button) return;
      if (button.querySelector("svg")) button.setAttribute("aria-label", text);
      else button.textContent = text;
    };
    // { id, moved, spent }: the pointer on the seek bar. Spent: it no longer
    // decides anything and the bar follows the clip again.
    let hold = null;
    play?.addEventListener("click", () => this.toggle());
    // Sound is one switch for the whole app (state.audioUnlocked, the Sound
    // button in each mode), so the bar's sound button flips that switch
    // rather than muting just this clip behind its back.
    sound?.addEventListener("click", () => {
      toggleVideoAudio();
      this.applyAudio();
      if (!this.options.volumeKey) video.muted = !state.audioUnlocked;
      sync();
    });
    let shown = -1; // where the bar was last put, -1 once a finger moved it
    const letGo = () => {
      // After a drag the arrow keys go back to what they did before it.
      if (hold) seek.blur();
      hold = null;
      shown = -1;
      container.classList.remove("is-held");
      sync();
    };
    const spend = () => {
      if (!hold) return;
      hold.spent = true;
      shown = -1;
      container.classList.remove("is-held");
    };
    if (seek) {
      seek.step = "any"; // whole tenths of a second made short clips stutter
      seek.addEventListener("pointerdown", event => {
        if (hold && !hold.spent) return; // a second finger
        hold = { id: event.pointerId, moved: false, spent: false };
        container.classList.add("is-held");
      });
      seek.addEventListener("input", () => {
        // Not held: the keyboard (`change` follows), or what Firefox sends
        // after a cancelled touch.
        if (!hold || hold.spent) return;
        hold.moved = true;
        if (time) time.textContent = formatClock(Number(seek.value));
        paintRange(seek);
      });
      seek.addEventListener("change", () => {
        if (hold?.spent) return;
        this.seek(Number(seek.value));
        letGo();
      });
      // On the window and before anything else: the finger may be lifted far
      // from the bar, and the container keeps these events to itself.
      window.addEventListener("pointerup", event => {
        if (event.pointerId !== hold?.id) return;
        // The last `input`, and `change` if there is one, come after this.
        const ending = hold;
        setTimeout(() => {
          if (hold !== ending) return;
          if (ending.moved && !ending.spent) this.seek(Number(seek.value));
          letGo();
        }, 0);
      }, true);
      window.addEventListener("pointercancel", event => {
        if (event.pointerId !== hold?.id) return;
        spend();
        const ending = hold;
        setTimeout(() => { if (hold === ending) letGo(); }, 0);
      }, true);
      // A new first touch means the old one is gone, whatever became of it.
      window.addEventListener("pointerdown", event => {
        if (hold && event.isPrimary) letGo();
      }, true);
      ["emptied", "loadstart"].forEach(type => video.addEventListener(type, spend));
    }
    // The part that changes while a clip plays, written only when it differs.
    const syncClock = () => {
      if (hold && !hold.spent) return;
      const at = this.position();
      if (seek && at !== shown) {
        shown = at;
        seek.value = String(at);
        paintRange(seek);
      }
      const words = formatClock(at);
      if (time && time.textContent !== words) time.textContent = words;
    };
    const sync = () => {
      const hasClip = !video.hidden && !!video.getAttribute("src");
      container.hidden = !hasClip;
      if (!hasClip) return;
      const duration = this.length();
      if (seek) {
        seek.disabled = !duration || this.resuming();
        const max = String(duration || 100);
        if (seek.max !== max) {
          seek.max = max;
          shown = -1; // the same second is another place on the bar now
        }
      }
      if (length) length.textContent = duration ? formatClock(duration) : "–:––";
      syncClock();
      container.dataset.paused = String(video.paused);
      say(play, video.paused ? "Play" : "Pause");
      container.dataset.muted = String(video.muted);
      say(sound, video.muted ? "Sound on" : "Sound off");
      sound?.setAttribute("aria-pressed", String(!video.muted));
    };
    ["loadstart", "loadedmetadata", "durationchange", "seeked", "play", "pause", "ended", "emptied", "volumechange"]
      .forEach(type => video.addEventListener(type, sync));
    // A clip that never says how long it is grows while it loads.
    video.addEventListener("progress", () => { if (video.duration === Infinity) sync(); });
    this.follow(seek || container, syncClock);
    sync();
  }

  // ---- double-tap to jump ----
  //
  // Two taps within 280 ms on the left or right third jump back or ahead
  // JUMP_SECONDS; repeated double taps add up, shown as "+20 s". The middle
  // third is left to the mode (Feed keeps a clip on a double tap there).

  // Which third of the clip a point is over: -1 left, 0 middle, 1 right.
  sideOf(clientX) {
    const box = this.video.getBoundingClientRect();
    const x = (clientX - box.left) / box.width;
    return x < 1 / 3 ? -1 : x > 2 / 3 ? 1 : 0;
  }

  // A mode's own "tap toggles playback" goes through here when gestures are
  // on: in the middle third it acts at once; on a side third it waits out
  // the double-tap window, so a double tap (a jump) does not also pause and
  // resume the clip on its way past.
  tapToggle(clientX, action = () => this.toggle()) {
    clearTimeout(this.tapTimer);
    if (performance.now() - (this.jumpedAt || 0) < 400) return;
    if (!this.options.gestures || !this.sideOf(clientX)) {
      action();
      return;
    }
    this.tapTimer = setTimeout(() => { this.tapTimer = 0; action(); }, 290);
  }

  bindGestures() {
    this.gesturesBound = true;
    const video = this.video;
    const host = video.closest(OVERLAY_HOSTS) || video.parentElement;
    const badge = document.createElement("div");
    badge.className = "player-jump";
    badge.hidden = true;
    host.append(badge);
    let lastTap = 0, lastSide = 0, total = 0, hideTimer = 0, downX = 0, downY = 0;
    // Listened for on the window, in the capture phase: the swipe cards
    // capture the pointer, so the video itself never sees its pointerup.
    // Only touches over this video, while it is on screen, count; the
    // transport bar and other buttons over it are left alone.
    const over = event => {
      if (event.pointerType === "mouse" || !video.getAttribute("src") || video.hidden) return false;
      if (event.target instanceof Element && event.target.closest(".player-transport, .video-transport, button, input, a")) return false;
      const box = video.getBoundingClientRect();
      return box.width > 0 && event.clientX >= box.left && event.clientX <= box.right && event.clientY >= box.top && event.clientY <= box.bottom;
    };
    window.addEventListener("pointerdown", event => {
      if (over(event)) { downX = event.clientX; downY = event.clientY; }
    }, true);
    window.addEventListener("pointerup", event => {
      if (!over(event)) return;
      // A swipe (Swipe's cards, the feed) is not a tap.
      if (Math.hypot(event.clientX - downX, event.clientY - downY) > 12) { lastTap = 0; return; }
      const side = this.sideOf(event.clientX);
      const now = performance.now();
      if (side && side === lastSide && now - lastTap < 280) {
        clearTimeout(this.tapTimer);
        this.jumpedAt = now;
        total = (Math.sign(total) === side ? total : 0) + side * JUMP_SECONDS;
        this.seek(this.position() + side * JUMP_SECONDS);
        badge.textContent = `${total > 0 ? "+" : "−"}${Math.abs(total)} s`;
        badge.dataset.side = side > 0 ? "right" : "left";
        badge.hidden = false;
        clearTimeout(hideTimer);
        hideTimer = setTimeout(() => { badge.hidden = true; total = 0; }, 700);
        lastTap = 0;
        return;
      }
      lastTap = now;
      lastSide = side;
    }, true);
  }
}
