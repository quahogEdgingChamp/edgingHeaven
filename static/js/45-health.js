/* ==========================================================================
   Library health — files that cannot play, and why

   Three sources, one row per file:
   - the server's check of every file's headers (health.py): MPEG-TS bytes
     under an .mp4 name, unfinished downloads, DRM, pictures that are not;
   - playback.jsonl: clips that failed, froze or lost their connection
     while you watched them, with what the browser said;
   - the files hidden as unreadable (state.brokenPaths on the server), which
     no mode shows any more. Try again un-hides one.

   The check runs on the server's own thread and is kept in health.json, so
   the page only asks for it and polls while it runs. A server started
   before this page existed has no "health" feature: the page then says to
   restart it and lists only what this browser hid in this visit.
   ========================================================================== */

const HEALTH_POLL_MS = 1500;
const healthPage = { filter: "all", data: null, loading: null, error: "", pollTimer: 0, autoStarted: false };
const HEALTH_FILTERS = ["all", "cantplay", "playback", "hidden", "info"];
const HEALTH_VIDEO_RE = /\.(mp4|webm|mov|m4v|avi|mkv|ts|wmv|flv|mpe?g|3gp)$/i;
// Status = icon + label + colour, so it never rests on colour alone.
const HEALTH_STATUS = {
  cantplay: { label: "Can't play", icon: "M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18zM9 9l6 6M15 9l-6 6" },
  playback: { label: "Keeps failing", icon: "M12 4 2.5 20h19zM12 10v4.5M12 17.2v.3" },
  hidden: { label: "Hidden", icon: "M3 3l18 18M10.6 6.1A9.4 9.4 0 0 1 12 6c5 0 8.5 4.5 9.5 6a17 17 0 0 1-3.2 3.6M6.3 7.9C4.4 9.2 3.1 11 2.5 12c1 1.5 4.5 6 9.5 6 1.4 0 2.7-.3 3.8-.9M9.9 9.9a3 3 0 0 0 4.2 4.2" },
  info: { label: "Info", icon: "M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18zM12 11v5.5M12 7.8v.2" },
};

MODE_CARDS.push({
  mode: "health",
  name: "Library health",
  blurb: "Files that cannot play in the browser or keep failing, and why.",
  icon: "M3 12h4l2.5-6 5 12 2.5-6h4",
  stat: () => {
    if (!state.features.has("health")) return "needs server update";
    if (!healthPage.data) return "check your files";
    const count = healthRows().filter((row) => row.cantPlay || row.playback).length;
    return count ? plural(count, "file to look at", "files to look at") : "no problems found";
  },
});

registerMode("health", {
  enter() {
    enterHealth();
  },
  quiet() {
    window.clearTimeout(healthPage.pollTimer);
  },
  // The library changed (a rescan, a delete elsewhere): rows for files that
  // are gone drop out on the next answer from the server.
  refresh() {
    if (state.currentMode !== "health") return;
    if (state.features.has("health")) loadHealth().then(renderHealth);
    else renderHealth();
  },
});

async function enterHealth() {
  renderHealth();
  if (!state.features.has("health")) return;
  await loadHealth();
  if (state.currentMode !== "health") return;
  // The first visit checks the library by itself; later visits show the
  // last check and leave a new one to the button.
  const data = healthPage.data;
  if (data && !data.scannedAt && !data.scanning && !healthPage.autoStarted && state.libraryReady) {
    healthPage.autoStarted = true;
    await startHealthScan();
    return;
  }
  renderHealth();
  pollHealth();
}

async function loadHealth() {
  if (!state.features.has("health")) return null;
  healthPage.loading ||= fetchJson("/api/health")
    .then((data) => {
      healthPage.data = data;
      healthPage.error = "";
      return data;
    })
    .catch((error) => {
      if (!error.locked) healthPage.error = error.message || "Could not load the check.";
      return healthPage.data;
    })
    .finally(() => { healthPage.loading = null; });
  return healthPage.loading;
}

async function startHealthScan() {
  if (!state.features.has("health")) return;
  try {
    healthPage.data = await postJson("/api/health/scan", {});
    healthPage.error = "";
  } catch (error) {
    if (!error.locked) healthPage.error = error.message || "Could not start the check.";
  }
  if (state.currentMode !== "health") return;
  renderHealth();
  pollHealth();
}

// While a check runs, ask again every 1.5 s; stop when it is done or the
// page is left (quiet).
function pollHealth() {
  window.clearTimeout(healthPage.pollTimer);
  if (!healthPage.data?.scanning || state.currentMode !== "health") return;
  healthPage.pollTimer = window.setTimeout(async () => {
    await loadHealth();
    if (state.currentMode !== "health") return;
    renderHealth();
    pollHealth();
  }, HEALTH_POLL_MS);
}

function healthLibraryItems() {
  const items = new Map();
  (state.library.images || []).forEach((item) => items.set(item.path, { ...item, kind: "photo" }));
  (state.library.videos || []).forEach((item) => items.set(item.path, { ...item, kind: "video" }));
  return items;
}

// The three sources merged by path. Without the server feature only the
// files this browser hid in this visit are known.
function healthRows() {
  const data = state.features.has("health") ? healthPage.data : null;
  const rows = new Map();
  const row = (path) => {
    if (!rows.has(path)) rows.set(path, { path, issue: null, playback: null, hidden: false, size: 0 });
    return rows.get(path);
  };
  (data?.issues || []).forEach((issue) => { Object.assign(row(issue.path), { issue, size: issue.size || 0 }); });
  (data?.playback || []).forEach((entry) => { row(entry.path).playback = entry; });
  const hidden = data ? data.hidden || [] : [...state.brokenPaths].map((path) => ({ path, size: 0 }));
  hidden.forEach((entry) => {
    const target = row(entry.path);
    target.hidden = true;
    target.size ||= entry.size || 0;
  });
  const library = healthLibraryItems();
  for (const target of rows.values()) {
    const known = library.get(target.path);
    target.item = known || null;
    target.size ||= known?.size || 0;
    target.cantPlay = target.issue?.severity === "error" || target.hidden;
    target.failing = !!target.playback;
    target.info = target.issue?.severity === "info";
    target.status = target.issue?.severity === "error" ? "cantplay" : target.hidden ? "hidden" : target.failing ? "playback" : "info";
    target.lastAt = target.playback?.lastAt ? Date.parse(target.playback.lastAt) / 1000 : 0;
  }
  const order = { cantplay: 0, playback: 1, hidden: 2, info: 3 };
  return [...rows.values()].sort((a, b) => order[a.status] - order[b.status] || b.lastAt - a.lastAt
    || a.path.localeCompare(b.path, undefined, { numeric: true, sensitivity: "base" }));
}

function healthMatches(row, filter) {
  if (filter === "cantplay") return row.cantPlay;
  if (filter === "playback") return row.failing;
  if (filter === "hidden") return row.hidden;
  if (filter === "info") return row.info;
  return true;
}

function healthTimes(count) {
  return count === 1 ? "once" : count === 2 ? "twice" : `${count.toLocaleString()} times`;
}

// What playback.jsonl says about one file, in words. A dropped connection
// (MediaError 2) is the link, not the file; the decoder's own message is
// what to look up when a clip will not open.
function healthPlaybackText(entry) {
  const decode = Math.max(0, entry.errors - (entry.networkErrors || 0));
  const drops = Math.max(entry.networkErrors || 0, entry.resumes || 0);
  const who = entry.browser || "The browser";
  const parts = [];
  if (decode) {
    const said = entry.lastCode === 2 ? "" : entry.lastMessage;
    const what = said ? `${who}: ${said}`
      : entry.lastCode === 4 ? `${who} could not open it (format not supported)`
      : entry.lastCode === 3 ? `${who} could not decode it`
      : `${who} reported an error`;
    parts.push(decode > 1 ? `${what} (${healthTimes(decode)})` : what);
  }
  if (entry.freezes) parts.push(`Froze ${healthTimes(entry.freezes)} while playing`);
  if (drops) parts.push(`Dropped connection ${healthTimes(drops)}${decode || entry.freezes ? "" : " — usually the network, not the file"}`);
  return parts.length ? `${parts.join(". ")}.` : "";
}

function healthTile(value, label, tone = "") {
  const box = storageTile(value, label);
  if (tone) box.classList.add(`is-${tone}`);
  return box;
}

function healthWhen(iso) {
  const seconds = Date.parse(iso) / 1000;
  return Number.isFinite(seconds) ? timeAgo(seconds) : "";
}

function renderHealth() {
  const supported = state.features.has("health");
  const data = supported ? healthPage.data : null;
  const rows = healthRows();
  el("healthRestart").hidden = supported;
  el("healthStats").hidden = !supported;
  el("healthScan").hidden = !supported;
  el("healthFilter").hidden = !supported;

  const scanning = !!data?.scanning;
  const counts = {
    all: rows.length,
    cantplay: rows.filter((row) => row.cantPlay).length,
    playback: rows.filter((row) => row.failing).length,
    hidden: rows.filter((row) => row.hidden).length,
    info: rows.filter((row) => row.info).length,
  };
  if (supported) {
    const checked = data
      ? data.checked === data.total || !scanning ? (data.total || 0).toLocaleString() : `${data.checked.toLocaleString()} / ${data.total.toLocaleString()}`
      : "--";
    el("healthStats").replaceChildren(
      healthTile(counts.cantplay.toLocaleString(), "can't play", counts.cantplay ? "pass" : ""),
      healthTile(rows.filter((row) => row.playback && (row.playback.errors || row.playback.freezes)).length.toLocaleString(), "playback problems"),
      healthTile(counts.hidden.toLocaleString(), "hidden as unreadable"),
      healthTile(checked, scanning ? "checked so far" : data?.scannedAt ? `checked · ${healthWhen(data.scannedAt)}` : "not checked yet"),
    );
  }

  const scan = el("healthScan");
  scan.disabled = scanning || !state.libraryReady;
  scan.querySelector("span").textContent = scanning ? "Checking…" : "Check library";
  el("healthNote").textContent = !supported ? ""
    : scanning ? (data.total ? `Checked ${(data.checked || 0).toLocaleString()} of ${data.total.toLocaleString()}` : "Starting the check…")
    : data?.scannedAt ? `Last checked ${healthWhen(data.scannedAt)}` : "";

  if (!HEALTH_FILTERS.includes(healthPage.filter)) healthPage.filter = "all";
  el("healthFilter").querySelectorAll("[data-health-filter]").forEach((chip) => {
    const value = chip.dataset.healthFilter;
    chip.classList.toggle("active", value === healthPage.filter);
    chip.setAttribute("aria-pressed", String(value === healthPage.filter));
    chip.querySelector("span").textContent = counts[value].toLocaleString();
  });

  const error = supported ? healthPage.error : "";
  el("healthError").hidden = !error;
  el("healthErrorText").textContent = error;
  const loading = supported && !data && !error;
  el("healthLoading").hidden = !loading;

  const shown = supported ? rows.filter((row) => healthMatches(row, healthPage.filter)) : rows;
  el("healthRows").replaceChildren(...shown.map((row) => healthRow(row, supported)));
  const nothing = supported && !!data && !rows.length;
  el("healthEmpty").hidden = !nothing;
  // While the first check runs there is nothing to report yet, not "no problems".
  const neverChecked = !data?.scannedAt;
  el("healthEmptyTitle").textContent = scanning && neverChecked ? "Checking your library…" : "No problems found";
  el("healthEmptyScan").disabled = scanning || !state.libraryReady;
  el("healthEmptyNote").textContent = scanning ? `Checking now: ${(data.checked || 0).toLocaleString()} of ${(data.total || 0).toLocaleString()}.`
    : data?.scannedAt ? `Last checked ${healthWhen(data.scannedAt)}, ${plural(data.total || 0, "file", "files")}.`
    : "The library has not been checked yet.";
  el("healthNone").hidden = !supported || !rows.length || shown.length > 0;
  // An old server only knows how many files are hidden, not which: this
  // browser knows the ones it hid itself.
  const unknown = Math.max(0, Number(state.brokenCount || 0) - rows.length);
  el("healthOldNote").hidden = supported || !unknown;
  el("healthOldNote").textContent = `${plural(unknown, "more hidden file is", "more hidden files are")} listed after the restart.`;
}

function healthRow(row, supported) {
  const entry = document.createElement("li");
  entry.className = `health-row is-${row.status}`;
  entry.dataset.path = row.path;

  const status = HEALTH_STATUS[row.status];
  const badge = document.createElement("span");
  badge.className = "health-status";
  badge.innerHTML = `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="${status.icon}"/></svg><span></span>`;
  badge.querySelector("span").textContent = status.label;

  const body = document.createElement("div");
  body.className = "health-body";
  const cut = row.path.lastIndexOf("/");
  const name = document.createElement("strong");
  name.className = "health-name";
  name.textContent = cut === -1 ? row.path : row.path.slice(cut + 1);
  name.title = row.path;
  const lines = [];
  if (row.issue) lines.push(row.issue.detail);
  if (row.playback) lines.push(healthPlaybackText(row.playback));
  if (row.hidden) {
    lines.push(lines.length ? "Hidden from every mode."
      : "Hidden from every mode: the browser could not open it. Try again if the drive was only disconnected.");
  }
  const problems = lines.filter(Boolean).map((text) => {
    const line = document.createElement("p");
    line.className = "health-problem";
    line.textContent = text;
    return line;
  });
  const meta = document.createElement("span");
  meta.className = "subtle health-meta";
  meta.textContent = [
    folderLabel(cut === -1 ? "" : row.path.slice(0, cut)),
    row.size ? storageSize(row.size) : "",
    row.lastAt ? `last failed ${timeAgo(row.lastAt)}` : "",
  ].filter(Boolean).join(" · ");
  body.append(name, ...problems, meta);

  const actions = document.createElement("div");
  actions.className = "health-actions";
  const button = (label, icon, run, className = "ghost-button") => {
    const control = document.createElement("button");
    control.type = "button";
    control.className = `${className} small-button`;
    control.innerHTML = `<svg aria-hidden="true"><use href="#${icon}" /></svg><span></span>`;
    control.querySelector("span").textContent = label;
    control.addEventListener("click", () => run(control));
    actions.append(control);
    return control;
  };
  button("Play", "i-play", () => playHealthRow(row));
  if (row.hidden) {
    const retry = button("Try again", "i-refresh", (control) => retryHealthRow(row, control));
    retry.disabled = !supported;
    if (!supported) retry.title = "Restart the server to turn this on.";
  }
  const trash = button("Move to trash", "i-trash", (control) => trashHealthRow(row, control), "danger-button");
  trash.disabled = !state.canTrash || (!row.item && !(supported && row.hidden));
  if (!state.canTrash) trash.title = "This drive is read-only.";

  entry.append(badge, body, actions);
  return entry;
}

function healthItem(row) {
  if (row.item) return row.item;
  const cut = row.path.lastIndexOf("/");
  return {
    path: row.path,
    name: cut === -1 ? row.path : row.path.slice(cut + 1),
    folder: cut === -1 ? "" : row.path.slice(0, cut),
    size: row.size,
    kind: HEALTH_VIDEO_RE.test(row.path) ? "video" : "photo",
  };
}

// The Gallery's preview, pointed at the rows on screen so ← → step
// through them.
function playHealthRow(row) {
  const rows = [...el("healthRows").children].map((node) => node.dataset.path);
  const byPath = new Map(healthRows().map((entry) => [entry.path, entry]));
  state.gallery.items = rows.map((path) => healthItem(byPath.get(path) || row));
  openLightbox(Math.max(0, rows.indexOf(row.path)));
}

async function retryHealthRow(row, control) {
  if (!state.features.has("health")) return;
  control.disabled = true;
  try {
    const result = await postJson("/api/broken/clear", { path: row.path });
    state.brokenPaths.delete(row.path);
    state.brokenCount = Math.max(0, Number(state.brokenCount || 0) - 1);
    syncBrokenSummary();
    if (healthPage.data) healthPage.data.hidden = (healthPage.data.hidden || []).filter((entry) => entry.path !== row.path);
    // The server added it back as an addition: the decks take it in after
    // the card on screen, as with a download, instead of reshuffling.
    if (result.item) await applyLibraryAdditions();
    else await loadState();
    toast(`${healthItem(row).name} is back in every mode.`);
  } catch (error) {
    if (!error.locked) toast(error.message || "Could not un-hide it.");
  }
  if (state.currentMode === "health") renderHealth();
}

async function trashHealthRow(row, control) {
  if (!state.canTrash) { toast("This drive is read-only. The file was not deleted."); return; }
  control.disabled = true;
  const library = state.currentMediaDirectory;
  const item = healthItem(row);
  try {
    const result = await postJson("/api/trash", { path: row.path, library });
    if (state.currentMediaDirectory !== library) return;
    if (row.item) {
      removeLibraryItem(row.path);
      state.library.updatedAt = result.updatedAt;
      state.librarySignature = librarySignature();
      state.feed.dirty = true;
    }
    healthForget(row.path);
    syncWorkspace();
    renderHealth();
    toast(`Moved ${item.name} to trash.`, 8000, { label: "Undo", run: () => untrashHealthRow(item, result.token, library) });
  } catch (error) {
    control.disabled = false;
    if (!error.locked) toast(error.message || "Could not move it to trash. The file is still here.");
  }
}

function healthForget(path) {
  const data = healthPage.data;
  if (data) {
    data.issues = (data.issues || []).filter((entry) => entry.path !== path);
    data.playback = (data.playback || []).filter((entry) => entry.path !== path);
    data.hidden = (data.hidden || []).filter((entry) => entry.path !== path);
  }
  state.brokenPaths.delete(path);
}

async function untrashHealthRow(item, token, library) {
  try {
    const result = await postJson("/api/restore", { token, library });
    if (state.currentMediaDirectory !== library) return;
    if (result.item) restoreLibraryItem(result);
    syncWorkspace();
    toast(`${item.name} is back.`);
  } catch (error) {
    if (!error.locked) toast(error.message || "Could not bring it back. It is still in Settings → trash.");
  }
  if (state.currentMode === "health") {
    await loadHealth();
    renderHealth();
  }
}

function bindHealth() {
  el("healthScan").addEventListener("click", startHealthScan);
  el("healthEmptyScan").addEventListener("click", startHealthScan);
  el("healthErrorRetry").addEventListener("click", async () => {
    await loadHealth();
    renderHealth();
    pollHealth();
  });
  el("healthFilter").addEventListener("click", (event) => {
    const chip = event.target.closest("[data-health-filter]");
    if (!chip) return;
    healthPage.filter = chip.dataset.healthFilter;
    renderHealth();
  });
}

document.addEventListener("DOMContentLoaded", bindHealth);
