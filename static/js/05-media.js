/* ==========================================================================
   Video start sequencing

   The old code called play() from inside `loadedmetadata`, straight after
   assigning currentTime. At that point the element has metadata but not a
   decoded frame, and the seek has not landed, so the browser would start the
   *audio* of the new clip while the previous frame was still on screen —
   worst over Tailscale, where the range request takes a moment. Everything
   now goes through loadVideoSource() + playWhenReady(): seek, wait for the
   seek to land and a frame to exist, then play.
   ========================================================================== */

let videoLoadToken = 0;

function loadVideoSource(video, item) {
  const token = String((videoLoadToken += 1));
  // Stop the outgoing clip before anything else, so its audio can never
  // overlap the incoming one.
  video.pause();
  video.dataset.loadToken = token;
  video.dataset.path = item.path;
  video.playbackRate = 1;
  video.preload = "auto";
  video.src = mediaUrl(item.path);
  video.load();
  return token;
}

function isCurrentLoad(video, token) {
  return video.dataset.loadToken === token;
}

function playWhenReady(video, token, seekTo) {
  if (!video.getAttribute("src") || !isCurrentLoad(video, token)) {
    return;
  }

  if (video.preload === "none" && video.readyState === 0) {
    // Nothing is being fetched at all, so no readiness event would ever fire.
    // Do this before any seek: load() rewinds currentTime.
    video.preload = "metadata";
    video.load();
  }

  let started = false;
  const start = () => {
    if (started || !isCurrentLoad(video, token) || document.hidden ||
        (video.closest(".mode-panel") && !video.closest(".mode-panel").classList.contains("active"))) {
      return;
    }
    started = true;
    video.play().catch(() => {});
  };

  const whenDecoded = () => {
    if (!isCurrentLoad(video, token)) {
      return;
    }
    // HAVE_CURRENT_DATA: there is a frame for the current position, so
    // picture and sound come up together.
    if (video.readyState >= 2) {
      start();
      return;
    }
    // `loadeddata` is the readyState 2 event. `canplay` is readyState 3 and
    // may never arrive, because a preload="metadata" element stops buffering
    // once it has the header.
    video.addEventListener("loadeddata", start, { once: true });
    video.addEventListener("canplay", start, { once: true });
  };

  // `null`/`undefined` mean "start wherever you are". Number(null) is 0, so
  // testing the number alone used to rewind every resumed clip to the start:
  // scrolling back up the feed restarted the clip instead of continuing it.
  const target = seekTo === null || seekTo === undefined ? NaN : Number(seekTo);
  const needsSeek = Number.isFinite(target) && Math.abs(video.currentTime - target) > 0.05;
  if (needsSeek) {
    video.addEventListener("seeked", whenDecoded, { once: true });
    try {
      video.currentTime = target;
    } catch (error) {
      whenDecoded();
    }
  } else {
    whenDecoded();
  }

  // A seek past a damaged keyframe can leave `seeked` unfired forever.
  // Play anyway rather than sitting on a frozen frame.
  window.setTimeout(start, 1500);
}

function releaseVideo(video) {
  if (!video) {
    return;
  }
  video.pause();
  video.removeAttribute("src");
  video.removeAttribute("data-path");
  delete video.dataset.loadToken;
  try {
    video.load();
  } catch (error) {
    /* teardown only */
  }
}

/* ==========================================================================
   Unreadable files

   A truncated download or a half-copied file shows up as a broken image or a
   video that never decodes. Rather than leaving it on screen, report it to
   the server (which drops it from the catalog for good) and move on.
   ========================================================================== */

const BROKEN_STREAK_LIMIT = 15;

function reportBrokenMedia(path) {
  if (!path || state.brokenPaths.has(path)) {
    return false;
  }
  state.brokenPaths.add(path);
  state.brokenStreak += 1;
  state.brokenCount += 1;
  const kind = (state.library.videos || []).some((item) => item.path === path) ? "video" : "photo";
  const item = (state.library[kind === "video" ? "videos" : "images"] || []).find((entry) => entry.path === path);
  removeLibraryItem(path);
  syncBrokenSummary();
  confirmBroken(path, item && { ...item, kind });
  return true;
}

// A phone that lost its link fails every file, retry or not. Only when the
// server can still hand the file out is the file itself the problem; without
// an answer (or locked) it goes back into the library.
async function confirmBroken(path, item) {
  const answer = await fetch(mediaUrl(path), { headers: { Range: "bytes=0-0" }, cache: "no-store" }).catch(() => null);
  answer?.body?.cancel().catch(() => {});
  if (answer && answer.status !== 401) {
    postJson("/api/broken", { path }).catch((error) => console.debug("broken report failed", error));
    return;
  }
  state.brokenPaths.delete(path);
  state.brokenCount = Math.max(0, state.brokenCount - 1);
  if (item) restoreLibraryItem({ item, updatedAt: state.library.updatedAt });
  syncBrokenSummary();
}

function noteMediaLoaded() {
  state.brokenStreak = 0;
}

function brokenStreakExhausted(mode) {
  if (state.brokenStreak < BROKEN_STREAK_LIMIT) {
    return false;
  }
  setStatus(
    `Skipped ${BROKEN_STREAK_LIMIT} unreadable files in a row. The drive may be disconnected — rescan from Settings.`
  );
  state.brokenStreak = 0;
  return true;
}

function removeLibraryItem(path) {
  removeLibraryItems([path]);
}

// Many at once (a Grid page, a whole folder): one pass over the library,
// not one per file.
function removeLibraryItems(paths) {
  const gone = new Set(paths);
  if (!gone.size) return;
  invalidateMediaPools();
  ["images", "videos"].forEach((key) => {
    if (Array.isArray(state.library[key])) {
      state.library[key] = state.library[key].filter((item) => !gone.has(item.path));
    }
  });

  ["swipe", "toktinder"].forEach((mode) => {
    const config = deckConfig(mode);
    const items = state[config.itemsKey];
    const removedBefore = items.filter(
      (item, index) => gone.has(item.path) && index < state[config.indexKey]
    ).length;
    state[config.itemsKey] = items.filter((item) => !gone.has(item.path));
    state[config.indexKey] = clampNumber(
      state[config.indexKey] - removedBefore,
      0,
      Math.max(0, state[config.itemsKey].length - 1)
    );
    state.history[mode] = state.history[mode].filter((entry) => !gone.has(entry.path));
  });
  state.escalationRecentPaths = state.escalationRecentPaths.filter((entry) => !gone.has(entry));
  syncCountsFromLibrary();
  syncUndoButtons();
}

// A file restored from trash rejoins the library in place. Reloading the
// whole library for it (loadState) refetched every entry and reshuffled
// Dangerous's deck; a server.py from before restores sent the entry back
// still needs that, so the caller falls back to it.
function restoreLibraryItem({ item, updatedAt }) {
  const { kind, ...entry } = item;
  const key = kind === "video" ? "videos" : "images";
  if (!state.library[key].some((known) => known.path === entry.path)) {
    hydrateLibraryNames({ [key]: [entry] });
    state.library[key].push(entry);
  }
  const folder = entry.folder || "";
  if (!state.library.folders.includes(folder)) {
    state.library.folders = [...state.library.folders, folder]
      .sort((a, b) => (a !== "") - (b !== "") || a.toLowerCase().localeCompare(b.toLowerCase()));
    renderFolderFilters();
  }
  state.library.counts = { ...(state.library.counts || {}), images: state.library.images.length, videos: state.library.videos.length };
  state.library.updatedAt = updatedAt;
  state.librarySignature = librarySignature();
  state.feed.dirty = true;
  invalidateMediaPools();
  syncCountsFromLibrary();
}

// Over Tailscale a dropped request looks exactly like a corrupt file. Give
// every element one silent retry before condemning the path, so a flaky link
// cannot quietly delete half a library.
const retryCounts = new Map();

function retryOrCondemn(element, onGiveUp) {
  const path = element.dataset.path;
  const src = element.getAttribute("src");
  if (!path || !src) {
    return false;
  }

  const attempts = (retryCounts.get(path) || 0) + 1;
  retryCounts.set(path, attempts);
  if (attempts === 1) {
    // Re-request the same file once; a cache-buster avoids a cached failure.
    element.setAttribute("src", `${mediaUrl(path)}&retry=1`);
    if (element.tagName === "VIDEO") {
      element.load();
    }
    return false;
  }

  retryCounts.delete(path);
  if (!reportBrokenMedia(path)) {
    return false;
  }
  onGiveUp();
  return true;
}

function mediaErrorIsFatal(video) {
  const error = video.error;
  if (!error) {
    return false;
  }
  // 1 = aborted (we switched clips), 2 = network. Neither means the file is
  // bad. 3 = decode, 4 = unsupported: those are the corrupt ones.
  return error.code === 3 || error.code === 4;
}

function bindMediaErrorHandlers() {
  controls.swipeImage.addEventListener("error", () => handleDeckMediaFailure("swipe"));
  controls.swipeImage.addEventListener("load", () => {
    // Some decoders report success on a truncated file but produce no pixels.
    if (!controls.swipeImage.naturalWidth) {
      handleDeckMediaFailure("swipe");
      return;
    }
    retryCounts.delete(controls.swipeImage.dataset.path);
    noteMediaLoaded();
    preloadNextDeckImage("swipe");
  });

  // Escalation's video has its player (04-escalation.js); the photo is here.
  controls.escalationPhoto.addEventListener("error", () => {
    if (brokenStreakExhausted("escalation")) {
      return;
    }
    retryOrCondemn(controls.escalationPhoto, recoverEscalation);
  });
  controls.escalationPhoto.addEventListener("load", () => {
    retryCounts.delete(controls.escalationPhoto.dataset.path);
    noteMediaLoaded();
  });
}

// The picture deck only: the video deck's player handles its own failures.
function handleDeckMediaFailure(mode) {
  if (brokenStreakExhausted(mode)) {
    return;
  }
  retryOrCondemn(controls[deckConfig(mode).mediaControl], () => renderDeck(mode));
}

async function clearBrokenFiles() {
  try {
    setStatus("Restoring skipped files...");
    await postJson("/api/clear-broken", {});
    state.brokenPaths = new Set();
    state.brokenStreak = 0;
    await loadState({ rebuild: true });
    setStatus("Skipped files restored.");
  } catch (error) {
    console.error(error);
    setStatus("Could not restore skipped files.");
  }
}

function syncBrokenSummary() {
  const count = Number(state.brokenCount || 0);
  controls.brokenSummary.textContent = count
    ? `${count.toLocaleString()} unreadable ${count === 1 ? "file is" : "files are"} hidden from every mode.`
    : "No files have been skipped.";
  controls.clearBrokenButton.disabled = !count;
}

