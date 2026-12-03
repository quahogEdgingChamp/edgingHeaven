// Resume-after-network-error in 21-ui.js, in Node with no browser: a fake
// video element that records loads, seeks and plays.
//
//   node tests/network_resume_check.js
"use strict";
const assert = require("assert");
const fs = require("fs");
const path = require("path");
const vm = require("vm");

const source = fs.readFileSync(path.join(__dirname, "..", "static", "js", "21-ui.js"), "utf8");
const start = source.indexOf("const RESUME_LIMIT");
const end = source.indexOf("/* ---- frozen clips");
assert(start > 0 && end > start, "resume section not found");

const reports = [];
const context = vm.createContext({
  Number, Math,
  reportPlayback: (media, kind, extra) => reports.push({ kind, ...extra }),
});
vm.runInContext(source.slice(start, end), context);
const resumeVideo = context.resumeVideo;

function fakeVideo(src) {
  const listeners = {};
  const video = {
    tagName: "VIDEO", paused: false, autoplay: false, currentTime: 0, duration: 120,
    error: null, loads: 0, plays: 0, attrs: { src },
    getAttribute: name => video.attrs[name] ?? null,
    setAttribute: (name, value) => { video.attrs[name] = value; },
    load() { video.loads += 1; video.currentTime = 0; },
    play() { video.plays += 1; video.paused = false; return Promise.resolve(); },
    addEventListener(type, fn) { (listeners[type] ||= []).push(fn); },
    fire(type) { const list = listeners[type] || []; listeners[type] = []; list.forEach(fn => fn()); },
  };
  return video;
}

// A network error mid-clip reloads under a new URL and seeks back.
let video = fakeVideo("/media?path=a.mp4&v=4");
let record = {};
video.currentTime = 42.5;
video.paused = true; // Firefox may report paused after the error
video.error = { code: 2 };
assert.strictEqual(resumeVideo(video, record), true);
assert.strictEqual(video.getAttribute("src"), "/media?path=a.mp4&v=4&resume=1");
assert.strictEqual(video.loads, 1);
video.fire("loadedmetadata");
assert.strictEqual(video.currentTime, 42.5);
assert.strictEqual(video.plays, 1);
assert.deepStrictEqual(reports.at(-1), { kind: "resume", attempt: 1 });

// The URL does not grow: attempt 2 replaces the resume marker.
video.currentTime = 50;
assert.strictEqual(resumeVideo(video, record), true);
assert.strictEqual(video.getAttribute("src"), "/media?path=a.mp4&v=4&resume=2");
video.fire("loadedmetadata");
assert.strictEqual(video.currentTime, 50);

// Third works, fourth in a row gives up (the overlay takes over).
assert.strictEqual(resumeVideo(video, record), true);
assert.strictEqual(resumeVideo(video, record), false);

// Decode and unsupported errors are not network drops.
video = fakeVideo("/media?path=b.mp4&v=4");
record = {};
video.error = { code: 3 };
assert.strictEqual(resumeVideo(video, record), false);
video.error = { code: 4 };
assert.strictEqual(resumeVideo(video, record), false);
// ...but Retry forces a resume whatever the error was.
video.currentTime = 7;
assert.strictEqual(resumeVideo(video, record, { force: true }), true);

// A new clip on the same element starts a fresh count.
video = fakeVideo("/media?path=c.mp4&v=4");
record = { resumeBase: "/media?path=a.mp4&v=4", resumes: 3 };
video.error = { code: 2 };
assert.strictEqual(resumeVideo(video, record), true);
assert.strictEqual(record.resumes, 1);

// If the element moved on to another clip before metadata, no stale seek.
video = fakeVideo("/media?path=d.mp4&v=4");
record = {};
video.error = { code: 2 };
video.currentTime = 30;
resumeVideo(video, record);
video.setAttribute("src", "/media?path=e.mp4&v=4");
video.fire("loadedmetadata");
assert.strictEqual(video.currentTime, 0);
assert.strictEqual(video.plays, 0);

// Images are left to their own handlers.
assert.strictEqual(resumeVideo({ tagName: "IMG", getAttribute: () => "x" }, {}), false);

console.log("network resume: all checks passed");
