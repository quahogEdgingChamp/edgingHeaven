let toastTimer;
// action: { label, run } adds one button (Undo) that closes the toast.
function toast(message, duration = 5000, action = null) {
  const box = el("workspaceToast");
  box.textContent = message;
  box.classList.toggle("has-action", !!action);
  if (action) {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "toast-action";
    button.textContent = action.label;
    button.addEventListener("click", () => {
      box.hidden = true;
      clearTimeout(toastTimer);
      action.run();
    }, { once: true });
    box.append(" ", button);
  }
  box.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { box.hidden = true; }, duration);
}

// Loading feedback for pictures in the stages. Videos get theirs from their
// Player (05-player.js); any video a mode never claimed gets a default one
// here, so every video in a stage has the same overlay, resume and watchdog.
function setupMediaFeedback() {
  const tracked = new WeakSet();
  function watch(media) {
    if (tracked.has(media) || media.closest(".gallery-grid, .ranked-grid")) return;
    const host = media.closest(OVERLAY_HOSTS);
    if (!host) return;
    tracked.add(media);
    if (media.tagName === "VIDEO") {
      attachPlayer(media);
      return;
    }
    media.decoding = "async";
    const overlay = document.createElement("div");
    overlay.className = "media-feedback";
    overlay.hidden = true;
    overlay.innerHTML = '<span class="loading-ring" aria-hidden="true"></span><span role="status">Loading media…</span><div hidden><button type="button" class="ghost-button">Retry</button><button type="button" class="ghost-button">Skip</button></div>';
    host.append(overlay);
    let timer = 0;
    const done = () => { clearTimeout(timer); overlay.hidden = true; };
    const stalled = message => {
      if (!media.getAttribute("src") || media.hidden) return;
      clearTimeout(timer);
      overlay.hidden = false;
      overlay.querySelector('[role="status"]').textContent = message;
      overlay.querySelector("div").hidden = false;
    };
    const pending = () => {
      done();
      if (!media.getAttribute("src") || media.hidden) return;
      if (media.complete && media.naturalWidth) return;
      overlay.hidden = false;
      overlay.querySelector('[role="status"]').textContent = "Loading media…";
      overlay.querySelector("div").hidden = true;
      timer = setTimeout(() => stalled("Taking longer than usual. Retry or skip this file."), SLOW_LOAD_MS);
    };
    const [retry, skip] = overlay.querySelectorAll("button");
    retry.addEventListener("click", () => {
      pending();
      const src = media.src;
      media.removeAttribute("src");
      media.src = src;
    });
    skip.addEventListener("click", () => { done(); skipOnScreen(); });
    media.addEventListener("load", done);
    media.addEventListener("error", () => stalled("This file could not be played. Retry or skip."));
    new MutationObserver(pending).observe(media, { attributes: true, attributeFilter: ["src"] });
    if (media.getAttribute("src")) pending();
  }
  document.querySelectorAll("img,video").forEach(watch);
  new MutationObserver(records => records.forEach(record => record.addedNodes.forEach(node => {
    if (node.nodeType !== 1) return;
    if (node.matches("img,video")) watch(node);
    node.querySelectorAll("img,video").forEach(watch);
  }))).observe(el("mainContent"), { childList: true, subtree: true });
}

function setupPanelAccessibility() {
  document.querySelectorAll(".drawer").forEach(drawer => {
    drawer.setAttribute("role", "dialog");
    drawer.setAttribute("aria-modal", "true");
    drawer.setAttribute("aria-label", drawer.querySelector("h2").textContent);
    drawer.inert = true;
    let previousFocus;
    let wasOpen = false;
    new MutationObserver(() => {
      const open = drawer.getAttribute("aria-hidden") === "false";
      drawer.inert = !open;
      if (open === wasOpen) return;
      wasOpen = open;
      if (drawerIsDocked()) return;
      if (open) { previousFocus = document.activeElement; drawer.querySelector(".drawer-header button")?.focus({ preventScroll: true }); }
      else if (previousFocus?.getClientRects().length) previousFocus.focus({ preventScroll: true });
    }).observe(drawer, { attributes: true, attributeFilter: ["aria-hidden"] });
  });
  document.addEventListener("keydown", event => {
    if (event.key !== "Tab") return;
    const dialog = (drawerIsDocked() ? null : document.querySelector('.drawer.open')) || (state.launcherOpen ? controls.modeLauncher : null) || (!controls.galleryLightbox.hidden ? controls.galleryLightbox : null);
    if (!dialog) return;
    const focusable = [...dialog.querySelectorAll('button, input, select, summary, [tabindex="0"]')].filter(n => !n.disabled && n.getClientRects().length);
    const first = focusable[0], last = focusable.at(-1);
    if (!dialog.contains(document.activeElement)) { event.preventDefault(); first?.focus(); }
    else if (event.shiftKey && document.activeElement === first) { event.preventDefault(); last?.focus(); }
    else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first?.focus(); }
  });
}

function modeIcon(card) {
  return `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="${card.icon}"/></svg>`;
}

// Chips that open a lean-back mode with Show set to Liked.
function renderFavoriteLaunchers(container, title) {
  container.replaceChildren();
  const liked = countOf("liked");
  container.hidden = !liked;
  if (!liked) return;
  const head = document.createElement("span");
  head.className = "fav-title ranked-play-label";
  head.innerHTML = '<svg aria-hidden="true"><use href="#i-heart"/></svg>';
  head.append(title);
  container.append(head);
  ["escalation", "session", "beat", "ladder", "highlights", "mosaic", "feed", "mix"].forEach(mode => {
    const card = MODE_CARDS.find(c => c.mode === mode);
    const chip = document.createElement("button");
    chip.className = "chip";
    chip.innerHTML = modeIcon(card);
    chip.append(card.name);
    chip.addEventListener("click", () => playFavorites(mode));
    container.append(chip);
  });
}

function playFavorites(mode) {
  state.settings[`${mode}RatingFilter`] = "liked";
  syncRatingFilter(mode);
  invalidateMediaPools();
  if (mode === "feed") state.feed.dirty = true;
  queueSettingsSave();
  setMode(mode);
  toast(`${workspaceNames[mode]} is showing only what you kept. Change it under Options → Show.`);
}
