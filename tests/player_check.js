// The shared player (static/js/05-player.js) in Node with no browser: fake
// video elements whose clock, errors and events we control, a fake timer.
//
//   node tests/player_check.js
"use strict";
const assert = require("assert");
const fs = require("fs");
const path = require("path");
const vm = require("vm");

const js = name => fs.readFileSync(path.join(__dirname, "..", "static", "js", name), "utf8");
// retryOrCondemn and friends, as the app has them.
const media = js("05-media.js");
const retrySection = media.slice(media.indexOf("const retryCounts"), media.indexOf("function mediaErrorIsFatal"));
assert(retrySection.length > 100, "retryOrCondemn section not found");

let intervals = [];
const posts = [], broken = [], loads = [];
const context = vm.createContext({
  URL, Number, Math, Map, WeakMap, Object, String, Promise, MutationObserver: class { observe() {} },
  location: { href: "http://x/" },
  navigator: { userAgent: "test" },
  document: { hidden: false },
  performance: { now: () => Date.now() },
  state: { currentMode: "feed", settings: { feedVolume: 0.5 }, audioUnlocked: true, brokenPaths: new Set() },
  controls: { galleryLightbox: { hidden: true } },
  postJson: (url, body) => { posts.push(body); return Promise.resolve(); },
  setInterval: fn => { intervals.push(fn); return intervals.length; },
  clearInterval: id => { if (id) intervals[id - 1] = null; },
  setTimeout: () => 0, clearTimeout: () => {},
  clampNumber: (n, lo, hi) => Math.min(hi, Math.max(lo, n)),
  mediaUrl: p => `/media?path=${encodeURIComponent(p)}&v=4`,
  loadVideoSource: (video, item) => { loads.push(item.path); video.dataset.path = item.path; video.dataset.loadToken = String(loads.length); video.setAttribute("src", `/media?path=${item.path}&v=4`); return video.dataset.loadToken; },
  isCurrentLoad: (video, token) => video.dataset.loadToken === token,
  playWhenReady: (video, token, at) => { if (Number.isFinite(at)) video.currentTime = at; video.play(); },
  releaseVideo: video => { video.attrs.src = undefined; delete video.dataset.path; },
  reportBrokenMedia: p => { if (context.state.brokenPaths.has(p)) return false; context.state.brokenPaths.add(p); broken.push(p); return true; },
  noteMediaLoaded: () => {},
  brokenStreakExhausted: () => false,
  skipOnScreenCalls: 0,
});
vm.runInContext(retrySection, context);
vm.runInContext(js("05-player.js"), context);
vm.runInContext("skipOnScreen = () => { skipOnScreenCalls += 1; }", context);
const attachPlayer = vm.runInContext("attachPlayer", context);
const playerFor = vm.runInContext("playerFor", context);

function fakeVideo() {
  const listeners = {};
  const video = {
    tagName: "VIDEO", attrs: {}, dataset: {}, hidden: false,
    paused: true, ended: false, seeking: false, autoplay: false, loop: false, preload: "auto",
    currentTime: 0, duration: 30, volume: 1, muted: false, playbackRate: 1,
    readyState: 4, networkState: 1, buffered: { length: 1, start: () => 0, end: () => 5 },
    videoWidth: 1920, videoHeight: 1080, error: null, plays: 0, reloads: 0,
    getVideoPlaybackQuality: () => ({ totalVideoFrames: 60, droppedVideoFrames: 0 }),
    getAttribute: name => video.attrs[name] ?? null,
    setAttribute: (name, value) => { video.attrs[name] = value; },
    closest: () => null,
    load() { video.reloads += 1; video.currentTime = 0; },
    play() { video.plays += 1; video.paused = false; return Promise.resolve(); },
    pause() { video.paused = true; },
    addEventListener(type, fn, options) { (listeners[type] ||= []).push({ fn, once: options?.once }); },
    fire(type) {
      const list = listeners[type] || [];
      listeners[type] = list.filter(entry => !entry.once);
      list.forEach(entry => entry.fn());
    },
  };
  return video;
}
const tick = () => intervals.forEach(fn => fn && fn());

// ---- attach, load, start ----
let video = fakeVideo();
let ready = 0;
const player = attachPlayer(video, { mode: "feed", volumeKey: "feedVolume", onReady: () => { ready += 1; } });
assert.strictEqual(playerFor(video), player);
assert.strictEqual(attachPlayer(video, { onEnded: () => {} }), player, "a second attach merges into the same player");
assert.strictEqual(player.options.volumeKey, "feedVolume", "merge keeps earlier options");
player.load({ path: "a.mp4" }, { start: duration => duration / 2, rate: 1.5, loop: false });
assert.strictEqual(video.volume, 0.5);
assert.strictEqual(video.muted, false);
assert.strictEqual(video.loop, false);
video.fire("loadedmetadata");
assert.strictEqual(ready, 1);
assert.strictEqual(video.currentTime, 15, "start(duration) picks the start point");
assert.strictEqual(video.playbackRate, 1.5);
assert.strictEqual(video.plays, 1);
video.fire("loadeddata");
assert.strictEqual(player.loaded, true);
context.state.audioUnlocked = false;
player.applyAudio();
assert.strictEqual(video.muted, true, "muted until the page has had a tap");
context.state.audioUnlocked = true;

// ---- a dropped connection resumes at the same second, three times ----
video.fire("play"); // the clip was playing
video.currentTime = 12.5; video.paused = true;
video.error = { code: 2 };
video.fire("error");
assert.strictEqual(video.getAttribute("src"), "/media?path=a.mp4&v=4&resume=1");
video.error = null;
video.playbackRate = 1; // what a reload does
video.fire("loadedmetadata");
assert.strictEqual(video.currentTime, 12.5);
assert.strictEqual(video.playbackRate, 1.5, "a resume keeps the clip's speed");
assert.deepStrictEqual(posts.slice(-2).map(p => p.kind), ["error", "resume"]);
for (const n of [2, 3]) {
  video.error = { code: 2 }; video.currentTime = 20;
  video.fire("error");
  assert.strictEqual(video.getAttribute("src"), `/media?path=a.mp4&v=4&resume=${n}`);
  video.fire("loadedmetadata");
}
video.error = { code: 2 };
video.fire("error");
assert.strictEqual(video.getAttribute("src"), "/media?path=a.mp4&v=4&resume=3", "a fourth drop in a row is not resumed");
// Ten clean seconds past the last resume give the next drop its full set.
video.error = null; video.currentTime = 31; video.fire("timeupdate");
video.error = { code: 2 };
video.fire("error");
assert.strictEqual(video.getAttribute("src"), "/media?path=a.mp4&v=4&resume=1");

// ---- a file that never shows a frame: one retry, then broken ----
video = fakeVideo();
let brokenItem = null;
const second = attachPlayer(video, { mode: "dangerous", onBroken: item => { brokenItem = item; } });
second.load({ path: "bad.mp4" });
video.error = { code: 4, message: "Failed to init decoder" };
video.fire("error");
assert.strictEqual(video.getAttribute("src"), "/media?path=bad.mp4&v=4&retry=1", "first failure retries");
// The retry starts the clip like the first load would have.
const playsBefore = video.plays;
video.fire("loadedmetadata");
assert.strictEqual(video.plays, playsBefore + 1, "a file that works on the retry plays");
video.fire("error");
assert.deepStrictEqual(broken, ["bad.mp4"]);
assert.deepStrictEqual(brokenItem, { path: "bad.mp4" });
assert.strictEqual(video.getAttribute("src"), null, "the broken file is released");

// A decode error after the clip has played is not condemned.
video = fakeVideo();
const third = attachPlayer(video, { mode: "feed", onBroken: () => assert.fail("must not condemn") });
third.load({ path: "late.mp4" });
video.fire("loadeddata");
video.error = { code: 3 };
video.fire("error");
assert(!broken.includes("late.mp4"));

// Without onBroken, Skip-on-screen moves on.
video = fakeVideo();
attachPlayer(video).load({ path: "bad2.mp4" });
video.error = { code: 3 };
video.fire("error"); video.fire("error");
assert.strictEqual(context.skipOnScreenCalls, 1);

// A paused clip (a Feed neighbour) that loses its connection is reloaded
// where it was but not started.
video = fakeVideo();
const neighbour = attachPlayer(video, { mode: "feed" });
neighbour.load({ path: "n.mp4" }, { autoplay: false });
video.fire("loadedmetadata");
video.fire("loadeddata");
video.currentTime = 4;
video.error = { code: 2 };
video.fire("error");
assert.strictEqual(video.getAttribute("src"), "/media?path=n.mp4&v=4&resume=1");
video.error = null;
video.fire("loadedmetadata");
assert.strictEqual(video.currentTime, 4);
assert.strictEqual(video.plays, 0, "a paused neighbour stays paused");

// ---- the freeze watchdog ----
intervals = []; posts.length = 0;
video = fakeVideo();
attachPlayer(video, { mode: "feed" }).load({ path: "f.mp4" });
video.paused = false;
video.fire("playing");
for (let i = 0; i < 10; i += 1) { video.currentTime += 1; tick(); }
assert.deepStrictEqual(posts, [], "a clip that plays is left alone");
video.currentTime = 10; tick();
tick(); tick(); tick();
assert.strictEqual(posts.at(-1).kind, "frozen");
assert.strictEqual(posts.at(-1).attempt, 1);
assert(Math.abs(video.currentTime - 10.01) < 1e-9, "first nudge is a tiny seek");
video.currentTime += 1.1; tick();
assert.strictEqual(posts.at(-1).kind, "recovered");
tick(); tick(); tick();
assert.strictEqual(posts.at(-1).attempt, 2);
tick(); tick(); tick(); tick();
assert.strictEqual(posts.at(-1).attempt, 3);
assert(intervals.every(fn => fn === null), "watchdog stops after giving up");
video.fire("loadstart"); video.fire("playing");
tick(); tick(); tick(); tick();
assert.strictEqual(posts.at(-1).attempt, 1, "loadstart resets the nudge count");

// ---- release ----
player.release();
assert.strictEqual(player.item, null);

console.log("player: all checks passed");
