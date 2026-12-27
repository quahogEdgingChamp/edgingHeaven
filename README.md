# Edging Heaven

Small self-hosted media browser for a local folder of photos and videos. It runs as a Python server on your computer, opens in any browser, and can also be opened from your phone on the same network.

## Features

- Thirty modes, in the same five groups on the start screen, in the header and in the mode list:
  - **Sort & rate:** `Photo deck`, `Video deck`, `Feed`, `Mix`, `Rediscover`
  - **Dangerous** (red everywhere): `Grip`, `Fuse` and `Verdict` to play with one
    file at stake; `Swipe`, `Survivor`, `Grid`, `Junk`, `Look-alikes`, `Folders` to
    clean up
  - **Sit back:** `Escalation` (which now includes the old Stream mode), `Session`,
    `Beat`, `Red light`, `Dice`, `Mosaic`
  - **Your best:** `Ladder`, `Spotlight`, `Highlights`
  - **Your library:** `Gallery`, `Collection`, `Duel`, and the `Bookmarks`, `Downloads`, `Storage` and `Library health` pages
- Two levels of keep: **Keep** and **Love** (swipe up, `↑` or `L`). Love counts
  as kept everywhere; `Show` gains a `Loved` option in every mode
- **Smart order** (Options → Order: `Shuffled` / `Smart`, off by default) in
  Photo deck, Video deck, Feed, Mix, Rediscover, Escalation, Session, Mosaic, Beat,
  Red light, Dice and Spotlight. See "Smart order" below
- **Marked moments:** press `B` (or **Mark**) at the start and end of a moment
  in a clip. Highlights plays only those; Escalation, Session, Mosaic and the
  timed modes start clips at them
- **Session history** in Collection (every Session / Beat / Red light / Dice /
  Ladder / Spotlight run of a minute or more), and a **page per model**
  (top-level folder) with its best files and one-tap Spotlight / Ladder / Duel
- **Privacy:** an optional server-enforced **PIN lock** and a plain tab title
- **Bookmarks** is where you choose what to download, per model and from where,
  in three tabs: **Bookmarks** (every SimpCity bookmark with three pictures, your
  own photos for models you already have; Download / New posts, Settings, Twitter),
  **Per model** (Settings per model, Twitter / X accounts, known threads with New
  posts and Check all) and **Add & login** (paste thread links, pull pages of your
  bookmark list, the SimpCity login). **New posts** is also on a model page.
- **Downloads** only reports: what is downloading (live output, progress, Cancel),
  what arrived, what waits for space or for last, failures (Retry) and every job.
  The server runs [simp](scrprsimp/README.md) (in `scrprsimp/`) one job at a time
  and adds new files as they land.
  `.zip` / `.rar` / `.7z` archives from file hosts are unpacked in a sandbox and
  only their photos and videos kept (see "Archives" in the simp README)
- **Twitter / X per model:** give a model its account (Bookmarks → Per model →
  Twitter / X, **Twitter** on its bookmark, or **Twitter / X** on its model page) and choose photos and videos, only photos
  or only videos, at most N new files, reposts or not. **Twitter posts** downloads
  what is new into the model's `Twitter` folder; deleted files stay deleted. No
  login: simp reads the public FxTwitter API (see "Twitter / X accounts" in the
  simp README)
- **Toy sync** through Intiface Central (Buttplug protocol) — the running mode
  drives the intensity; holds and stops turn it off
- Crossfades between pictures in Escalation, Session and the timed modes
- A control center per mode (**Options**, or `A`), with two tabs:
  - **Tune** — a plain-English readback of what the mode will do, preset cards
    where several knobs interact, sliders with a filled track, one sound switch,
    and a sticky footer with the mode's main action and `Defaults`
  - **Folders** — the library as a tree: tick a group to take everything under
    it, `Only` to narrow to one branch, `All` / `None` / `Invert`, sort A–Z or by
    file count, search, a live "N of M folders · X files" meter, **saved sets**
    (name a selection once, apply it in any mode with one tap) and
    `Use this selection in every mode`
  - On a phone it is a bottom sheet you can drag down to close; on a wide
    screen (1280px+) it docks beside the stage so changes are visible live and
    the keyboard keeps working
- `Show: All / Unrated / Liked / Loved` in every mode, so Escalation, Mosaic, Session,
  Feed, Duel, Rediscover and the timed modes can play only what you kept. The `Play
  what you kept` shortcuts in Collection set this up in one tap
- Phones held sideways, and Focus mode, go full screen: the stage fills the
  display, tools float over it and fade after a few idle seconds (the tap that
  brings them back does nothing else). Words, video bar and buttons are rows of
  one layout, so nothing lies on anything. Focus also requests real browser
  fullscreen where allowed (not iOS)
- On a phone, Back closes what is open (options, mode list, preview, story, a
  model's page), then goes to the start screen, and only there leaves the site
- The screen stays awake in the lean-back modes (Screen Wake Lock, HTTPS only)
- Ratings feel instant: the card flies off the way you swiped and the save
  happens behind it; a failed save brings the card back and says so. Phones
  that support it give a short vibration
- Gallery video tiles show a still frame. There is no ffmpeg on the server, so
  the browser grabs one frame (two at a time, only for tiles on screen) and the
  server keeps it; every later visit, on any device, just loads a small JPEG
- The start screen is where you left off, the three modes before that, and every
  mode by name. Covers are small stills made in the browser and kept on the server
  like the video stills, the same all day. A blurred glow of the picture fills what
  would be black bars
- Three themes: `Dark` (soft grey, pink for the main action, the default), `Velvet`
  (warm black, rose), `Light`. Solid red is only for deleting
- Folder-balanced shuffling (`Settings → Shuffle`), undo in every deck,
  unreadable files skipped automatically, loading states with Retry/Skip. A
  file counts as unreadable only while the server can be reached, so a lost
  connection hides nothing
- One video player for every mode (`static/js/05-player.js`): a dropped
  connection carries on from the same second (up to three times in a row,
  then Retry/Skip; Retry also resumes), a file that never shows a frame gets
  one retry before it is skipped as unreadable, a frozen clip is nudged twice,
  and every problem is logged to `playback.jsonl`. Where a clip has a
  control bar (Video deck, Swipe, the preview in Gallery and in Dangerous),
  double-tap the left or right third to jump 10 s back or ahead. The seek bar
  moves the clip when you let go, and follows the clip again however the touch
  ended
- One layout for every mode: the picture, what the mode is doing, its buttons,
  then a bottom row with the mode's name (tap it for all modes), undo, full
  screen and options. On a PC the five groups are in the header and the options
  stay open beside the picture (`A` closes and opens them)
- Installable (`Add to Home Screen`) with a web manifest
- Only the active mode holds media; leaving a mode releases every clip
- JSON-backed persistence for ratings, duel rankings, settings, saved folder
  sets and seen times; LAN/Tailscale-friendly range requests and a virtual
  fast-start MP4 layout (originals unchanged)
- No build step and no external Python packages (simp, the optional downloader,
  keeps its packages in its own venv, `scrprsimp/.venv`, and runs as a separate process)

## Smart order

Every mode that deals or picks files can do it **Shuffled** (the folder-balanced
shuffle) or **Smart**. The code is `static/js/41-signals.js` (what it learns
from) and `static/js/42-smart.js` (how it picks).

- **Score per file.** Love +2, Keep +1, Pass −2; never seen +0.8, or up to
  +0.8 as it goes unseen for weeks; marked moments +0.6; duel strength; clips
  you watch through up, files you skip within 2.5 s down; photos you linger on
  up. A file is picked with odds proportional to e^score, so favourites come
  up more often but nothing is certain or ruled out.
- **Folder first, by Thompson sampling.** Each folder has a Beta(keeps, passes)
  belief about how often you keep from it. Each pick draws one guess per folder
  and the highest wins. Folders you keep from usually win, and folders you have
  barely rated still win now and then, which is how they get a chance.
- **1 in 5 picks stays random** ("wildcard"), and a folder sits out after two
  turns in a row, so the order cannot close in on itself.
- **More like this.** Love a file in a deck, Feed or Rediscover and up to three
  similar ones come up next: same folder, same day, or a close fingerprint from
  Look-alikes. Near-copies (6 bits or fewer apart) are skipped. In Feed they
  arrive a few clips later, because the next dozen clips are already on the page.
- **Rediscover revisits.** In smart order a kept file is due again a week after
  you last saw or rated it. Keeping it again in Rediscover pushes the next visit
  further out (7, 17, 44, 109 days…), a skip asks again tomorrow, and a pass takes
  it off the schedule. The deal takes one card in turn from each of three lanes:
  due revisits, never seen, and longest unseen.
- **Ladder → Rank by → Every duel** refits the ranking from every duel at once
  (Bradley-Terry), so pick order does not matter and two lucky wins cannot
  top it. Only duels made since this was added are in that history.
- **Why.** The decks, Feed and Rediscover show why each file came up, e.g.
  `never seen · from a folder you keep`.

What it learns from is stored next to `state.json`: `watch.json` (per file:
views, quick skips, clips watched through, seconds on screen, and the revisit
schedule) and `duels.json` (every duel as winner, loser, time; the newest
20,000). An older server without these hides the Order switches.

## Supported Media

- Images: `.jpg`, `.jpeg`, `.png`, `.gif`, `.webp`, `.bmp`, `.avif`
- Videos: `.mp4`, `.webm`, `.mov`, `.m4v`, `.avi`, `.mkv`

## Run It

1. Put your media anywhere convenient, including an external drive.
2. Start the server:

```bash
python3 server.py
```

3. Open the printed local URL in a browser on the same computer.
4. Choose your media folder in the setup screen, unless you already passed `--media-dir`.
5. To open it from your phone, use the printed LAN URL while both devices are on the same Wi-Fi network.

Optional flags:

```bash
python3 server.py --media-dir "/path/to/media" --host 0.0.0.0 --port 8420 --data-dir ./data
```

## Modes And Controls

### Global

- Start screen: the wordmark, or the house in the mode list on phones. Carry on with the last mode, the three before it, and every mode by name
- Search: the field in the header, or in the mode list. It finds modes; Enter or the button under it searches file names in Gallery
- `Settings` (gear): library path and stats, theme, shuffle style, skipped
  files, `Change folder`, `Rescan library`, trash review, keyboard reference,
  **Remove a model** (see below) and `Clear all likes + dislikes` (also clears duel rankings)
- `Focus`: every stage mode; full screen with floating tools
- Keyboard:
  - `M` mode picker · `A` open/close controls · `F` focus · `Esc` close / leave focus
  - `1`–`9`, `0`: Photo deck, Video deck, Feed, Rediscover, Duel, Escalation,
    Mosaic, Session, Gallery, Collection. The Dangerous modes have no number key on
    purpose; they and the newer modes are in the mode picker (`M`)
  - Decks, Rediscover: `←` pass, `→` keep, `↑` love, `↓` skip, `U` undo
  - Dangerous Swipe: `←` delete, `→` keep, `↑` keep and Love (or only keep, if
    switched off), `↓` skip, `Space` play/pause, `B` Blitz, `U` undo. The other
    Dangerous modes' keys are in the table under [Dangerous](#dangerous). `R` plays
    a waiting reward in any of them
  - Feed: `↑` `↓` previous/next clip, `←` pass, `→` keep, `L` love, `Space` play/pause
  - Mix: `↓` `↑` (or `J` `K`) next/previous post, `←` `→` photos in a set,
    `H` keep, `L` love, `X` pass, `Space` play/pause. In a story: `←` `→`,
    `↑` keep, `L` love, `X` pass, `Space` pause, `Esc` close
  - `B`: mark a moment (Video deck, Feed, Rediscover, video preview)
  - Duel: `←` left wins, `→` right wins, `↓` new pair, `U` undo
  - Session, Beat, Red light, Dice: `Space` start/stop, `E` edge
  - Ladder, Highlights: `Space` pause, `←` `→` step; Spotlight `N` another model; Dice `D` draw now
  - `L` in any timed mode loves what is on screen
  - Mosaic: `Space` pause/resume the wall; Video deck: `Space` play/pause

### Photo deck / Video deck

- Swipe right to keep, left to pass, down to skip — or the buttons / arrow keys
- Show `All` / `Unrated` / `Liked`, `Shuffle deck`, per-deck ratings reset
- Video deck has a scrub bar; tap the clip to pause

### Feed

- Vertical snap-scrolling clips. Tap to pause, double-tap to keep in place,
  `Pass` / `Keep` rate and move on. When a clip ends it loops or rolls on

### Mix

- Photos and clips together, as a feed of posts you scroll at your own pace:
  the model and folder on top, the photo or clip, then Keep (heart), Love
  (star) and Pass. Double-tap keeps; tapping Keep or Love again takes it back.
  Pass folds the post away, with Undo
- **Sets:** a photo post can carry the next few photos of the same folder, in
  name order (how a shoot lands on disk). Swipe sideways through it; the dots
  and `2/5` show where you are. Rating rates the photo showing
- **Stories** on top: each model's newest files, unseen ones first with a
  coloured ring. Tap through like any story (tap right/left, hold to pause,
  swipe down to close), with Pass / Keep / Love at the bottom
- Options: `More photos` / `Even` / `More clips`, sets on or off, the Stories
  row on or off, Show, Order and clip volume
- One clip plays at a time, the one in the middle of the screen, muted until
  you tap its speaker. Posts far off screen let go of their media, so a long
  scroll stays light on a phone

### Rediscover

- A mixed deck ordered by neglect: files never shown anywhere in the app come
  first (folder-balanced), then the ones you have not seen for longest. A badge
  says "Never seen" or "Last seen 3 weeks ago"
- Every file shown in any mode counts as seen. Seen times are sent in batches
  and kept in `seen.json` next to `state.json`
- Keep / Pass / Skip rate exactly like the decks; `Deal again` re-sorts

### Duel

- Two files side by side (stacked on a phone). Tap the better one. Each pick is
  an Elo match (K=40 for a file's first ten duels, then 24), stored with the
  ratings. Pairs favour files with few duels against close ratings, so the
  order sharpens quickly
- Compare photos, videos or both; `Kept only` (default), `All` or `Unrated`
- The control center shows the top eight; Collection can sort by `Duel rank`
- `U` undoes the last pick; `Reset duel ranking` forgets them all

### Escalation (now includes Stream)

- Photos and clips swap on a timer. Presets: `Steady` (no ramp, corner clips —
  the old Stream mode), `Slow burn`, `Standard`, `Overload`
- `Speed up over time` on: the swap interval shrinks, video speed rises and
  late in the ramp it hot-seeks in bursts. Off: a constant pace
- `Corner clips` 0–2: small muted-until-sound-on videos over the stage

### Session

- Paced build/hold rounds; builds shorten and holds lengthen. The media freezes
  and dims on a hold
- `Edge` (toolbar, or `E`): cuts the build short for an instant hold, then
  resumes the rest of the build. During a hold it adds ten seconds. The session
  summary shows the time and number of edges

### Beat

- A metronome (Web Audio clicks: Click, Wood or Thump) that climbs from a start
  BPM to a peak over the length you set, gliding inside 20–45 s stretches, with
  random **stops** (silence, the picture freezes and dims). Then an open finish
- The picture swaps every N beats; the frame pulses on each beat, and phones
  that support it can vibrate on the beat
- `Edge` / `E`: an instant 20 s stop, then the beat comes back a notch slower
- Presets: Slow burn, Standard, Overload. Metronome volume and clip volume are separate

### Red light

- Go and stop at random: every green and every red is a fresh random length in
  your ranges, and green shows no countdown. Optional 2 s warning and tones
- When the time is up the last green ends in **Finish**, **Denied**, or a coin toss
- `Edge` / `E`: a full-length stop

### Dice

- Every 20–45 s (your range) a card changes the rules: Faster, Slower, Hold,
  Eyes on this one, Clips only, Loved only, Edge-then-hold, Back to the start
- After a minimum time each draw also rolls the finish odds; a **Finish allowed**
  card ends the run on an open finish. Card types can be switched off

### Ladder

- Your keeps in rising Duel rank: the top N by rank (unranked keeps fill the
  rest, loved first), weakest first and your #1 last, each step shorter than the
  one before. The top step stays until you stop

### Spotlight

- One model (a top-level folder and everything in it): mostly photos at first,
  more and more clips as the ramp goes on. Pick a model or **Surprise me**,
  weighted towards the models you keep most

### Highlights

- Only your marked moments, back to back: shuffled, best duel rank first, or
  newest files first; each played 1–5 times. `Remove` deletes a moment

### Mosaic

- 4, 6 or 9 clips at once; tap a tile to move the sound to it

### Gallery

- Paged contact sheet with search, quick `All / Unrated / Liked` filter, kind
  and sort in the control center, and a preview with swipe (or ←/→) to move and
  swipe down (or Esc) to close. `Random` keeps its order while you turn pages

### Collection

- What you kept: stats (kept, loved, this week, size, how much you have looked
  at), `Play what you kept` shortcuts, kept per day, **Sessions** (count, minutes,
  longest, day streak if streaks are on, edges per session, minutes per day, recent runs), top
  models (with `Browse`), and a grid sorted by newest/oldest kept, loved first,
  folder, name, size or `Duel rank`
- A model's name opens its **page**: files, kept, loved, looked at, duel-ranked,
  marked moments, its sub-folders, its best files, and Spotlight / Ladder /
  Duel / Browse for exactly that model

### Downloads

- Runs `simp` (SimpCity → media, `scrprsimp/`) on the server. Jobs:
  **Thread links** (up to 20, one per line; a page or post link in the thread
  works too), **Bookmarks** (pages `1`, `2-4`, `1,3,8` or `all`, and "at most" N
  models), **Retry** for models with failed files, **Check login**, and **New
  posts**, which reads a known thread from the last page simp saw. **New posts**
  is also on a model's page in Collection, once simp has downloaded that model
  from its thread link
- **Settings per model:** pick a model (from your library, your bookmarks, or by
  pasting its thread link) and save what to download *for that model only*: only
  some **thread pages** (`1-3`, `1,3,4`, `10-` to the end, `last 5` for the newest
  five), **photos or videos only**, **at most N new files** per download, **newest
  posts first**. Every download of that model then follows them: New posts, Check
  all, bookmark downloads, a pasted link. Other models are not affected. Set them in
  Bookmarks → Per model → **Settings per model**, **Download settings** on a model page, or
  **Settings** on a bookmark; a line on each of those says what is set, and the
  model's jobs carry it in their names. Details:
  - Saved in `<data dir>/scrprsimp/state/model-rules.json`; simp reads it for each
    model it downloads (`simp thread` / `simp download` flags still win for a run)
  - Pages read before come from simp's crawl cache; pages never read are noted, so
    a later whole-thread download reads them instead of taking them for done
  - Photos/videos: a link whose type shows in its address is left out up front;
    albums (Bunkr, GoFile, …) are sorted by cyberdrop-dl (`--no-videos` /
    `--no-images`). What is left out is not recorded anywhere, so clearing the
    settings later still gets it
  - "At most N" counts only files that are new to the library (already there,
    deleted or duplicates don't count), and it is exact. For album hosts
    cyberdrop-dl fetches no more at once than may still come and is stopped when
    there are enough; files it finished beyond that wait in simp's staging folder
    and come in first with that model's next download. With a limit, Bunkr links
    download in the same job instead of last
  - Files you deleted stay deleted either way: settings only ever download less
  - **Remove a model → Full reset** also forgets its settings
- One job runs at a time; the rest wait. The running job's output streams on the
  page; **Cancel** stops simp and cyberdrop-dl together
- **Use it while it downloads:** every ~10 s the server adds the files that have
  finished to the library (only the folder being written, no full rescan). Open
  pages fetch just those additions, so decks and Dangerous keep their place and
  get the new files after the one on screen. **Arriving** shows the newest files of
  the job; **Sort in Dangerous** opens Dangerous on that model's files. Direct
  images arrive one by one; files fetched by cyberdrop-dl (Bunkr, PixelDrain, …)
  arrive together when that stage of the job ends, because they are checked for
  duplicates first in `<drive>/.<library>.simp-incoming/`, outside the library
- **Full size:** simp fetches the original of a picture where a post shows a smaller
  copy (Twitter, WordPress' proxy, reddit, image hosts), and replaces smaller copies
  from earlier downloads where they are, so their ratings stay. Previews that
  Telegram exports, Instagram savers and albums keep next to the real photo are left
  out. A replaced picture can look old on a device for up to an hour (its cache).
  Details: [Full size](scrprsimp/README.md#full-size-not-the-copy-in-the-post)
- **No duplicate copies:** a new file identical (same bytes, SHA-256) to one
  already in that model's folder is not kept, whatever its name or URL. Each
  model is checked on its own; the same photo under two models stays in both.
  Resized or re-encoded copies count as different files. Details:
  [Content verification](scrprsimp/README.md#content-verification-photos-and-videos).
  Duplicates from before this check were removed once on 2026-09-28 (11,315
  copies, 11.27 GiB; ratings, marks and kept flags stayed on the copy kept)
- A thread crawl that could not read every page ends the job as **Failed**, even
  though the files it did find were downloaded; submit it again to fill the gaps
- **Drive reserve:** simp keeps 3 GiB free on the drive. A job that reaches it ends
  as **Drive full**; it and the downloads waiting behind it are held until
  **Resume** (needs more than 4 GiB free). Resuming never downloads a file twice
- **Upload cookies.txt**: a Netscape-format export from a browser logged in to
  SimpCity. It is the login; stored mode 600 next to `state.json`, never served
- simp's config, cookies, download history and job logs live in
  `<data dir>/scrprsimp/`. Setup, the server's config and the traps (FAT32,
  read-only home, deleted files staying deleted) are in `deploy/EDGING-HEAVEN.md`
  and `scrprsimp/README.md`. `simp clear` is intentionally not on the page

### Bookmarks

- Every model thread you bookmarked on SimpCity, as a card with three pictures:
  your own photos (loved and kept first) for a model you have, or small pictures
  simp saved from the thread for one you don't. Shows files and keeps per model
- **Refresh from SimpCity** runs `simp bookmarks --save` as a download job (the
  first time about 10–15 minutes for ~140 bookmarks; later only what is new). The
  list fills in while it runs
- Search, `All / Not yet / In library`, **Download** or **New posts**, **Open**
  (the model page), **SimpCity** (the thread), and **Download the rest** — mind the
  free space on the drive before using that one
- Pictures are stored in `<data dir>/scrprsimp/state/previews/` and served by this
  server; the page never loads anything from SimpCity itself
- **Remove…** on a card (a model you have, or one simp knows the thread of) opens
  Settings → Remove a model with it picked

### Storage

- How much space each model (top-level folder) takes, largest first: a bar per
  model (videos, then photos; the largest model fills the row), its share of the
  library, its file count, how much of it you kept and passed, videos and photos
  apart, and which of its folders take the most
- Totals at the top: the whole library, videos, photos, models (and how much the
  10 largest hold), what you passed that is still on the drive, and the free
  space on the drive when the download status reports it for this library's drive
- `All / Videos / Photos` counts only that kind, `Largest / A–Z` sets the order,
  search finds a model; the 25 largest show until **Show all**. A name opens the
  model's page in Collection
- The sizes come from the library list the page already has, so it opens at once
  and updates as downloads add files. It counts photos and videos only: the
  trash, skipped files and any other files in a folder are not included. It only
  looks; deleting stays in Dangerous and Settings → Remove a model

### Library health

- Every file that cannot play in the browser or keeps failing, one row each,
  with the reason in plain words: `Can't play` (an MPEG-TS stream under an
  .mp4 name, an unfinished download, real DRM, a container no browser plays, a
  "photo" that is not one), `Keeps failing` (from `data/playback.jsonl`: errors
  with what the browser said, freezes, dropped connections — those are usually
  the network, not the file), `Hidden` (files hidden as unreadable) and `Info`
  (a stray DRM header the server hides, so it plays here)
- Tiles for each, and how many files were checked and when; filter chips
  `All / Can't play / Playback problems / Hidden / Info`
- **Check library** reads only the first bytes of each file (and an MP4's box
  layout), never a whole video, on the server's own thread; the page shows
  `Checked 1,200 of 5,656` while it runs. The answers are kept in
  `data/health.json` with each file's size and time, so the next check only
  reads new or changed files. The first visit checks by itself
- On a row: **Play** opens it in the Gallery's preview, **Try again** (hidden
  files) puts it back in every mode, **Move to trash** moves it to the trash
  with Undo. Nothing converts files: that needs ffmpeg, which is not installed
- Needs the server restarted once after updating; until then the page says so
  and lists only the files this browser hid

### Remove a model (Settings)

Pick a model (a top-level folder, or one only simp still has records of), see what
would go, type its name, **Delete for good**. Nothing goes through the trash; there
is no undo. Two scopes:

| | From the drive | Full reset |
|---|---|---|
| The model's folder, its files in `.heaven-trash`, half-downloaded files in simp's staging folder | erased | erased |
| Ratings, Love, marks, duel scores, seen times, fingerprints, video stills, kept-in-Dangerous of those files | forgotten | forgotten |
| Downloads waiting for it: `failed/<m>.jsonl`, `later/<m>.txt`, `cdl_<m>.txt` | dropped | dropped |
| simp's memory: `done/<m>.jsonl`, `content/<m>.jsonl`, `crawl/<host>_<m>.<id>.json`, the model's rows in `cdl/cyberdrop.db` | **kept**: downloading the thread again brings only new posts | **forgotten**: downloading again starts at page 1 and fetches everything |

It waits while a download of that model runs or is queued (cancel it on Downloads
first). A full reset also waits for any running download, because cyberdrop-dl may
have its database open. Bookmarks (`bookmarks.json`) and their preview pictures stay.
`GET /api/model-reset?model=<m>` returns the preview; `POST /api/model-reset`
`{model, confirm, library, full}` removes. Server code: `MediaLibrary.detach_model` /
`erase_detached` in `server.py`, `SimpJobs.forget_model` in `simpjobs.py`.

### Privacy (Settings)

- **PIN lock** (off until you set one): 4–12 digits. The server then refuses
  every API and media request without an unlock cookie, so nothing loads before
  the PIN. It is asked every time: when the page opens, and whenever it was
  hidden (another app or tab, the screen off), however briefly. The PIN
  is stored only as a salted PBKDF2 hash; wrong PINs back off (5 free, then 30 s
  doubling to 15 min). Changing or removing it needs the current PIN
- **Plain tab title and icon**

### Toy (Settings)

- Start Intiface Central (free) on the device next to the toy, pair the toy
  there, then **Connect** here (default `ws://127.0.0.1:12345`). Escalation,
  Session, Beat, Red light, Dice, Ladder, Spotlight and Highlights set the
  intensity; holds, stops, and leaving the mode turn it off. **Max
  intensity** scales everything

### Dangerous

Its own section everywhere, with a red heading and solid red delete buttons, so a mode that deletes is never mistaken for one that only looks. All of
them have **Focus** (`F`, real fullscreen where the browser allows it; a phone
held sideways goes full screen by itself), and their tools never fade there. Every
mode here moves the **original file** into `<media folder>/.heaven-trash/<token>/media`
and has Undo; nothing is erased until you empty the trash.

**One file at stake: Grip, Fuse, Verdict.** Made to be played, not to clear out
files. You see the file before anything starts (`Another` deals a new one, `Risk
it` starts), and a round can cost at most that file.

| Mode | The round | Keys |
|---|---|---|
| **Grip** | Hold anywhere on the picture to play; it climbs while you hold. Let go to rest, but rest runs out (the first 2 seconds of each are free). Hold for 4 minutes in total and it stays | `Space` hold |
| **Fuse** | Light a fuse of hidden length. Tap out to bank the time and rest; burn through and it is gone. While the bar is white it cannot blow, red means it can. Each next fuse is a tenth shorter. Bank 4 minutes and it stays | `Space` light, tap out |
| **Verdict** | A 10-minute session with others from the same model in between. Every edge (after 30 seconds of play) adds to the odds that it stays, 95% at most. At the end, hold for 3 seconds to find out | `Space` edge, hold for the verdict |

`Enter` starts, `→` deals another file, `L` loves it, `U` undoes a loss. Under
**Options**: three presets each, every length and odd, **what is at stake** (files you
have not kept yet, Liked, or Loved; by default never something you kept) and what
losing does (**Lose it**: trash, with Undo; **Only a bluff**: nothing is ever
deleted). Grip and the verdict can be tapped instead of held.

The numbers on screen are the real ones. Stop, leaving, locking, an open sheet, a
clip that will not load or a touch the browser takes away never cost the file:
time stands still, and the toy is off. A saved file counts as kept in the other
Dangerous modes. Losing makes no sound and shows no effect.

**Cleaning up.**

| Mode | What you decide | Keys |
|---|---|---|
| **Swipe** | One file at a time: left deletes, right keeps, up keeps and **Loves**, down skips | `← → ↑ ↓`, Space play, `B` Blitz, `U` |
| **Survivor** | Two files from one folder: tap the one that stays, the other goes to the trash, until the folder is down to half / a third / a quarter / 10 / 25 / 50. Then keep the survivors (optionally Loving the top 3) or cut again | `←` / `→` that one stays, `↑` both stay, `X` both go, `↓` new pair, `U` |
| **Grid** | A page of files (on a computer 9–20; on a phone 2, 4 or 6 big tiles in two columns): tap the ones to delete, the rest are kept in one go. Clips play in their tiles, muted | arrows, Space/`X` mark, Enter, `S`, `A`, `V`, `U` |
| **Junk** | Only suspects, most likely first, each tile saying why: photos under 30 KB (tiny) or 80 KB (small), under 480 px, clips under 1.5 / 4 MB, names like screenshot, avatar, preview or a promo handle. Nothing is marked for you | as Grid |
| **Look-alikes** | Sets of near-identical shots in one model (resized, re-saved, bursts): the best copy (most pixels, then biggest) is kept, the rest marked | tap to switch, Enter, `K` keep all, `S`, `U` |
| **Folders** | One subfolder at a time (a model's `Loose Files (Bunkr)` is its own): 12 samples, then Keep folder, Delete folder (asks first), or Sort in Grid | `K`, `S`, `M`, `G`, `U` |

- **Keep is not a like.** It only remembers that you kept the file here, so with
  `Hide files I already kept here` (on by default) it does not come up again. Kept
  files are stored as `dangerousKept` in `state.json`, separate from ratings.
  Swipe's **↑ / Love** is the exception on purpose: it keeps *and* rates Love, so
  Collection, Ladder and Highlights get something from your cleaning. Switch it off
  in Swipe's controls and ↑ only keeps, like →
- Swipe's controls: media type, hide kept, **order** (shuffled, biggest first,
  junk first), Love on ↑, a **frame strip** under clips (six stills; tap one to
  jump there), **Blitz** (30 s / 1 / 2 min timed round, best score kept), and a
  speed button (1× / 1.5× / 2×) in the video bar
- Clips in Grid, Junk, Look-alikes and Folders play in their tiles, muted and
  looping, from a marked moment or a quarter in (at most 4 at once on a phone, 6 on
  a computer; they pause while a file is open big). **Play clips in the tiles** in
  Grid's or Junk's controls turns it off to save data
- Every mode shows what this visit freed. **Goal** (in any Dangerous control
  center) turns that into a bar and says when you reach it. The space only comes
  back when the trash is emptied
- **Survivor** picks a model, or one folder inside it (biggest model first), in
  its control center. The files with the fewest wins are paired, so everyone
  fights once before anyone fights twice; with Media `Both`, photos fight photos
  and clips fight clips. **Loved files sit out** (on by default). A champion (most
  wins, from two up, no tie) gets a crown. Its run lives in the page: leaving and
  coming back resumes it, and changing folder, Media or the target starts over
- **The payoff** (the same three sections in every Dangerous control center,
  shared by all six modes; `static/js/38-thrill.js`):
  - **Rewards**: every 250 MB / 500 MB (default) / 1 GB / 2 GB freed this visit
    earns a 15 s / 30 s / 1 min clip of your Loved files: marked moments first,
    then Loved clips from a random point, then Loved photos (liked ones if
    nothing is Loved). It plays over the mode, which pauses underneath; `Esc` or
    `Enter` ends it, `Space` pauses, and arrow keys do nothing to the file
    behind it. It counts what is freed now, so deleting and undoing never earns
    twice; changing the rate counts from that moment. With **Play a reward as
    soon as it is earned** off, or when several are earned at once, a **Reward**
    button waits in the tool bar (`R`). During Blitz it waits for the end
  - **Streaks** (off by default; here or Settings → Streaks): deletes close
    together build a **purge streak** (×N on screen, bigger at 5, 10, 25, …; a
    keep keeps it alive, Undo takes it down). The best streak is saved
  - A file that goes to the trash just goes: no burn, sound or buzz
  - **Toy** (Intiface, see Settings): `Deletes` pushes the toy up one step per file
    and each keep brings it down; `Keeps` the other way round; `Off` leaves it.
    Step 5–25%. **Toy stops if you wait more than 3 s** makes it stop between
    decisions; the next one picks up at half. A reward ramps the toy from 35% to
    full, then hands it back. Leaving the mode or hiding the tab stops it
- **Look-alikes fingerprints in the browser**: the server has no image decoder,
  so the page reads each photo once, shrinks it to 9×8 greys and keeps a 64-bit
  difference hash (clips use their saved still). Fingerprints are stored in
  `<data dir>/fingerprints.json` with each file's size and date, so they are made
  once for all devices and redone only when a file changes. Photos are compared
  only within the same model. Near copies / Close / Loose set how different two
  pictures may be (4, 8 or 12 of 64 bits)
- Grid, Look-alikes and Folders delete and restore many files per request
  (`/api/trash-many`, `/api/restore-many`, chunks of 200) and keep with one state
  write (`/api/dangerous-kept` with `paths`). A server without them (feature
  `cleanup` missing) still works, one request per file
- `Settings → Review trash` restores files, including after restarts.
  `Settings → Empty trash` (after a confirm) permanently erases every trashed
  file, its ratings and its video still. `Settings → Delete trash folder` does the
  same, then deletes the `.heaven-trash` folder itself with anything else left in it
  (files the app did not put there); the next Dangerous delete makes a new one.
  Those two are the only permanent deletes. Read-only drives keep Delete disabled

## Activate on qwertyserver

The service must restart to load Python changes (`sudo systemctl restart edging-heaven`); `static/` changes need only a reload. The library lives on `/srv/edging-heaven` (a 200 GiB ext4 file on the SSD, always writable; `deploy/move-library-to-ssd.sh` sets it up). Reproduction, rollback, and the verified deployment state are in `~/infomds/EDGING-HEAVEN.md` and `~/infomds/MANIFEST.md`.

## Checks

```bash
python3 -m unittest discover -s tests -v
for f in static/js/*.js; do node --check "$f"; done
node tests/smart_order_check.js      # smart order's maths, no browser
node tests/player_check.js           # the shared player: resume, retry, freeze watchdog; no browser
scrprsimp/.venv/bin/python -m pytest -q scrprsimp/tests   # simp itself
```

The tests cover drive reconnection, trash/restart/restore, overwrite and traversal protection, byte-range equivalence of the virtual MP4 layout, duel ratings, seen times, stored video thumbnails, Love ratings, marked moments, session history, the PIN lock over real HTTP (locked API and media, backoff, change/remove, hashed storage), and Downloads
against a stand-in simp (validation, one job at a time, cancelling the whole process group, log offsets,
cookies, the PIN). Actual phone hardware and remote-network speed still need device testing.

The browser checks below run on a **synthetic test library** that
`tests/synthetic_library.py` builds on first use (in the temp folder, about 5 MB,
5 seconds): four model folders of distinct JPEG/PNG pictures in several shapes,
a subfolder, and 6-second VP8 clips. Pictures are drawn by headless Chromium and
clips encoded by the ffmpeg Playwright installs. It carries a marker file, and
`--media-dir` accepts only a folder with that marker, so the checks can never be
pointed at the real library. They need Playwright and `websockets`.

`tests/browser_phone.py` goes through the whole site at a phone's size, with very
long names: every button can be reached, nothing scrolls sideways, Back, messages
that leave the buttons free, coming back to a running mode, ratings that go to the
file on screen, and a lost connection: `python3 tests/browser_phone.py
[--firefox] [--shots DIR]`. `--firefox` needs Playwright's Firefox.

`tests/browser_fullscreen.py` opens every full-screen mode upright, sideways and
on a PC, and compares the boxes of all words and buttons; it also presses every
button and measures the gap to Delete (about 6 minutes):
`python3 tests/browser_fullscreen.py [--size 412x923] [--mode dangerous] [--shots DIR]`.

`tests/browser_player.py` checks the shared player in the page: the seek bar and
every way a touch on it can end, faded controls, resuming, broken files:
`python3 tests/browser_player.py`.

`tests/browser_cleanup.py` deletes and restores for real on a temporary copy of
three test-library folders: Grid, Junk, Look-alikes (with a resized copy it makes
in the browser), Folders, Swipe's order, Love, frame strip, speed, goal and Blitz,
and the same Grid page against a server without the batch endpoints:
`python3 tests/browser_cleanup.py`.

`tests/browser_thrill.py` checks Survivor (pairing, picks, both stay / both go,
undo, the end, keep and Love, cut again), rewards, the streak, that a delete is
silent and draws nothing, and the toy against a mock Intiface server. It needs no media: a fake catalog,
flat-colour pictures made by the test, and every trash/restore answered by the
test itself: `python3 tests/browser_thrill.py` (needs Playwright and `websockets`).

`tests/browser_stakes.py` plays Grip, Fuse and Verdict on a temporary copy of
three test-library folders: won, lost, undone, bluffed, refused by the server, and
above all what must not cost a file: `python3 tests/browser_stakes.py`.

`tests/browser_live.py` checks using a download while it runs (files arriving
without reshuffling, Arriving, Sort in Dangerous, Keep without rating, Drive full
and Resume) on a temporary copy of two test-library folders:
`python3 tests/browser_live.py`.

`tests/browser_smart.py` checks smart order end to end: the Order switch, the
kept model leading the deck, quick skips and slow looks reaching `watch.json`,
more like this after a Love, Rediscover's revisit schedule, the duel log with
undo, Ladder ranked from every duel, smart picks in the lean-back modes, and the
switch hiding on an older server: `python3 tests/browser_smart.py`.

`tests/browser_features.py` drives Love, marking, Highlights, Session clip
playback, Beat, Red light, Dice, Ladder, Spotlight, crossfades, session history,
model pages, toy sync (against a mock Intiface server), the PIN lock and
the Downloads page (stand-in simp writing only to a temporary folder) in Chromium, with the same rules as the design check below (testing library
only, temporary data, trash blocked). It needs Playwright and `websockets`.

```bash
python3 tests/browser_features.py
```

`tests/browser_storage.py` checks the Storage page against the sizes of the files
on a temporary copy of the test library (plus a photo at the root and 30 small
models): totals, order, bars that line up, Videos / Photos, A–Z, search, Show
all, free space, a file arriving while the page is open, and a 320 px phone:
`python3 tests/browser_storage.py`.

`tests/browser_health.py` checks Library health on a copy of the test library
with problems added (an MPEG-TS file named .mp4, a cut-short MP4, a stray DRM
header, a hidden photo, playback log entries): wording, tiles, the check's
progress, filters, Play, Try again, trash and Undo, a second check reading only
the changed file, a 320 px phone, the empty state, and a server without the
feature: `python3 tests/browser_health.py`.

## Notes

- Ratings, duel rankings, marked moments, session history, settings and the PIN hash are stored in `data/state.json`; seen times in `data/seen.json`; smart order's watch signals and revisit schedule in `data/watch.json` and every duel in `data/duels.json` (deleting either only makes smart order start learning again); video stills in `data/thumbs/` (safe to delete — they are remade on demand). Clips that freeze or fail on a phone are logged with what the browser reported in `data/playback.jsonl` (capped at 512 KB, safe to delete). Library health's last check is in `data/health.json` (safe to delete; the next check reads every file again).
- The page's code is split into ordered plain scripts in `static/js/` (no build step). They share one global scope, in file order, so the browser tests can call `setMode()`, `state`, etc. directly.
- Forgot the PIN: stop the server, set `"lock": null` and `"lockTokens": {}` in `state.json`, start it again.
- If you switch to a different media directory, saved ratings are cleared so the state matches the new library.
- The app scans folders recursively, so very large libraries can take longer to refresh.
- If a previously selected drive is disconnected, the app shows the saved path as unavailable. While the page is open, it checks every 5 seconds and rescans automatically when that folder returns. Ratings survive reconnecting the same library. The operating system must mount the drive at the same path first.
- `--media-dir` can point to a disconnected drive: the server starts and waits for that folder to become available.
- Sound unlock is per browser session. On phones and some desktop browsers, autoplay with sound is blocked until you tap `Enable Sound`.
- The app is local-first. Anyone who can reach the LAN URL can open the gallery, so only run it on trusted networks.

## Design regression checks

`tests/browser_design.py` drives the real app in Chromium using **only** the
synthetic test library, with a temporary data directory and trash/restore
blocked. It checks every mode at nine viewport sizes (normal and focus) for
clipped or overflowing controls, buttons covering video controls, and media
left in hidden modes; then the keyboard map, the docked control center, the
folder tree (only / invert / none / all / saved sets / copy to every mode),
Escalation presets and corner clips, Session edge, Duel pick + undo,
Rediscover + seen tracking, gallery thumbnails, themes, touch swipes,
drag-to-close sheets, preview swipes and the landscape-phone layout.

```bash
python3 tests/browser_design.py
# faster, in parallel: --part 1/3, --part 2/3, --part 3/3 (part 1 has the non-layout checks)
```

`BROWSER_EXECUTABLE` can point to an existing Chromium binary. Optional
`AXE_SCRIPT` points to a local `axe.min.js` for WCAG 2 A/AA checks (start screen,
mode list, control center, settings in all three themes). `--shots DIR`
saves screenshots with media hidden.
