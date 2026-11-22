/* ==========================================================================
   Storage — how much of the drive each model takes

   Every model (a top-level folder) by the space its photos and videos
   take, largest first: videos and photos apart, its share of the library,
   what you kept and passed of it, and which of its folders hold the most.

   The sizes are the ones the library already lists for every file, so the
   page opens at once and nothing walks the drive. That also sets what it
   counts: photos and videos only. The trash, skipped files and anything
   else in a model's folder are not in it, and the page says so. Free space
   comes from the download status, when downloads go to this library's drive.
   ========================================================================== */

const STORAGE_SHOWN = 25;
const storagePage = { kind: "all", sort: "size", search: "", showAll: false, searchTimer: 0 };
const STORAGE_KINDS = { all: ["images", "videos"], videos: ["videos"], photos: ["images"] };

MODE_CARDS.push({
  mode: "storage",
  name: "Storage",
  blurb: "How much space each model takes on the drive, videos and photos apart.",
  icon: "M3 13.5 6 5h12l3 8.5V19H3zM3 13.5h18M16.5 16.25h1",
  stat: () => {
    const bytes = ["images", "videos"].reduce((sum, key) =>
      sum + (state.library[key] || []).reduce((total, item) => total + (Number(item.size) || 0), 0), 0);
    return bytes ? `${storageSize(bytes)} of media` : "nothing yet";
  },
});

registerMode("storage", {
  enter() {
    enterStorage();
  },
  // The library changed (a rescan, a download adding files, a delete).
  refresh() {
    if (state.currentMode === "storage") renderStorage();
  },
});

async function enterStorage() {
  storagePage.showAll = false;
  renderStorage();
  // Free space on the drive is part of the download status.
  if (!state.features.has("simp")) return;
  await loadDownloadStatus();
  if (state.currentMode === "storage") renderStorage();
}

// One row per model, from the files of one kind (all, videos or photos).
function storageRows(kind) {
  const rows = new Map();
  for (const key of STORAGE_KINDS[kind] || STORAGE_KINDS.all) {
    const video = key === "videos";
    for (const item of state.library[key] || []) {
      const folder = item.folder || "";
      const model = folder.split("/")[0];
      let row = rows.get(model);
      if (!row) {
        row = { model, bytes: 0, files: 0, videoBytes: 0, videos: 0, photoBytes: 0, photos: 0,
          keptBytes: 0, passedBytes: 0, folders: new Map() };
        rows.set(model, row);
      }
      const size = Number(item.size) || 0;
      row.bytes += size;
      row.files += 1;
      if (video) {
        row.videoBytes += size;
        row.videos += 1;
      } else {
        row.photoBytes += size;
        row.photos += 1;
      }
      if (isKept(item)) row.keptBytes += size;
      else if (item.rating === "dislike") row.passedBytes += size;
      row.folders.set(folder, (row.folders.get(folder) || 0) + size);
    }
  }
  // Largest first; the size rank stays with a model whatever the order shown.
  const sorted = [...rows.values()].sort((a, b) => b.bytes - a.bytes || b.files - a.files || a.model.localeCompare(b.model));
  sorted.forEach((row, index) => { row.rank = index + 1; });
  return sorted;
}

// Free space on the library's drive, when the download status measured it there.
function storageFreeBytes() {
  const status = downloads.status;
  const root = (state.currentMediaDirectory || "").replace(/\/+$/, "");
  const target = (status?.target || "").replace(/\/+$/, "");
  if (!root || !target || !Number.isFinite(status?.freeBytes)) return null;
  return target === root || target.startsWith(`${root}/`) ? status.freeBytes : null;
}

// formatBytes, but under a megabyte in KB, so a few small files do not read "0.0 MB".
function storageSize(bytes) {
  return bytes < 1024 ** 2 ? `${Math.round(bytes / 1024).toLocaleString()} KB` : formatBytes(bytes);
}

function storageSubfolderName(folder, model) {
  if (folder === model) return "loose files";
  return folder.slice(model.length + 1);
}

function storageTile(value, label, tone = "") {
  const box = document.createElement("div");
  box.className = `ranked-stat${tone ? ` is-${tone}` : ""}`;
  box.innerHTML = "<strong></strong><span></span>";
  box.querySelector("strong").textContent = value;
  box.querySelector("span").textContent = label;
  return box;
}

function renderStorage() {
  const everything = storageRows("all");
  const total = everything.reduce((sum, row) => sum + row.bytes, 0);
  const videoBytes = everything.reduce((sum, row) => sum + row.videoBytes, 0);
  const videos = everything.reduce((sum, row) => sum + row.videos, 0);
  const photos = everything.reduce((sum, row) => sum + row.photos, 0);
  const passed = everything.reduce((sum, row) => sum + row.passedBytes, 0);
  const top = everything.slice(0, 10).reduce((sum, row) => sum + row.bytes, 0);

  const tiles = [
    storageTile(storageSize(total), `in the library · ${plural(videos + photos, "file", "files")}`),
    storageTile(storageSize(videoBytes), `videos · ${plural(videos, "clip", "clips")}`),
    storageTile(storageSize(total - videoBytes), `photos · ${photos.toLocaleString()}`),
    storageTile(everything.length.toLocaleString(), everything.length > 10 && total
      ? `models · the 10 largest hold ${formatPercent(top / total)}` : everything.length === 1 ? "model" : "models"),
  ];
  // Passing on a file does not delete it: this is what Dangerous could free.
  if (passed) tiles.push(storageTile(storageSize(passed), "passed, still on the drive", "pass"));
  const free = storageFreeBytes();
  if (free !== null) tiles.push(storageTile(storageSize(free), "free on the drive"));
  el("storageStats").replaceChildren(...tiles);

  const kind = storagePage.kind;
  syncSegmented(el("storageKind"), "storageKind", kind);
  syncSegmented(el("storageSort"), "storageSort", storagePage.sort);
  const ranked = kind === "all" ? everything : storageRows(kind);
  const kindTotal = ranked.reduce((sum, row) => sum + row.bytes, 0);
  const largest = ranked[0]?.bytes || 0;
  const needle = storagePage.search.trim().toLowerCase();
  const rows = needle ? ranked.filter((row) => folderLabel(row.model).toLowerCase().includes(needle)) : ranked.slice();
  if (storagePage.sort === "name") {
    rows.sort((a, b) => folderLabel(a.model).localeCompare(folderLabel(b.model), undefined, { numeric: true, sensitivity: "base" }));
  }

  el("storageNote").textContent = ranked.length
    ? `${plural(ranked.length, "model", "models")} · ${storageSize(kindTotal)} of ${kind === "all" ? "photos and videos" : kind}`
    : "";
  el("storageLegend").hidden = kind !== "all" || !rows.length;

  // Largest first shows the top few until asked; A–Z and a search show every match.
  const cappable = !needle && storagePage.sort === "size" && rows.length > STORAGE_SHOWN;
  const capped = cappable && !storagePage.showAll;
  const shown = capped ? rows.slice(0, STORAGE_SHOWN) : rows;
  el("storageRows").replaceChildren(...shown.map((row) => storageRow(row, kind, kindTotal, largest)));

  el("storageEmpty").hidden = rows.length > 0;
  el("storageEmpty").textContent = needle ? "No model matches."
    : kind === "videos" ? "No videos in the library."
    : kind === "photos" ? "No photos in the library."
    : "No photos or videos in the library yet.";
  const more = el("storageMore");
  more.hidden = !cappable;
  more.textContent = storagePage.showAll ? `Show the ${STORAGE_SHOWN} largest` : `Show all ${rows.length.toLocaleString()} models`;
}

function storageRow(row, kind, kindTotal, largest) {
  const entry = document.createElement("li");
  entry.className = `storage-row${row.rank <= 3 ? " is-top" : ""}`;

  const rank = document.createElement("span");
  rank.className = "ranked-rank";
  rank.textContent = String(row.rank);
  rank.title = row.rank === 1 ? "The largest" : `Number ${row.rank} by size`;

  const body = document.createElement("div");
  body.className = "storage-body";

  // The name opens the model's own page in Collection.
  const name = document.createElement("button");
  name.type = "button";
  name.className = "ranked-model-link";
  name.textContent = folderLabel(row.model);
  name.addEventListener("click", () => {
    setMode("ranked");
    openModelPage(row.model);
  });

  // Bars compare models with each other: the largest fills the row. With
  // both kinds counted, the bar is videos then photos.
  const bar = document.createElement("div");
  bar.className = "ranked-bar storage-bar";
  bar.setAttribute("aria-hidden", "true");
  const share = (bytes) => (largest ? (bytes / largest) * 100 : 0);
  const parts = kind === "all"
    ? [["is-video", row.videoBytes], ["is-photo", row.photoBytes]]
    : [[kind === "videos" ? "is-video" : "is-photo", row.bytes]];
  parts.filter(([, bytes]) => bytes > 0).forEach(([tone, bytes]) => {
    const fill = document.createElement("i");
    fill.className = tone;
    fill.style.width = `${Math.max(1, share(bytes))}%`;
    bar.append(fill);
  });

  const meta = document.createElement("span");
  meta.className = "subtle";
  meta.textContent = [
    `${kindTotal ? formatPercent(row.bytes / kindTotal) : "--"} of ${kind === "all" ? "the library" : `all ${kind}`}`,
    plural(row.files, kind === "videos" ? "clip" : kind === "photos" ? "photo" : "file", kind === "videos" ? "clips" : kind === "photos" ? "photos" : "files"),
    row.keptBytes ? `${storageSize(row.keptBytes)} kept` : "",
    row.passedBytes ? `${storageSize(row.passedBytes)} passed` : "",
  ].filter(Boolean).join(" · ");

  body.append(name, bar, meta);

  if (kind === "all") {
    const split = document.createElement("span");
    split.className = "storage-split";
    [["is-video", "Videos", row.videoBytes, row.videos], ["is-photo", "Photos", row.photoBytes, row.photos]]
      .filter(([, , , count]) => count > 0)
      .forEach(([tone, label, bytes, count]) => {
        const part = document.createElement("span");
        const key = document.createElement("i");
        key.className = `storage-key ${tone}`;
        key.setAttribute("aria-hidden", "true");
        part.append(key, `${label} ${storageSize(bytes)} (${count.toLocaleString()})`);
        split.append(part);
      });
    body.append(split);
  }

  // Which of the model's folders take the most (cyberdrop-dl makes several).
  if (row.folders.size > 1) {
    const folders = [...row.folders].sort((a, b) => b[1] - a[1]);
    const subs = document.createElement("span");
    subs.className = "ranked-subs";
    subs.textContent = "Most space: " + folders.slice(0, 3)
      .map(([folder, bytes]) => `${storageSubfolderName(folder, row.model)} ${storageSize(bytes)}`).join(" · ");
    subs.title = folders.map(([folder, bytes]) => `${folderLabel(folder)}: ${storageSize(bytes)}`).join("\n");
    body.append(subs);
  }

  const size = document.createElement("strong");
  size.className = "storage-size";
  size.textContent = storageSize(row.bytes);

  entry.append(rank, body, size);
  return entry;
}

function bindStorage() {
  bindSegmented(el("storageKind"), "storageKind", (value) => {
    if (!STORAGE_KINDS[value]) return;
    storagePage.kind = value;
    renderStorage();
  });
  bindSegmented(el("storageSort"), "storageSort", (value) => {
    storagePage.sort = value === "name" ? "name" : "size";
    renderStorage();
  });
  el("storageSearch").addEventListener("input", (event) => {
    window.clearTimeout(storagePage.searchTimer);
    storagePage.searchTimer = window.setTimeout(() => {
      storagePage.search = event.target.value;
      renderStorage();
    }, 150);
  });
  el("storageMore").addEventListener("click", () => {
    storagePage.showAll = !storagePage.showAll;
    renderStorage();
  });
}

document.addEventListener("DOMContentLoaded", bindStorage);
