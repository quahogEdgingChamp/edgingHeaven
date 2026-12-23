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

## Design direction · chosen 2026-12-03
- Direction: Material 3 for phones (tonal surfaces, 48 px targets, bottom navigation bar on browse pages, bottom sheets); IBM Carbon density for list pages (40-48 px rows, 14 px text, icon + label + colour status); Apple HIG / YouTube conventions for video (controls over a scrim, seek on release, double-tap ±10 s, resume without asking).
  m3.material.io (JS-rendered: numbers partly unverified), carbondesignsystem.com/llms.txt, developer.apple.com/design/human-interface-guidelines/playing-video.md, 9to5google.com 2025-10-14 (YouTube player) · checked 2026-12-03
- Closest shipped reference: Immich web (dark #0A0A0A / surface #212121 / text #E5E7EB, pale accent, tonal depth, 8 px radii), github.com/immich-app/immich web/src/app.css · checked 2026-12-03. Kept this app's own three palettes (Tidal, Velvet, Fern) rather than copying.
- Tokens added (static/styles.css): --fs-label 12, --fs-label-lg 13, --fs-body 14, --fs-body-lg 15 (phone body), --fs-title 16, --fs-title-lg 20, --fs-headline 24, --fs-display 28 px; --dur-short 150 ms, --dur-medium 250 ms, --ease-standard cubic-bezier(.2,0,0,1). Radii unchanged (8/12/16/22/full).
- Contrast: text, muted, faint and accent on bg/surface/surface-2/surface-3 are all ≥ 4.5:1 in all three themes (computed from the tokens).
- Light theme (Fern) keeps card outlines: its surface vs bg is ~1.06:1, too faint for tone alone.

## The look · as of 2026-12-23, liked by the owner after a preview
- Rejected the same day by the owner: a black, all-capitals, flat-colour look (too harsh), then a soft grey-green one with rounded type and lists of icon rows (generic). Recolouring the same page of icons, cards and pills is not a new design.
- Direction: the pictures are the interface. One loved photo fills the top of the overview and tints the page; shelves of covers in four shapes; the mode picker wears the same covers; decks fill the screen with a blurred glow of the picture instead of black bars. Neutral greys, colour only from the media, for deleting and for Love. No icons or descriptions on the overview.
- Main reference: art to the edges, cover shelves and a floating tab bar on neutral grey, for a media library.
  https://watch.plex.tv/ · viewed 2026-12-23 at 412 px
- Pictures first with quiet neutral type; artwork carries the first screen.
  https://www.cosmos.so/discover , https://tv.apple.com/ · viewed 2026-12-23 at 412 px
- Font: Hanken Grotesk (OFL, `design/HankenGrotesk-OFL.txt`). `design/build-font.py` packs it into `static/js/00-font.js`, as the server only serves styles.css and /js/. Styles: the last section of `static/styles.css`. Behaviour: `static/js/50-home.js`.
- Text on the big photo, measured on the pixels of 21 photos in 3 themes: at least 5.9:1.
- Do not animate opacity on `.mode-panel`: it makes a stacking context and the control sheets end up under their own backdrop.

## Viewfinder look, preview behind ?look=finder · as of 2026-12-23, rejected by the owner, to be removed
- Asked for the same day the picture-first look went live: "the design is trash". What was wrong: the overview was a streaming clone (3,000 px of shelves), modes wore pictures that said nothing about them, three ways to pick a mode, black pages before a timed mode starts.
- Direction: a camera's screen. One picture in the shape of the mode, a strip for the mode, one big Start, words instead of icons beside it.
- Camera apps were criticised for hiding modes behind a swipe and for swipes going the unexpected way, hence groups always in view, only the strip changes mode, and names can be tapped.
  https://www.macrumors.com/guide/ios-26-camera-app/ (2025-07-14), https://www.macworld.com/article/2869044/ios-26-beta-5-fixes-one-of-the-most-annoying-camera-app-changes.html (2025-08-05) · checked 2026-12-23
- A row should reach its last item in 3-4 swipes, otherwise offer a list: one group per strip, plus All modes.
  https://www.nngroup.com/articles/mobile-carousels/ (2018-08) · checked 2026-12-23
- Colour from a picture: take only the hue, fix the lightness per role, drop near-grey pictures to a neutral, use less of dark yellow-green. Material does the same scoring and the olive fix.
  https://raw.githubusercontent.com/material-foundation/material-color-utilities/main/typescript/score/score.ts · checked 2026-12-23
  Counting skin hues (25-85) at half weight is our own guess, `unverified` on the real library.
- Text contrast over 24 hues, 3 themes: at least 4.5:1 (`tests/browser_finder.py`), also on the start screen over a pure white picture.

## Firefox for Android 158-161 · effects and gestures
- `backdrop-filter` over scrolling pages is slow (open), and a video can shift under it (unconfirmed). The viewfinder look has none; the live look still has it on the decks.
  bugzilla 1732817, 2087749 · checked 2026-12-23
- `navigator.vibrate` returns true but does nothing since 79, so no vibration in this app is felt there.
  browser-compat-data api/Navigator.json, bugzilla 1653318 · checked 2026-12-23
- `scrollsnapchange` is missing; the strip compares name centres on `scroll`.
  browser-compat-data api/Element.json, bugzilla 1998566 · checked 2026-12-23
- With the address bar on top, `env(safe-area-inset-bottom)` can be counted twice (open, unconfirmed): the strip caps it at 12 px.
  bugzilla 2057232 · checked 2026-12-23

## Layout on a PC · as of 2026-12-23
- Do not stretch the phone layout: spread-out content is harder to scan.
  https://www.nngroup.com/articles/content-dispersion/ (2023-10-13) · checked 2026-12-23
- Show shortcuts next to the action, quieter than its label.
  https://www.nngroup.com/articles/ui-accelerators/ (2024-10-18) · checked 2026-12-23
- Settings: one column up to about 1000 px, control on the right. Side navigation stays open from 1008 px.
  https://learn.microsoft.com/en-us/windows/apps/design/app-settings/guidelines-for-app-settings (2026-12-16), https://learn.microsoft.com/en-us/windows/apps/design/controls/navigationview (2026-10-02) · checked 2026-12-23
- Targets at least 24 px.
  https://www.w3.org/WAI/WCAG22/Understanding/target-size-minimum.html (2026-11-16) · checked 2026-12-23
- Owner's verdict on five concept-heavy templates (colour tiles, big words, social feed, photo album, landscape): all rejected, wants "a bit simpler but still pretty".

## Next look: Soft dark, second round · as of 2026-12-23, design only, waiting for the owner's yes
- Colours liked by the owner: ground #1c1c21, pressable #292930, chosen #3a3a43, text #f3f2f5, quiet text #a9a8b3, pink #f3b9c2 on #3b1820. Font Figtree. The first layout of it was called "slop" (category tiles, boxes in boxes, one layout for every mode).
- Rules: all 30 modes by name on the start screen and in a switcher that opens from every mode; picture on top, what the mode is doing, buttons, then mode name / undo / options at the very bottom, in the same place everywhere; pink only for the main action; red #d4383f only for deleting, never next to a harmless button; one button in Grid, Junk and Look-alikes that says what it will do ("Delete 2, keep 4").
- Options: a short sheet with a Close button, picture still visible, Back closes it, no sheet on a sheet. Bottom sheets do not improve reach by themselves.
  https://www.nngroup.com/articles/bottom-sheet/ (2023-06-11) · checked 2026-12-23
- Keep consequential buttons away from harmless ones and mark them in more than one way.
  https://www.nngroup.com/articles/proximity-consequential-options/ (2021-02-14) · checked 2026-12-23
- Android's back gesture is a swipe in from the left or right edge, so every swipe also needs a button.
  https://developer.android.com/guide/navigation/gesturenav (no date shown) · checked 2026-12-23
- `unverified`: that a fixed order is faster than a self-sorting menu (the 2004 study could not be opened); the order is fixed anyway, with the last used modes on top.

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
