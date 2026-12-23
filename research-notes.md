# Research notes

Findings that held up, for any agent working on this repo. Versions are what
the user actually runs (no lockfile: Firefox for Android on a Pixel 9a,
Python 3.14 stdlib server behind `tailscale serve`).

## Firefox for Android 158–161 · <video src> playback (no MSE)
- A 206 shorter than an open-ended `bytes=N-` request is accepted by design; Gecko re-requests from where it stopped (ChannelMediaResource::OnStopRequest "reopen on error").
  bugzilla 1418430 (fixed FF59), 1765025 (fixed FF127), searchfox mozilla-central ChannelMediaResource.cpp · checked 2026-12-03
- Always send the total in Content-Range (`bytes a-b/total`); since FF127 Gecko takes the length from it, not from Content-Length.
  bugzilla 1765025 · checked 2026-12-03
- If that re-request fails, the element reports MEDIA_ERR_NETWORK (code 2) and does not retry by itself, so the page must reload it. No retry cap found in the source. The "no retry" part is unverified; playback.jsonl matches it (294 of 395 entries).
  searchfox ChannelMediaResource.cpp, bugzilla 2057304 · checked 2026-12-03
- "Encrypted content not supported outside of MSE" is raised for MP4s carrying a `pssh` box even when every track is plain avc1/mp4a. The server now renames it to `free` in the served moov. Unverified that this makes them play: confirm on the phone after the service restart.
  local scan of 18 such files · checked 2026-12-03
- MPEG-TS bytes in a `.mp4` file → "Failed to init decoder" (code 4). Browsers cannot play raw TS in <video>; the only fix is remuxing (ffmpeg `-c copy`).
  local scan (10 files) · checked 2026-12-03
- HEVC (hvc1) files play on the user's phone: 81 in the library, none in the error log.
  playback.jsonl · checked 2026-12-03

## Design direction · chosen 2026-12-23 (replaces the Material 3 one of 2026-12-03)
- Direction: a late-night channel list. Black, warm white, square edges, hairlines instead of cards, very condensed capitals, one flat colour per group of modes, media edge to edge. Primary reference: https://www.nts.live/ (live, viewed 2026-12-23).
- Borrowed: a whole page flooded in red, for the Dangerous modes only, from https://www.huxleysaga.com/; square edges and one accent per context from https://a24films.com/ (both live, viewed 2026-12-23). Nothing copied but the idea: no logos, no assets.
- Type: one variable font, Archivo (wdth 62-125, wght 100-900), self-hosted in static/fonts under the SIL OFL 1.1. Titles are width 62, weight 800, capitals; reading text is width 100. Names of files, folders and models are never put in capitals.
- Radii are 0 (tokens kept, so one place decides). Round only: spinner, status dots, model avatars, the round buttons over a Mix story.
- The stored theme values are still dark / velvet / light; only their labels changed (After hours, Red room, Daylight).
- Red means "this deletes": in the Dangerous modes the page is red and the controls stay white, so Delete is the only solid red button.
- Contrast: text, muted, faint, danger, hold, love and warn are >= 4.5:1 on every surface in all three themes and on the red page (computed from the tokens); axe-core WCAG A/AA clean in tests/browser_design.py.
- CSS capitals change `innerText`: tests read `textContent` for button and cue wording.

## Firefox for Android 162 · what a page can use
- `navigator.vibrate` returns true and does nothing since v79, so a cue has to be visible, never a buzz.
  MDN browser-compat-data 8.1.14 (2026-12-17) · checked 2026-12-23
- Available: view transitions (144), Screen Wake Lock (126), color-mix (113), @property (128), scroll-driven animations (159), container queries (110). Not available: `-webkit-touch-callout`, the theme-color meta tag, `corner-shape`.
  MDN browser-compat-data 8.1.14 (2026-12-17) · checked 2026-12-23

## Mix feed (photos + clips as posts) · Firefox for Android 158–161
- Muted autoplay is now and then refused with NotAllowedError (open, unconfirmed): always `.play().catch()` and retry once a moment later. 47-mix.js retries after 600 ms. Unverified on the phone.
  bugzilla 1897707 (filed FF126) · checked 2026-12-12
- A horizontal `scroll-snap-type: x mandatory` track inside a vertical scroller: no definitive Android bug found, but related open ones exist (1743216, 1917945). `overscroll-behavior-x: contain` on the track; test sideways swipes on the phone.
  bugzilla 1743216, 1917945 · checked 2026-12-12
- `content-visibility: auto` + `contain-intrinsic-size: auto <guess>` is Baseline 2024; `scrollend` is Baseline Dec 2025 (feature-detect anyway).
  MDN content-visibility, scrollend_event · checked 2026-12-12
- Instagram's feed box runs 4:5 tall to 1.91:1 wide; a 3:4 feed ratio (2025) is claimed only by marketing blogs, unverified. Mix clamps to 4:5..1.91 and letterboxes, never crops.
  buffer.com/library/instagram-image-size · checked 2026-12-12
- Picking photo vs clip per post by coin flip gave six photo posts in a row on an "even" mix in a test run; a credit counter with ±0.15 jitter spreads them.
  local test (tests/browser_mix.py) · checked 2026-12-12

## Dangerous, one file at stake (49-stakes.js) · as of 2026-12-23
- An uncertain reward motivates more than a certain one of the same size, so Fuse hides its length and Verdict ends on real odds.
  Shen, Fishbach, Hsee 2015, https://www.chicagobooth.edu/review/uncertainty-can-improve-motivation · checked 2026-12-23
- The "near miss" effect of slot machines did not replicate, so nothing here stages one: every limit and odd shown is the one used.
  https://www.ualberta.ca/en/folio/2019/09/near-misses-on-slot-machines-may-not-encourage-continued-gambling-study.html (2019-09-24) · checked 2026-12-23
- Start-stop works with rests of about 30 seconds, hence the 20-25 s rests and the 90 s Grip allowance.
  https://www.healthline.com/health/healthy-sex/edging-orgasm-control (updated 2026-10-13) · checked 2026-12-23
- No source found that putting a file at stake adds excitement: `unverified`, a design guess, which is why every length and odd can be changed and losing can be a bluff.
- Holding on a phone: a transparent button over the picture with `touch-action: none`, `setPointerCapture` and a cancelled `contextmenu`; `pointercancel` counts as letting go, never as losing. Firefox also needs `preventDefault` on Space `keyup`, or it adds a click. Hold on a real Pixel 9a: `unverified`.
