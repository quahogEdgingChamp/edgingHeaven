/* ==========================================================================
   Mix — photos and clips together, as a feed of posts

   Feed is clips only, one full screen at a time. Mix is the other kind of
   feed: posts you scroll past at your own pace, each with a header (the
   model and where it came from), the photo or clip, and a row of buttons.

   - The deal is lazy. Photos and clips are shuffled once each (or scored, in
     smart order) and a post is drawn from one or the other as you scroll,
     in the proportion Adjust → Mix asks for.
   - A photo post can become a set: the next few photos of the same folder
     in name order, which is how a shoot or a gallery download lands on
     disk. You swipe through it sideways, like a carousel post.
   - Only one clip plays: the one on the line 45% down the screen. Clips
     start muted, as in any feed; the speaker turns sound on for all.
   - Posts far from the screen give their media back (clips are released,
     photos drop their src) so a long scroll does not pile up decoders and
     decoded bitmaps on a phone.
   - Keep and Love leave you where you are, as a like does. Pass folds the
     post (or the photo in a set) away, with Undo.

   Stories (the row of models on top) are in 48-mixstories.js.
   ========================================================================== */

const MIX_BATCH = 6;
const MIX_CLIP_SHARE = { photos: 0.25, even: 0.5, videos: 0.75 };
// How likely a photo post grows into a set, and how big a set gets.
const MIX_SET_ODDS = 0.45;
const MIX_SET_MIN = 2;
const MIX_SET_MAX = 6;

const mix = {
  bound: false,
  signature: "",
  posts: [],
  photos: [],
  videos: [],
  photoAt: 0,
  videoAt: 0,
  used: new Set(),
  credit: 0,
  byFolder: new Map(),
  total: 0,
  activeId: -1,
  frame: 0,
  near: null,
  sentinel: null,
  playRetry: 0,
};

Object.assign(PLAY_SETTING_RANGES, { mixVolume: [0, 1] });
Object.assign(PLAY_SETTING_CHOICES, { mixBlend: ["photos", "even", "videos"], mixOrder: ["random", "smart"] });
PLAY_SETTING_SWITCHES.push("mixCarousels", "mixStories");

registerModeUI("mix", {
  card: {
    name: "Mix",
    blurb: "Photos and clips together in one feed of posts, with stories of each model's newest files.",
    icon: "M4 4h7v7H4zM13 4h7v7h-7zM4 13h7v7H4zM15 14l5 3-5 3z",
    stat: () => {
      const counts = state.library.counts || {};
      return (counts.images || 0) + (counts.videos || 0) ? "photos + clips" : "nothing yet";
    },
  },
  defaults: {
    mixRatingFilter: "all",
    mixOrder: "random",
    mixBlend: "even",
    mixCarousels: true,
    mixStories: true,
    mixVolume: 0.6,
  },
  summary: () => {
    const photos = modeSource("mix", "images").length;
    const videos = modeSource("mix", "videos").length;
    if (!photos && !videos) return "Nothing matches these folders and Show.";
    const blend = { photos: "mostly photos", even: "photos and clips evenly", videos: "mostly clips" }[state.settings.mixBlend] || "photos and clips";
    const sets = state.settings.mixCarousels ? ", photos from one set grouped into posts" : "";
    return `${plural(photos, "photo", "photos")} and ${plural(videos, "clip", "clips")}, ${blend}${sets}.`;
  },
});

/* ---- the deal ---- */

function mixSignature() {
  return `${mediaPoolVersion}:${state.settings.mixOrder}:${state.settings.mixBlend}:${state.settings.mixCarousels}`;
}

function dealMix() {
  mix.photos = modeSource("mix", "images").map((item) => ({ ...item, kind: "photo" }));
  mix.videos = modeSource("mix", "videos").map((item) => ({ ...item, kind: "video" }));
  mix.total = mix.photos.length + mix.videos.length;
  // Sets follow the folder's own name order, so build that before shuffling.
  mix.byFolder = new Map();
  [...mix.photos].sort((a, b) => a.path.localeCompare(b.path, undefined, { numeric: true })).forEach((item) => {
    if (!mix.byFolder.has(item.folder)) mix.byFolder.set(item.folder, []);
    mix.byFolder.get(item.folder).push(item);
  });
  shuffleBalanced(mix.photos, "mix");
  shuffleBalanced(mix.videos, "mix");
  mix.photoAt = 0;
  mix.videoAt = 0;
  mix.used = new Set();
  mix.posts = [];
  mix.credit = Math.random();
  mix.signature = mixSignature();
}

function takeNext(list, key) {
  while (mix[key] < list.length) {
    const item = list[mix[key]];
    mix[key] += 1;
    if (!mix.used.has(item.path)) {
      mix.used.add(item.path);
      return item;
    }
  }
  return null;
}

function photosLeft() {
  return mix.photoAt < mix.photos.length;
}

function videosLeft() {
  return mix.videoAt < mix.videos.length;
}

// The photos that sit next to `first` in its folder and have not been shown.
function photoSet(first) {
  const siblings = mix.byFolder.get(first.folder) || [];
  const at = siblings.findIndex((item) => item.path === first.path);
  const size = MIX_SET_MIN + Math.floor(Math.random() * (MIX_SET_MAX - MIX_SET_MIN + 1));
  const set = [first];
  for (let index = at + 1; index < siblings.length && set.length < size; index += 1) {
    const item = siblings[index];
    if (mix.used.has(item.path)) break;
    mix.used.add(item.path);
    set.push(item);
  }
  return set;
}

// Clips come round at the share Adjust → Mix asks for, spread out rather
// than left to a coin (six photos in a row on an even mix is a coin's doing,
// and it reads as broken). A little jitter keeps the rhythm from showing.
function nextMixPost() {
  const share = MIX_CLIP_SHARE[state.settings.mixBlend] ?? 0.5;
  mix.credit += share + (Math.random() - 0.5) * 0.3;
  let wantVideo = mix.credit >= 1;
  if (wantVideo) mix.credit -= 1;
  for (let attempt = 0; attempt < 2; attempt += 1) {
    if (wantVideo && videosLeft()) {
      const item = takeNext(mix.videos, "videoAt");
      if (item) return { id: mix.posts.length, items: [item] };
    } else if (!wantVideo && photosLeft()) {
      const item = takeNext(mix.photos, "photoAt");
      if (item) {
        const items = state.settings.mixCarousels && Math.random() < MIX_SET_ODDS ? photoSet(item) : [item];
        return { id: mix.posts.length, items };
      }
    }
    wantVideo = !wantVideo;
  }
  return null;
}

/* ---- posts on the page ---- */

function mixModel(item) {
  const folder = item.folder || "";
  const slash = folder.indexOf("/");
  return {
    model: folder ? (slash === -1 ? folder : folder.slice(0, slash)) : "Library root",
    rest: slash === -1 ? "" : folder.slice(slash + 1),
  };
}

function mixInitials(name) {
  const words = name.replace(/[_.-]+/g, " ").trim().split(/\s+/).filter(Boolean);
  return ((words[0]?.[0] || "?") + (words[1]?.[0] || "")).toUpperCase();
}

function mixHue(name) {
  let hash = 0;
  for (const char of name) hash = (hash * 31 + char.codePointAt(0)) >>> 0;
  return hash % 360;
}

function shortAgo(epochSeconds) {
  const seconds = Math.max(0, Date.now() / 1000 - (epochSeconds || 0));
  const units = [["y", 31536000], ["w", 604800], ["d", 86400], ["h", 3600], ["m", 60]];
  for (const [unit, size] of units) {
    if (seconds >= size) return `${Math.floor(seconds / size)}${unit}`;
  }
  return "now";
}

// formatBytes reads 0.0 MB for a small photo; a caption wants KB there.
function mixSize(bytes) {
  return bytes < 1024 ** 2 ? `${Math.max(1, Math.round(bytes / 1024))} KB` : formatBytes(bytes);
}

function iconButton(className, icon, label) {
  const button = document.createElement("button");
  button.type = "button";
  button.className = `mix-act ${className}`;
  button.setAttribute("aria-label", label);
  button.innerHTML = `<svg aria-hidden="true"><use href="#${icon}" /></svg>`;
  return button;
}

function buildMixPost(post) {
  const first = post.items[0];
  const { model, rest } = mixModel(first);
  const article = document.createElement("article");
  article.className = "mix-post";
  article.dataset.post = String(post.id);
  article.dataset.kind = first.kind === "video" ? "video" : post.items.length > 1 ? "set" : "photo";
  post.slide = 0;

  const head = document.createElement("header");
  head.className = "mix-head";
  const avatar = document.createElement("span");
  avatar.className = "mix-post-avatar";
  avatar.textContent = mixInitials(model);
  avatar.style.setProperty("--hue", String(mixHue(model)));
  if (finderLook) faceFor(avatar, model);
  const who = document.createElement("div");
  who.className = "mix-who";
  const name = document.createElement("strong");
  name.textContent = model;
  const sub = document.createElement("span");
  sub.className = "mix-sub";
  who.append(name, sub);
  const when = document.createElement("time");
  when.className = "mix-when";
  when.textContent = shortAgo(first.mtime);
  if (first.mtime) when.dateTime = new Date(first.mtime * 1000).toISOString();
  head.append(avatar, who, when);

  const media = document.createElement("div");
  media.className = "mix-media";
  if (first.kind === "video") {
    media.append(buildMixClip(post, article));
  } else {
    media.append(buildMixPhotos(post, article));
  }
  bindMixTaps(media, post, article);

  const actions = document.createElement("div");
  actions.className = "mix-actions";
  const keep = iconButton("mix-keep", "i-heart", "Keep");
  const love = iconButton("mix-love", "i-star", "Love");
  const pass = iconButton("mix-pass", "i-x", "Pass");
  keep.addEventListener("click", () => rateMixPost(post.id, "like", true));
  love.addEventListener("click", () => rateMixPost(post.id, "love", true));
  pass.addEventListener("click", () => passMixPost(post.id));
  const spacer = document.createElement("span");
  spacer.className = "mix-spacer";
  actions.append(keep, love, pass, spacer);
  if (post.items.length > 1) {
    const dots = document.createElement("div");
    dots.className = "mix-dots";
    dots.setAttribute("aria-hidden", "true");
    post.items.forEach(() => dots.append(document.createElement("i")));
    actions.insertBefore(dots, spacer);
  }

  const caption = document.createElement("p");
  caption.className = "mix-caption";

  const folded = document.createElement("div");
  folded.className = "mix-folded";
  folded.hidden = true;
  const foldedText = document.createElement("span");
  const undo = document.createElement("button");
  undo.type = "button";
  undo.className = "text-button";
  undo.textContent = "Undo";
  undo.addEventListener("click", () => undoMixPass(post.id));
  folded.append(foldedText, undo);

  article.append(head, media, actions, caption, folded);
  post.node = article;
  syncMixPost(post);
  return article;
}

function buildMixPhotos(post, article) {
  const track = document.createElement("div");
  track.className = "mix-track";
  post.items.forEach((item, index) => {
    const slide = document.createElement("div");
    slide.className = "mix-slide";
    const img = document.createElement("img");
    img.alt = "";
    img.decoding = "async";
    img.draggable = false;
    img.dataset.src = mediaUrl(item.path);
    img.addEventListener("load", () => {
      if (index === 0 && img.naturalWidth) setMixAspect(article, img.naturalWidth, img.naturalHeight);
    });
    img.addEventListener("error", () => {
      if (img.getAttribute("src")) slide.classList.add("is-broken");
    });
    slide.append(img);
    track.append(slide);
  });
  if (post.items.length > 1) {
    const count = document.createElement("span");
    count.className = "mix-count";
    const wrap = document.createDocumentFragment();
    wrap.append(track, count);
    track.addEventListener("scroll", () => {
      const index = Math.round(track.scrollLeft / Math.max(1, track.clientWidth));
      if (index !== post.slide) {
        post.slide = clampNumber(index, 0, post.items.length - 1);
        syncMixPost(post);
        if (Number(article.dataset.post) === mix.activeId) beginMixWatch(post);
      }
    }, { passive: true });
    return wrap;
  }
  return track;
}

function buildMixClip(post, article) {
  const item = post.items[0];
  const shell = document.createElement("div");
  shell.className = "mix-clip";
  const video = document.createElement("video");
  video.playsInline = true;
  video.muted = true;
  video.loop = true;
  video.preload = "none";
  video.dataset.path = item.path;
  video.poster = thumbUrl(item.path);
  attachPlayer(video, {
    mode: "mix",
    onReady: (element) => {
      if (element.videoWidth) setMixAspect(article, element.videoWidth, element.videoHeight);
    },
    onTime: (element) => {
      const fill = shell.querySelector(".mix-clip-bar i");
      if (fill && element.duration) fill.style.width = `${(element.currentTime / element.duration) * 100}%`;
    },
    onBroken: () => removeMixPost(post.id),
    onSkip: () => scrollMixBy(1),
  });
  const sound = document.createElement("button");
  sound.type = "button";
  sound.className = "mix-sound";
  sound.addEventListener("click", (event) => {
    event.stopPropagation();
    toggleVideoAudio();
  });
  const bar = document.createElement("div");
  bar.className = "mix-clip-bar";
  bar.append(document.createElement("i"));
  shell.append(video, sound, bar);
  return shell;
}

// The box takes the first file's shape, between 4:5 tall and 1.91:1 wide as
// a feed does; a taller clip or photo sits inside it, never cropped.
function setMixAspect(article, width, height) {
  const ratio = clampNumber(width / height, finderLook ? 0.66 : 0.8, 1.91);
  article.style.setProperty("--mix-aspect", String(ratio));
}

function bindMixTaps(media, post, article) {
  let timer = 0;
  media.addEventListener("click", (event) => {
    if (event.target.closest("button")) return;
    if (timer) {
      window.clearTimeout(timer);
      timer = 0;
      mixHeartBurst(article);
      rateMixPost(post.id, "like", false);
      return;
    }
    timer = window.setTimeout(() => {
      timer = 0;
      const video = article.querySelector("video");
      if (video) playerFor(video)?.toggle();
    }, 280);
  });
}

function mixHeartBurst(article) {
  const media = article.querySelector(".mix-media");
  media.classList.remove("is-kept");
  void media.offsetWidth;
  media.classList.add("is-kept");
  window.setTimeout(() => media.classList.remove("is-kept"), 700);
}

function currentSlideItem(post) {
  return post.items[post.slide] || post.items[0];
}

// Header, caption, buttons and dots for the photo or clip now showing.
function syncMixPost(post) {
  const article = post.node;
  if (!article) return;
  const item = currentSlideItem(post);
  const { rest } = mixModel(item);
  const why = smartWhy("mix", item.path);
  article.querySelector(".mix-sub").textContent = [rest, why].filter(Boolean).join(" · ");
  const caption = article.querySelector(".mix-caption");
  caption.textContent = "";
  const name = document.createElement("b");
  name.textContent = item.name;
  caption.append(name, ` · ${mixSize(item.size || 0)}`);
  const rating = item.rating || "";
  article.querySelector(".mix-keep").classList.toggle("on", rating === "like" || rating === "love");
  article.querySelector(".mix-love").classList.toggle("on", rating === "love");
  article.querySelector(".mix-pass").classList.toggle("on", rating === "dislike");
  article.querySelector(".mix-keep").setAttribute("aria-pressed", String(rating === "like" || rating === "love"));
  article.querySelector(".mix-love").setAttribute("aria-pressed", String(rating === "love"));
  article.querySelectorAll(".mix-dots i").forEach((dot, index) => dot.classList.toggle("on", index === post.slide));
  const count = article.querySelector(".mix-count");
  if (count) count.textContent = `${post.slide + 1}/${post.items.length}`;
  article.querySelectorAll(".mix-slide").forEach((slide, index) => {
    slide.classList.toggle("is-passed", post.items[index].rating === "dislike");
  });
  const sound = article.querySelector(".mix-sound");
  if (sound) {
    const on = state.audioUnlocked && Number(state.settings.mixVolume) > 0;
    sound.innerHTML = `<svg aria-hidden="true"><use href="#${on ? "i-sound" : "i-muted"}" /></svg>`;
    sound.setAttribute("aria-label", on ? "Sound off" : "Sound on");
  }
}

function appendMixBatch() {
  const fragment = document.createDocumentFragment();
  for (let count = 0; count < MIX_BATCH; count += 1) {
    const post = nextMixPost();
    if (!post) break;
    mix.posts.push(post);
    fragment.append(buildMixPost(post));
  }
  const host = el("mixPosts");
  const added = [...fragment.children];
  host.append(fragment);
  added.forEach((node) => mix.near?.observe(node));
  syncMixEnd();
}

function syncMixEnd() {
  const end = el("mixEnd");
  const done = !photosLeft() && !videosLeft();
  end.hidden = !done;
  if (!done) return;
  end.textContent = mix.posts.length
    ? `You're all caught up: ${plural(mix.used.size, "file", "files")} in ${plural(mix.posts.length, "post", "posts")}. Reshuffle under Adjust to go again.`
    : "Nothing matches these folders and Show. Change them under Adjust.";
}

function syncMixProgress() {
  const note = el("mixProgress");
  if (!note) return;
  const post = mix.posts[mix.activeId];
  note.textContent = post && mix.total ? `${Math.min(mix.used.size, mix.total).toLocaleString()} of ${mix.total.toLocaleString()}` : "";
}

/* ---- media near the screen, and the one clip that plays ---- */

function mixScroller() {
  return el("mixScroller");
}

function bindMixWindow() {
  const root = mixScroller();
  // Two screens above and below hold media; anything further gives it back.
  mix.near = new IntersectionObserver((entries) => {
    entries.forEach((entry) => {
      const post = mix.posts[Number(entry.target.dataset.post)];
      if (post) entry.isIntersecting ? wakeMixPost(post) : sleepMixPost(post);
    });
  }, { root, rootMargin: "200% 0px" });
  // The end of the list coming close deals the next posts.
  mix.sentinel = new IntersectionObserver((entries) => {
    if (entries.some((entry) => entry.isIntersecting) && state.currentMode === "mix") {
      appendMixBatch();
    }
  }, { root, rootMargin: "150% 0px" });
  mix.sentinel.observe(el("mixSentinel"));
  root.addEventListener("scroll", () => {
    if (mix.frame) return;
    mix.frame = window.requestAnimationFrame(() => {
      mix.frame = 0;
      syncMixActive();
    });
  }, { passive: true });
}

function wakeMixPost(post) {
  if (!post.node || post.node.classList.contains("is-folded")) return;
  post.node.querySelectorAll("img[data-src]").forEach((img) => {
    if (!img.getAttribute("src")) img.src = img.dataset.src;
  });
  const video = post.node.querySelector("video");
  if (video && !video.getAttribute("src")) {
    playerFor(video)?.load(post.items[0], { loop: true, autoplay: false, preload: "metadata" });
  }
}

function sleepMixPost(post) {
  if (!post.node) return;
  post.node.querySelectorAll("img[data-src]").forEach((img) => img.removeAttribute("src"));
  const video = post.node.querySelector("video");
  if (video) playerFor(video)?.release();
}

// The active post is the one crossing a line 45% down the scroller.
function syncMixActive() {
  if (state.currentMode !== "mix") return;
  const root = mixScroller();
  const box = root.getBoundingClientRect();
  const line = box.top + box.height * 0.45;
  let found = -1;
  for (const node of el("mixPosts").children) {
    const rect = node.getBoundingClientRect();
    if (rect.bottom < line) continue;
    if (rect.top <= line) found = Number(node.dataset.post);
    break;
  }
  if (found === mix.activeId) return;
  mix.activeId = found;
  const post = mix.posts[found];
  playMixActive();
  if (post) beginMixWatch(post);
  syncMixProgress();
}

function beginMixWatch(post) {
  const item = currentSlideItem(post);
  watchBegin("mix", item.path, post.node.querySelector("video"));
  markSeen(item.path);
}

function playMixActive() {
  window.clearTimeout(mix.playRetry);
  el("mixPosts").querySelectorAll("video").forEach((video) => {
    const active = Number(video.closest(".mix-post")?.dataset.post) === mix.activeId;
    if (!active) {
      video.pause();
      return;
    }
    const post = mix.posts[mix.activeId];
    if (!video.getAttribute("src")) wakeMixPost(post);
    applyMixAudio();
    playerFor(video)?.play();
    // Firefox for Android now and then refuses a muted autoplay (bug
    // 1897707); one more try a moment later gets it going.
    mix.playRetry = window.setTimeout(() => {
      if (video.paused && state.currentMode === "mix" && Number(video.closest(".mix-post")?.dataset.post) === mix.activeId) {
        video.play().catch(() => {});
      }
    }, 600);
  });
}

function applyMixAudio() {
  const volume = clampNumber(Number(state.settings.mixVolume ?? 0.6), 0, 1);
  el("mixPosts")?.querySelectorAll("video").forEach((video) => {
    const active = Number(video.closest(".mix-post")?.dataset.post) === mix.activeId;
    video.volume = volume;
    video.muted = !active || !state.audioUnlocked || volume === 0;
  });
  mix.posts.forEach((post) => post.node?.querySelector(".mix-sound") && syncMixPost(post));
}

/* ---- rating ---- */

// Rate one file from a post or a story. Resolves true once saved.
async function mixRate(item, rating) {
  if (!item) return false;
  const previous = item.rating ?? null;
  recordRating(item.path, rating, item);
  try {
    await postJson("/api/rating", { path: item.path, rating });
  } catch (error) {
    recordRating(item.path, previous, item);
    toast("That rating did not save. Check the connection.");
    return false;
  }
  haptic();
  // The same file may sit in a post too (a story rated it).
  mix.posts.forEach((post) => {
    post.items.forEach((entry) => {
      if (entry.path === item.path && entry !== item) entry.rating = rating;
    });
    if (post.items.some((entry) => entry.path === item.path)) syncMixPost(post);
  });
  if (rating === "love") {
    const list = item.kind === "video" ? mix.videos : mix.photos;
    pullSimilarForward("mix", list, item.kind === "video" ? mix.videoAt : mix.photoAt, item);
  }
  return true;
}

// Tapping Keep or Love again takes it back, as a like does.
async function rateMixPost(id, rating, toggle) {
  const post = mix.posts[id];
  if (!post) return;
  const item = currentSlideItem(post);
  const current = item.rating ?? null;
  const clearing = toggle && (current === rating || (rating === "like" && current === "love"));
  const next = clearing ? null : rating;
  if (!clearing && current === rating) return;
  if (id === mix.activeId && next) watchNoteRated("mix");
  if (next === "love") mixHeartBurst(post.node);
  await mixRate(item, next);
  syncMixPost(post);
}

// Pass folds the post away. In a set it passes the photo showing and moves
// to the next one; the set folds when every photo in it is passed.
async function passMixPost(id) {
  const post = mix.posts[id];
  if (!post) return;
  const item = currentSlideItem(post);
  if (item.rating === "dislike") return;
  post.undo = { item, rating: item.rating ?? null };
  if (id === mix.activeId) watchNoteRated("mix");
  if (!(await mixRate(item, "dislike"))) return;
  const left = post.items.findIndex((entry) => entry.rating !== "dislike");
  if (left !== -1) {
    showMixSlide(post, left);
    toast(`Passed ${item.name}.`, 4000, { label: "Undo", run: () => undoMixPass(id) });
    return;
  }
  foldMixPost(post, item);
}

function foldMixPost(post, item) {
  const node = post.node;
  sleepMixPost(post);
  node.classList.add("is-folded");
  const folded = node.querySelector(".mix-folded");
  folded.hidden = false;
  folded.querySelector("span").textContent = post.items.length > 1 ? `Passed ${plural(post.items.length, "photo", "photos")}` : `Passed ${item.name}`;
}

async function undoMixPass(id) {
  const post = mix.posts[id];
  if (!post?.undo) return;
  const { item, rating } = post.undo;
  post.undo = null;
  if (!(await mixRate(item, rating))) return;
  post.node.classList.remove("is-folded");
  post.node.querySelector(".mix-folded").hidden = true;
  wakeMixPost(post);
  showMixSlide(post, post.items.indexOf(item));
}

function showMixSlide(post, index) {
  const track = post.node?.querySelector(".mix-track");
  if (!track || index < 0 || index >= post.items.length) return;
  track.scrollTo({ left: index * track.clientWidth, behavior: REDUCED_MOTION.matches ? "auto" : "smooth" });
  post.slide = index;
  syncMixPost(post);
}

function removeMixPost(id) {
  const post = mix.posts[id];
  if (!post?.node) return;
  sleepMixPost(post);
  mix.near?.unobserve(post.node);
  post.node.remove();
  post.node = null;
  mix.activeId = -1;
  syncMixActive();
}

/* ---- moving around ---- */

function mixPostNodes() {
  return [...el("mixPosts").children].filter((node) => !node.classList.contains("is-folded"));
}

function scrollMixBy(step) {
  const nodes = mixPostNodes();
  const at = nodes.findIndex((node) => Number(node.dataset.post) === mix.activeId);
  const target = nodes[clampNumber(at + step, 0, nodes.length - 1)];
  if (!target) return;
  if (at + step >= nodes.length - 2) appendMixBatch();
  const root = mixScroller();
  const top = target.getBoundingClientRect().top - root.getBoundingClientRect().top + root.scrollTop - 8;
  root.scrollTo({ top, behavior: REDUCED_MOTION.matches ? "auto" : "smooth" });
}

function stepMixSlide(step) {
  const post = mix.posts[mix.activeId];
  if (!post || post.items.length < 2) return false;
  showMixSlide(post, clampNumber(post.slide + step, 0, post.items.length - 1));
  return true;
}

function rebuildMix() {
  el("mixPosts").querySelectorAll("video").forEach((video) => playerFor(video)?.release());
  el("mixPosts").replaceChildren();
  mix.near?.disconnect();
  watchEnd("mix", "left");
  dealMix();
  mix.activeId = -1;
  mixScroller().scrollTop = 0;
  appendMixBatch();
  renderMixStoriesRow();
  // The panel may have only just been shown, so measure once layout settles.
  window.requestAnimationFrame(syncMixActive);
}

function renderMixStoriesRow() {
  const row = el("mixStories");
  if (!state.settings.mixStories) {
    row.hidden = true;
    return;
  }
  renderMixStories(row, playPool("mix"));
}

function bindMix() {
  if (mix.bound) return;
  mix.bound = true;
  bindMixWindow();
  el("mixTopButton").addEventListener("click", () => {
    mixScroller().scrollTo({ top: 0, behavior: REDUCED_MOTION.matches ? "auto" : "smooth" });
  });
  el("mixShuffleButton").addEventListener("click", () => {
    rebuildMix();
    closeDrawers();
  });
  bindSettingControls(el("mixDrawer"), (key) => {
    if (key === "mixVolume") applyMixAudio();
    else if (key === "mixStories") renderMixStoriesRow();
    else if (key !== "mixVolume") rebuildMix();
    syncDrawerSummaries();
  });
}

registerMode("mix", {
  enter() {
    bindMix();
    syncSettingControls(el("mixDrawer"));
    if (mix.signature !== mixSignature() || !mix.posts.length) {
      rebuildMix();
      return;
    }
    renderMixStoriesRow();
    mix.activeId = -1;
    window.requestAnimationFrame(syncMixActive);
  },
  quiet() {
    mixStoryQuiet();
    window.clearTimeout(mix.playRetry);
    el("mixPosts")?.querySelectorAll("video").forEach((video) => video.pause());
    watchEnd("mix", "left");
  },
  refresh() {
    mix.signature = "";
    if (state.currentMode === "mix") rebuildMix();
  },
  next() {
    scrollMixBy(1);
  },
  key(key, lower) {
    if (mixStoryOpen()) return mixStoryKey(key, lower);
    const post = mix.posts[mix.activeId];
    const actions = {
      ArrowDown: () => scrollMixBy(1),
      j: () => scrollMixBy(1),
      ArrowUp: () => scrollMixBy(-1),
      k: () => scrollMixBy(-1),
      ArrowRight: () => stepMixSlide(1) || scrollMixBy(1),
      ArrowLeft: () => stepMixSlide(-1) || scrollMixBy(-1),
      h: () => post && (mixHeartBurst(post.node), rateMixPost(post.id, "like", false)),
      l: () => post && rateMixPost(post.id, "love", true),
      x: () => post && passMixPost(post.id),
      " ": () => {
        const video = post?.node?.querySelector("video");
        if (video) playerFor(video)?.toggle();
      },
    };
    const action = actions[key] || actions[lower];
    if (!action) return false;
    action();
    return true;
  },
});
