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

## Firefox 162 · touch, Back, keyboard, vibration
- A range input sends `input` but no `change` when the touch ends where it began, is cancelled, or the input is disabled or hidden under the finger (the next clip loading). Never end a drag on `change` alone: follow the pointer id (`hold` in 05-player.js).
  own test, Playwright Firefox 162.0.1, trusted touches · checked 2026-12-27
- The mousedown and click made from a tap are aimed after the touch, so they land on controls that have only just come back. `dropWakingClick` in 03-shell.js drops them.
  own test, Firefox 162.0.1 · checked 2026-12-27
- Back skips history entries of pages nobody has tapped (`browser.navigation.requireUserInteraction`, on by default): add an entry only after a tap or a key (51-back.js).
  github.com/mozilla-firefox/firefox main: StaticPrefList.yaml, ChildSHistory.cpp · checked 2026-12-27
- `navigator.vibrate` is gone: it hangs on `dom.vibrator.enabled`, off by default, and nothing turns it on for Android. MDN's compatibility data still lists it there as "returns true, does nothing".
  same repo: Navigator.webidl, StaticPrefList.yaml, geckoview-prefs.js · checked 2026-12-27
- The on-screen keyboard lies over the page and does not shrink it (`dom.interactive_widget_default_resizes_visual`, on). `interactive-widget=resizes-content` in the viewport tag would shrink it. Not set: sideways it would leave almost no page, and a 360x640 phone would count as "landscape" and go full screen while typing. Fields in bottom sheets on the real phone: `unverified`.
  same repo: StaticPrefList.yaml, ViewportMetaData.cpp; developer.mozilla.org, meta viewport · checked 2026-12-27
- Full screen: add a new control as a row (`--act-row`, `--bar-row` in styles.css), never at a fixed distance from the bottom. Fixed distances are how names came to lie on the video bar.

## Design direction · chosen 2026-12-03
- Direction: Material 3 for phones (tonal surfaces, 48 px targets, bottom navigation bar on browse pages, bottom sheets); IBM Carbon density for list pages (40-48 px rows, 14 px text, icon + label + colour status); Apple HIG / YouTube conventions for video (controls over a scrim, seek on release, double-tap ±10 s, resume without asking).
  m3.material.io (JS-rendered: numbers partly unverified), carbondesignsystem.com/llms.txt, developer.apple.com/design/human-interface-guidelines/playing-video.md, 9to5google.com 2025-10-14 (YouTube player) · checked 2026-12-03
- Closest shipped reference: Immich web (dark #0A0A0A / surface #212121 / text #E5E7EB, pale accent, tonal depth, 8 px radii), github.com/immich-app/immich web/src/app.css · checked 2026-12-03. Kept this app's own three palettes (Tidal, Velvet, Fern) rather than copying.
- Tokens added (static/styles.css): --fs-label 12, --fs-label-lg 13, --fs-body 14, --fs-body-lg 15 (phone body), --fs-title 16, --fs-title-lg 20, --fs-headline 24, --fs-display 28 px; --dur-short 150 ms, --dur-medium 250 ms, --ease-standard cubic-bezier(.2,0,0,1). Radii unchanged (8/12/16/22/full).
- Contrast: text, muted, faint and accent on bg/surface/surface-2/surface-3 are all ≥ 4.5:1 in all three themes (computed from the tokens).
- Light theme (Fern) keeps card outlines: its surface vs bg is ~1.06:1, too faint for tone alone.

## The look: Soft dark, live since 2026-12-23
- Chosen by the owner from templates of every mode, phone and PC. Rejected the same day: black with capitals (too harsh), soft grey-green with icon rows, picture shelves like a streaming service, a camera viewfinder, five concept looks (tiles, words, social, album, dusk). Recolouring the same page is not a new design; "a bit simpler but still pretty".
- Colours: ground #1c1c21, pressable #292930, chosen #3a3a43, text #f3f2f5, quiet text #b0afba, pink #f3b9c2 on #3b1820, delete #d4383f. Font Figtree (OFL, `design/Figtree-OFL.txt`; `design/build-font.py` packs it into `static/js/00-font.js`, as the server only serves styles.css and /js/).
- Rules: every mode by name on the start screen and in one switcher; picture on top, what the mode is doing, its buttons, then mode name / undo / full screen / options at the very bottom, always in the same place; pink only for the main action; red fill only for deleting, with a gap next to it; one button that says what it will do ("Delete 2, keep 4"). The start of a timed mode shows a picture, not a black page.
- Structure: `static/js/46-layout.js` (header, mode list, action rows, climb curve, options panel), `static/js/50-home.js` (start screen, covers, glow). Styles: the last section of `static/styles.css`.
- Do not animate opacity on `.mode-panel`: it makes a stacking context and the control sheets end up under their own backdrop.
- CSS columns need a box without a fixed height: on the scrolling page itself the last columns end up off screen to the right.
- Options: a short sheet with a Close button, picture still visible, Back closes it, no sheet on a sheet.
  https://www.nngroup.com/articles/bottom-sheet/ (2023-06-11) · checked 2026-12-23
- Keep consequential buttons away from harmless ones and mark them in more than one way. This is why the phone has two rows and not one.
  https://www.nngroup.com/articles/proximity-consequential-options/ (2021-02-14) · checked 2026-12-23
- Android's back gesture is a swipe in from the left or right edge, so every swipe also needs a button.
  https://developer.android.com/guide/navigation/gesturenav (no date shown) · checked 2026-12-23

## Pixel 9a, Firefox for Android · height of a page · as of 2026-12-23
- About 412 x 783 CSS px with the address bar showing, 847 without it (installed), 923 full screen. Calculated from the bar sizes, `unverified` on the phone. A page that does not scroll never hides the address bar. Design for 750 px, and it must survive 360 x 640.
- Under the picture: two rows of 44 px with 8 px gaps, about 108 px in the decks, up to 130 px where a goal line is shown (`tests/browser_design.py`, part 11). What a mode says lies on the picture over a gradient.
- `env(safe-area-inset-bottom)` can be wrong with the address bar (open, unconfirmed), so it is capped at 12 px (`--safe-b`).
  bugzilla 2057232, 2073972 · checked 2026-12-23
- Targets: at least 24 px by WCAG, 48 dp by Android's advice.
  https://www.w3.org/WAI/WCAG22/Understanding/target-size-minimum.html (2026-11-16) · checked 2026-12-23

## Firefox for Android 158-161 · effects and gestures
- `backdrop-filter` over scrolling pages is slow (open), and a video can shift under it (unconfirmed). The deck buttons and floating tools have none since 2026-12-23.
  bugzilla 1732817, 2087749 · checked 2026-12-23
- `navigator.vibrate` returns true but does nothing since 79, so no vibration in this app is felt there.
  browser-compat-data api/Navigator.json, bugzilla 1653318 · checked 2026-12-23

## Layout on a PC · as of 2026-12-23
- Do not stretch the phone layout: spread-out content is harder to scan.
  https://www.nngroup.com/articles/content-dispersion/ (2023-10-13) · checked 2026-12-23
- Show shortcuts next to the action, quieter than its label.
  https://www.nngroup.com/articles/ui-accelerators/ (2024-10-18) · checked 2026-12-23
- Settings: one column up to about 1000 px, control on the right. Side navigation stays open from 1008 px.
  https://learn.microsoft.com/en-us/windows/apps/design/app-settings/guidelines-for-app-settings (2026-12-16), https://learn.microsoft.com/en-us/windows/apps/design/controls/navigationview (2026-10-02) · checked 2026-12-23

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

## Picture quality of downloads (simp) · as of 2026-12-27
- Where small pictures came from, measured on 51,159 pictures: previews out of Telegram exports and 4K Stogram folders kept as photos of their own (1,474), thumbnails uploaded next to the full picture in Bunkr albums (411), Twitter links without `name=orig` (26). GoonBox gives what was uploaded: 8 of 8 samples were byte for byte the host's original.
- Twitter: `pbs.twimg.com/media/<id>.jpg` is at most 1200 px; `?name=orig` is the upload. Originals are .jpg or .png: `.webp?name=orig` and the wrong one of the two answer 404. 25 of 26 were bigger (1200x882 -> 4032x2962). gallery-dl asks for `orig` first too.
  live test 2026-12-27; github.com/mikf/gallery-dl gallery_dl/extractor/twitter.py (changed 2026-04-04) · checked 2026-12-27
- Telegram exports put `<file>_thumb.jpg` next to a file (`video_1@....mp4_thumb.jpg`); photos get `photo_1@..._thumb.jpg` (seen in the library, not in the docs). When the export left a big file out, only the preview is there. Telegram's own photos are at most 1280 px.
  https://core.telegram.org/import-export (undated) · checked 2026-12-27
- 4K Stogram keeps previews in `<account>/.thumb.stogram/`, same names as in `<account>/` and its subfolders (1,131 of 1,131 in one archive's listing). No documentation found.
- The pairing rules in simp's `unpack_worker.small_copies` were right for 1,247 of 1,247 photo pairs in the library (compared as shrunken grey pictures: difference at most 4.5 of 255; two different photos differ by 30 or more).
- `i0.wp.com/<site>/<path>` refuses us (403) while the site itself answers; GoonBox pages keep their id under every old domain (`jpg5.su/img/<name>.<id>` -> `goonbox.cr/img/<id>`).
  installed cyberdrop-dl 10.10.0, crawlers/goonbox.py, pixhost.py, imgbox.py; live test · checked 2026-12-27
- Not to be had: pixl.li (a Cloudflare bot check: not to be got around), ImgBB links posted as the 640 px copy without a viewer page, SimpCity's own attachments for now ("This attachment cannot be shown at this time. Please try back later.").

## cyberdrop-dl-patched 10.10.0 · installed for simp (scrprsimp/.venv) · as of 2026-12-30
- It exits 0 however many files it failed on, and never asks again after a 503. Failures are only in its CSV lists (`download_errors.csv`, `scrape_errors.csv`, `unsupported_urls.csv`), started afresh on every run.
  installed source; live runs · checked 2026-12-30
- Bunkr signs every download at an address that is built in, and moved it at the end of December 2026: every file answered 403. Bunkr's own file pages name the current one (`var signUrl`). Fixed upstream on 2026-12-29, not in a release yet (newest: 10.18.0 of 2026-12-07). simp's launcher (`simp/launch/`) does the same until then: 156 of 156 refused files came.
  github.com/Cyberdrop-DL/cyberdrop-dl issue 2248, commit a7871d9bf (2026-12-29); live test · checked 2026-12-30
- TurboVid answers 503 to many requests in a row. 60 videos refused earlier, headers only: 46 answered at full speed, the other 14 with 2 at a time and 1-3 s pauses. Its download addresses run out while they wait (410): asking again gives a new one.
  live test · checked 2026-12-30
- Filester (.sh, .si, .me, .gg) is supported. In 81 saved thread pages it was the only file host simp dropped; the other sites were profiles.
  installed source; two archives with 657 files downloaded · checked 2026-12-30
- Pictures on Bunkr's old servers (`i8.bunkr.ru/<name>`) open as `bunkr.cr/f/<name>` (19 of 23); old videos (`cdnN.bunkr.ru`) are gone (0 of 34).
  live test · checked 2026-12-30
