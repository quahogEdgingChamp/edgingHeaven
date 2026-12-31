# simp — SimpCity bookmarks → images & videos

Pull bookmarked (or named) model threads from SimpCity, crawl them for media, then download via **cyberdrop-dl** (bunkr / gofile / goonbox / …) plus a built-in direct downloader (forum attachments / jpg* / pixhost / imgbox).

---

## Where it runs

simp lives in the Edging Heaven repo as `scrprsimp/` and runs on qwertyserver.
Normally you don't type any of the commands below: Edging Heaven's **Bookmarks**
page starts them (what to download, per model and from where) and its **Downloads**
page shows their output (see `../README.md`).

| | On qwertyserver |
|---|---|
| Code and venv | `~/git/edgingHeaven/scrprsimp/`, `scrprsimp/.venv/` (simp + cyberdrop-dl-patched) |
| `config.toml`, `whereto.txt`, `cookies/`, `state/` | `~/.local/share/edging-heaven/scrprsimp/` (the service may only write there) |
| Media | `/srv/edging-heaven/media/<model>/` |
| Job output from the page | `~/.local/share/edging-heaven/scrprsimp/jobs/<id>.log` |

Only one simp or cyberdrop-dl run may use `state/cdl/cyberdrop.db` at a time:
don't run simp by hand while the page shows a job running, and don't run it on
the desktop any more (its history lives on the server now).

---

## Useful commands

By hand on the server: from the data dir (simp reads `./config.toml`), with the venv on:

```bash
cd ~/.local/share/edging-heaven/scrprsimp && source ~/git/edgingHeaven/scrprsimp/.venv/bin/activate
```

### Where files go (`whereto.txt`)

Put **one** path in `whereto.txt`:

```text
/srv/edging-heaven/media
```

Media lands in:

```text
/srv/edging-heaven/media/<model-name>/
```

Leave `whereto.txt` blank (only `#` comments) → default `./downloads/<model-name>/`.  
Optional: `models_subdir = "models"` in `config.toml` if you want an extra `models/` folder.
Relative paths in `whereto.txt` resolve against the config folder, as other
configured paths do. An explicit `-c` path must exist; a typo stops the command.

### Auth & bookmarks

```bash
simp check-auth                          # session still valid?
simp bookmarks                           # list all bookmarked models
simp bookmarks --page 1                  # only bookmark list page 1
simp bookmarks --pages 2-4
simp bookmarks --limit 10
simp bookmarks --json
simp bookmarks --save                    # state/bookmarks.json + 3 preview pictures per model not downloaded yet
simp bookmarks --save --previews 5       # (Edging Heaven's Bookmarks page runs the first one)
```

### Estimate size (no download)

```bash
simp scrape --page 1                     # crawl + size estimate
simp scrape --pages 3-5 --no-estimate    # crawl only
df -h /srv/edging-heaven            # free space in the library
```

### Download

```bash
# bookmark list pages
simp download --page 1
simp download --pages 2-4
simp download --page 1 --limit 3         # first 3 models on that page
simp download --skip-crawl               # reuse last media_urls.jsonl
simp download --page 1 --no-estimate
simp download --page 1 --full-crawl     # re-crawl threads from page 1 (ignore crawl cache)

# one or more thread URLs (sequential — one finishes, then the next)
simp thread "https://simpcity.cr/threads/ramierah.347998/"
simp thread \
  "https://simpcity.cr/threads/model-a.111/" \
  "https://simpcity.cr/threads/model-b.222/"
```

Threads are crawled incrementally: `state/crawl/` remembers each thread's links and
last page, so the next run only fetches from that page on (plus any page that failed).
Use `--full-crawl` after changing `images` / `videos` / `exclude_extensions`.

Links to sites simp has no rule for (Instagram, OnlyFans, a new file host) are named:
`left out: 6 links to sites simp does not download from (instagram.com 2, …)`. They are
kept in the crawl cache (`left_out`), so when a file host is added to `CDL_HOST_HINTS`
in `hosts.py`, the next run picks its links up without reading the thread again. Until
2026-12-31 such links were dropped without a word (that is how two filester.sh archives
went missing), so a thread read before then has all its pages read once more.

Forum page requests can overlap: `scrape.page_concurrency` defaults to **2**,
with a maximum of **4**. `delay_min` / `delay_max` still pace the start of each
additional page request. This helps when responses are slow without launching
every page at once. Set `page_concurrency = 1` for sequential crawling.
Links retain their page order regardless of which response finishes first.
Direct downloads separately use `scrape.concurrency` (up to four workers), with
only a worker-sized set of tasks queued. Models and cyberdrop-dl runs remain
sequential, including jobs started from the web app.

A picture posted inside a link to a photo or video (a goonbox picture linked to its
`goonbox.cr/img/…` page, an album's cover, an imgbox page or a forum attachment
around a small preview) is downloaded once, through the link. If simp fetches that
link itself and it fails, the picture in the post is saved instead. Crawls before
this could fetch both, so older models can have such a picture twice.

Repeat runs skip finished direct downloads without re-requesting them
(`state/done/<model>.jsonl` maps each URL to its file). Two different files with the
same name are kept apart: the second gets `_<hash>` appended.

### Full size, not the copy in the post

Posts often show a host's smaller copy of a picture. simp works out the address of
the original and fetches that (`src/simp/fullsize.py`; no extra request):

| In the post | Fetched |
|---|---|
| `pbs.twimg.com/media/X.jpg` (at most 1200 px), `X?format=jpg&name=small` | the same with `?name=orig` |
| `i0.wp.com/<site>/…?w=300` (a resizing proxy) | `<site>/…` itself |
| `preview.redd.it/<title>-v0-<id>.jpg?width=640` | `i.redd.it/<id>.jpg` |
| `t97.pixhost.to/thumbs/…`, `thumbs2.imgbox.com/…_t.jpg` | `img97.pixhost.cc/images/…`, `images2.imgbox.com/…_o.jpg` |
| `pic.md.jpg`, `pic.th.jpg` | `pic.jpg` |
| GoonBox under an old name (`jpg5.su/img/…`, `simp6.jpg5.su/…`) | `goonbox.cr/img/…` (cyberdrop-dl), `simp6.cuckcapital.cr/…` |
| a forum attachment's own 150 px preview (`/data/attachments/`) | never: only the attachment |

- The original is not there (404): the picture is saved as posted, and that is
  settled. It timed out or the host was overloaded: saved as posted for now, and the
  next run of the thread asks for the original again. The run says how many came
  only in the posted size.
- A smaller copy from an earlier run is **replaced in place** by its original: same
  path and date, so ratings and the order stay. Only by a picture with more pixels
  and the same shape (a square one may be a crop). One you deleted stays deleted.
- `simp fullsize` (or `simp fullsize <model>`) does that for pictures already here,
  without reading the threads again. With nothing left to do it makes no request.
- Not everything has a bigger version. Telegram's own photos are at most 1280 px,
  and many GoonBox and ImgBB pictures were uploaded small.

### Content verification (photos and videos)

`download.deduplicate = true` is the default. New files are compared by **SHA-256
of their complete contents**, within the model's folder, including its subfolders.
An identical file under another name or URL is skipped; the existing copy stays
in place. Files belonging to different models are kept separately. Existing
duplicates are not deleted by this feature.

- Known direct URLs are skipped before downloading. For a new URL, the complete
  file must first be transferred temporarily to determine its contents. A duplicate
  is discarded, and the URL is recorded against the retained file so future runs
  make no request. cyberdrop-dl keeps its own URL history.
- Images that were resized/recompressed and videos that were re-encoded are
  different files. This checks exact contents, not visual similarity or playability.
- Matching filenames or byte counts alone do not prove identity. Existing files
  of the matching size are hashed as needed; cached hashes in
  `state/content/<model>.jsonl` are reused while the file's metadata is unchanged.
  A removed file's cached hash is never enough to discard a new copy.
- Direct downloads are checked before their `.part` file becomes visible media.
  cyberdrop-dl writes to a staging folder **outside the library, on the same drive**;
  after its process ends, verified files move into the model folder. Its files
  therefore appear in the app after that stage finishes. Direct files still arrive live.
- The default staging location is `<library-parent>/.<library-name>.simp-incoming/<model>/`
  (on this server, `/srv/edging-heaven/.media.simp-incoming/<model>/`). The parent must
  be writable. Set `paths.cdl_staging_dir` to another location outside the library
  on the same filesystem if necessary. No extra media copy is made when publishing.
  Staged files count toward the drive's free-space reserve.
- Completed staged files left by an interruption are verified on the next
  cyberdrop-dl stage for that model. `.part` files stay staged for its resume support.
  Do not delete the staging folder while a job runs. To abandon staged downloads,
  stop jobs first, then remove that model's staging folder; completed files already
  in the library remain intact.
- `simp clear history` also clears the content hash cache; existing files will be
  hashed again when needed. `deduplicate = false` disables simp's verification;
  `skip_existing = false` also bypasses it for deliberate re-downloads.

#### Duplicates already in the library (one-off cleanup, 2026-09-28)

Files downloaded before this check existed were cleaned once by a separate script
(not part of simp). Per model folder it grouped files by size, hashed the
candidates (SHA-256), and kept one copy per identical group, preferring a copy with
a rating, mark, duel ranking or Dangerous "kept" flag, then the shallowest path. A copy
was only deleted when the retained copy carried every annotation it had. Before each
delete it re-checked the stamp (size/mtime/inode), compared both files byte for byte,
paused if a download job was queued or running, and repointed `state/done/<model>.jsonl`
URLs to the retained file so those URLs are never fetched again.

Result on `/mnt/edging-heaven/baza`: 27,049 files scanned, **11,315 duplicates deleted**
(11,248 images, 67 videos, 11.27 GiB), 9,123 retained copies verified present,
86 download-history URLs repointed. Deletions are permanent (not moved to
`.heaven-trash`). The plan, a per-file audit log (`verified`/`deleted`/`remap`) and the
scripts are in `<data dir>/scrprsimp/reports/dedupe-20260928-*/`. cyberdrop-dl's own
history (`state/cdl/cyberdrop.db`) still marks those URLs done, so it will not fetch
the deleted copies again either.

The run ends with a summary and exits 1 if downloads or thread crawls failed.
Usable links from an incomplete crawl are still downloaded, but the web app
marks the job failed and its summary reports incomplete crawls. Rerun the
original command (or submit the same download in the app) to retry missing
pages; `simp retry` only retries recorded download failures. Reusing an
incomplete export with `--skip-crawl` still reports failure.

### Archives (`[archives]` in `config.toml`)

With `unpack = true`, `.zip` archives (and `.rar` / `.7z` when libarchive is
installed) are downloaded from cyberdrop-dl hosts and replaced by the photos and
videos inside them, named `<archive name> - <file name>`. Nothing else in an
archive is ever kept. Archives only ever arrive in cyberdrop-dl's staging folder;
a link straight from a post (forum attachment) that turns out to be an archive is
skipped.

| Type | Needs |
|---|---|
| `.zip` | nothing (Python's `zipfile`) |
| `.rar` (RAR 4 and 5), `.7z` | `sudo apt install libarchive13t64` and `.venv/bin/pip install libarchive-c` |

Without libarchive, `.rar` and `.7z` stay excluded (not downloaded) and each run
says so. Multi-part RARs (`.part2.rar`) and split `.7z.001` are never downloaded.

How an archive is opened (`src/simp/archives.py`, `src/simp/unpack_worker.py`):

1. A separate process parses it, inside **bwrap**: no network, its own empty root
   with only `/usr`, the archive read-only, one empty folder to write to. Your home
   folder (cookies), the library and the rest of the drive do not exist in there.
   Kernel limits cap the size of any file it writes, its memory (2 GiB), CPU time
   and open files. If bwrap cannot run, no archive is downloaded at all.
2. It writes only entries whose name ends in a photo/video type **and** whose first
   bytes match it (an `.exe` renamed `.jpg` is dropped). Folders in names are
   dropped (`../../x.jpg` becomes `x.jpg`); links, devices, password-protected
   entries and archives inside archives are skipped.
3. Zip bombs: an entry compressed more than 100× is skipped; the whole archive stops
   at `max_ratio` × its own size, `max_unpacked_bytes`, `max_files` or
   `timeout_seconds`. What was unpacked before that is kept.
4. simp watches it from outside: it kills it at the time limit, when its folder
   grows past `max_unpacked_bytes`, or when the drive reaches `min_free_bytes` (the
   archive then waits for the next run).
5. Every file it left is checked again outside the sandbox, as if the unpacker had
   been taken over: plain file, one link, safe name, photo/video type and first
   bytes, size and count. The rest is deleted.
6. The survivors join the staging folder like any finished download (content
   dedupe, `--max-files`, then the library), and the archive is deleted.

**Previews stay out.** Telegram exports and Instagram savers keep a small preview next
to every photo and video (`photo_1_thumb.jpg`, `b.mp4_thumb.jpg`, a `.thumb.stogram`
folder). With the folders gone they would look like blurry photos of their own. A
preview is left out when the file it belongs to came out of the same archive and is
bigger; one without its file is kept, as it is all there is. The run says how many.
Unpacking changes nothing in the files themselves. The rules (`small_copies` in
`unpack_worker.py`) also hold for albums: `300x300_<id>.jpg` and the like wait until
cyberdrop-dl got through its list, and are left out if the full picture came too.

Work folder: `<staging>/.unpack/<model>/`, emptied after every archive. With
`only=images` / `videos` the other type is dropped from archives too.

### Only some pages, photos or videos, how many (per model or per run)

Saved per model in `state/model-rules.json` (Edging Heaven's "Settings per model"
writes it), applied by `thread` and `download` to that model only:

```json
{"anna": {"threadPages": "1-3", "only": "videos", "maxFiles": 40, "order": "newest", "updatedAt": "…"}}
```

The same choices as flags, for one run (a flag wins over the model's saved value):

```bash
simp thread --thread-pages=1-3 URL                 # pages 1-3 of the thread only
simp thread "--thread-pages=1,3,4" URL
simp thread "--thread-pages=last 5" URL            # the newest five pages; "10-" = page 10 to the end
simp thread --only=videos URL                      # or --only=images
simp thread --max-files=50 --newest-first URL      # at most 50 NEW files, newest posts first
simp download --page 1 --thread-pages="last 1" --only=images   # every bookmark on list page 1
```

| Option | How it works | What is left out |
|---|---|---|
| `--thread-pages` | Pages already in `state/crawl/` come from there (no request); the rest, and the last page read before (new posts land there), are fetched. Pages never read are saved as `"gaps"` in the crawl file, and the next whole-thread run reads them. | Not recorded: a later run without it downloads them |
| `--only` | A link whose type shows in its address (`.jpg`, `.mp4`, image hosts, turbo/saint/redgifs) is dropped up front. A direct file is checked again by its name once fetched. Albums go to cyberdrop-dl with `--no-videos` / `--no-images`, which does not mark the skipped files done. | Not recorded |
| `--max-files N` | Counts files new to the model folder (already there, deleted, duplicate or a smaller copy replaced by its original don't count). Direct downloads take a slot before writing and give it back on a duplicate or failure, so they never go over. cyberdrop-dl gets `--downloads <slots left>` (at most 15) and is stopped with Ctrl-C once enough finished files are in staging; only that many move into the library, extra finished files stay staged and come in first with the model's next download. With a limit, `--slow-later` does not hold Bunkr back. | Not recorded; cyberdrop-dl's unfinished rows stay incomplete |
| `--newest-first` | Last thread page first, later posts first within a page. | — |

Deleted files stay deleted with or without these: they only ever download less.
`state/later/<model>.only` remembers `--only` for the Bunkr links saved for `simp later`
(a later run with the same type adds to that list; another type replaces it), and a
failed cyberdrop-dl run records it in `state/failed/<model>.jsonl` for `simp retry`.
A run that took only part of a thread keeps earlier failures it did not retry.

Every model simp has downloaded has a `state/done/<model>.jsonl`, even when
cyberdrop-dl fetched everything: `adopt_existing` (below) is only for folders from
before that file existed, and must not run after a videos-only or some-pages run
(it would take the thread's other photos for deleted).

### Twitter / X accounts (`simp twitter`)

A model can have one Twitter account. Saved in `state/twitter.json` (Edging
Heaven's Bookmarks → Per model → Twitter / X, or a model page, writes it):

```json
{"anna": {"handle": "anna_x", "only": "videos", "maxFiles": 40, "reposts": false, "updatedAt": "…"}}
```

```bash
simp twitter                        # every model with an account
simp twitter anna                   # one model
simp twitter anna --only=images --max-files=20   # for this run only
simp twitter anna --handle @anna_x  # another account, this run only (no need to save one)
```

| What | How |
|---|---|
| Where it reads | The FxTwitter API (`api.fxtwitter.com/2/profile/<handle>/media`): no login, no cookies sent, the account's posts with media, newest first, ~50 per page, back to the timeline's limit (about 3,200 posts). A private account shows nothing |
| What it takes | Each post's photos (`?name=orig`, full size) and videos (the highest-bitrate mp4, never the stream). The account's own posts only; `reposts` adds posts it reposted from others. Links in the text and link cards are never followed |
| Where files go | `<model>/Twitter/<date> <post id> <n>.jpg` / `.mp4`, so they sort by date and show as their own folder in Edging Heaven |
| Already have | Recorded in the model's `state/done/<model>.jsonl` under the post's permalink (`https://x.com/<handle>/status/<id>/photo/1`) and the media address. Deleted stays deleted (`redownload_missing = false`). A file identical to one already anywhere in the model's folder (from SimpCity too) is not kept twice |
| `only` / `maxFiles` | Exact: the API says each file's type, and the limit counts new files. Pages are read one at a time and each page's files download before the next, so a limit takes roughly the newest (four downloads run at once, so the very newest can lose the race by a file or two) |
| Next run | Reads from the newest again. After one run got through the whole timeline (`state/twitter/<model>.json` → `reachedEnd`), two pages in a row with nothing new end the next run. A run cut short by `maxFiles` never counts as having got through, and neither does one that took fewer types or no reposts when this run wants more |
| Failures | Not recorded in `state/failed/` (no `simp retry`): a failed file is not marked done, so the next `simp twitter` tries it again |

Why not cyberdrop-dl, which has a Twitter crawler: in 10.10 it skips every post
(`TweetsFilterer.should_skip` always returns "skip") and its search step gets 404s.
The API also answers the odd request with a false 404, so each page is asked up to
6 times.

### Retry failures

```bash
simp retry                    # everything listed in state/failed/
simp retry sofia-gomez        # just these models
```

What failed is recorded per model in `state/failed/<model>.jsonl`; the file disappears
once nothing is left failing. One line is one direct file, or one link cyberdrop-dl did
not get everything from (`files` and `reason` say how many and why), or, without a
`url`, a cyberdrop-dl run that broke off: then the whole `cdl_<model>.txt` runs again.
A forum attachment that fails shows the forum's own words as the reason. "This
attachment cannot be shown at this time. Please try back later." is a problem on
SimpCity's side (seen on 2026-12-27): retry another day.

Do **not** run two `simp`/`cyberdrop-dl` jobs that share `state/cdl/cyberdrop.db` at the same time.

### What cyberdrop-dl could not download

cyberdrop-dl exits 0 however many files it failed on, and never asks a busy host again.
After each run simp reads its three CSV lists (`cdl_errors.py`) and sorts them:

| Kind | Examples | What simp does |
|---|---|---|
| Busy | 503, 429, timeouts, a download address that ran out (410) | Asks again in the same run, up to three times, a few files at once with pauses, as long as the last pass brought files in |
| Refused | 403, 509 (quota used up), a password, a site that is down | Counts it as failed: summary, exit code 1, the failed list, `simp retry` |
| Deleted | 404 | Says how many. Not a failure |
| Cannot be opened | a site or kind of page cyberdrop-dl has nothing for | Says how many. Not a failure |

```text
  14 files to ask for again, slower, in 20 s: 14 from turbo.cr (503 Service Unavailable)
Summary: 1 model(s) · 57 downloaded · 113 skipped · 156 failed: 156 from bunkr (403 Forbidden)
```

Pixeldrain's 403 is a captcha it wants solved in a browser: those stay on the failed list.

### Clear / reset

```bash
simp clear                               # list targets + sizes
simp clear history                       # “already downloaded” memory (CDL db + direct index) → start fresh
simp clear cache logs
simp clear crawl resolve                 # crawl = URL lists, crawl cache, failed lists
simp clear downloads --yes               # delete media under models_root (destructive)
simp clear state --yes
simp clear history cache logs crawl
```

### Retry videos only (cyberdrop-dl)

simp starts cyberdrop-dl through `src/simp/launch/cyberdrop_dl_simp.py` (see "Notes",
Bunkr). By hand, `cyberdrop-dl` below works for every host but Bunkr; for Bunkr, write
`python scrprsimp/src/simp/launch/cyberdrop_dl_simp.py` in its place.

```bash
cyberdrop-dl download \
  -i state/cdl_sofia-gomez.txt \
  -o /srv/edging-heaven/media/sofia-gomez \
  --db state/cdl/cyberdrop.db \
  --cache-file state/cdl/cache.json \
  --logs.folder state/cdl/logs \
  --ui disabled \
  --cookies cookies/simpcity.txt

# force re-download even if history says done
cyberdrop-dl download \
  -i state/cdl_sofia-gomez.txt \
  -o /srv/edging-heaven/media/sofia-gomez \
  --db state/cdl/cyberdrop.db \
  --cache-file state/cdl/cache.json \
  --logs.folder state/cdl/logs \
  --ui disabled \
  --cookies cookies/simpcity.txt \
  --ignore-history
```

### Watch progress

```bash
watch -n 2 'du -sh /srv/edging-heaven/media/* 2>/dev/null | sort -h | tail -15; echo; find /srv/edging-heaven/media -name "*.part" 2>/dev/null | wc -l'

find /srv/edging-heaven/media/sofia-gomez -iname '*.mp4' | wc -l
find /srv/edging-heaven/media/sofia-gomez \( -iname '*.jpg' -o -iname '*.png' \) | wc -l

tail -f state/cdl/logs/downloader.log
```

### Tracking / grep

```bash
rg '"thread_page": 7' state/cdl_sofia-gomez.jsonl
cut -c1-120 state/bookmark_urls.txt
```

---

## First-time setup

On qwertyserver (what Edging Heaven expects; also in `../deploy/EDGING-HEAVEN.md`):

```bash
cd ~/git/edgingHeaven
python3 -m venv scrprsimp/.venv
scrprsimp/.venv/bin/pip install -e './scrprsimp[cdl]'   # simp + cyberdrop-dl-patched in one venv

D=~/.local/share/edging-heaven/scrprsimp
(umask 077; mkdir -p "$D/cookies" "$D/state")
sed -e 's/^redownload_missing = true/redownload_missing = false/' \
    -e 's/^max_file_bytes = 0/max_file_bytes = 4294967295/' \
    -e 's/^min_free_bytes = 0/min_free_bytes = 3221225472/' \
    scrprsimp/config.example.toml > "$D/config.toml"   # tweak base_url if needed
printf '/srv/edging-heaven/media\n' > "$D/whereto.txt"
```

Anywhere else, the old way still works: a venv in this folder, `pip install -e '.[cdl]'`
and `cp config.example.toml config.toml`.

### Auth (pick one)

**A. cookies.txt (recommended)**

1. Log into SimpCity in your browser.
2. Export Netscape cookies (“Get cookies.txt LOCALLY” / Firefox “cookies.txt”).
3. Upload it in Edging Heaven's Bookmarks → Add & login (**Upload cookies.txt**), or save it
   as `cookies/simpcity.txt` next to `config.toml`.

**B. Live browser profile** — in `config.toml`:

```toml
[auth]
browser = "firefox"   # or chrome / chromium / brave / edge
```

Then: `simp check-auth`

---

## Layout

```
<whereto>/<slug>/              # media (from whereto.txt), or ./downloads/<slug>/
state/
  bookmark_urls.txt
  media_urls.jsonl
  media_urls.txt
  cdl_<slug>.txt               # host URLs for cyberdrop-dl
  cdl_<slug>.jsonl             # same + thread page provenance
  post_resolve_cache.json
  crawl/<host>_<thread>.json   # per-thread links, last page crawled, failed pages, gaps (never read),
                               # links left out, pages an older simp read (stale)
  done/<model>.jsonl           # direct downloads: URL → filename
  content/<model>.jsonl        # SHA-256 cache for unchanged existing files
  failed/<model>.jsonl         # what `simp retry` reruns
  later/<model>.txt, .only     # Bunkr links for `simp later`, and the --only they were saved with
  model-rules.json             # settings per model (pages, photos/videos, max files, order)
  cdl/
    cyberdrop.db               # download history (skip/resume)
    cache.json
    logs/
cookies/simpcity.txt
whereto.txt
config.toml
```

---

## How downloads work

| Source | Handler |
|--------|---------|
| Bunkr, GoFile, Cyberdrop, Pixeldrain, Mega, Saint, Turbo, Filester, GoonBox (also as jpg5/6/7), Erome, … | `cyberdrop-dl` |
| `/attachments/`, pixhost, imgbox, simp CDN, any other direct picture or video | built-in direct HTTP |

### Pipeline (`simp download`)

```
1. Auth          cookies → logged-in session
2. Bookmarks     /account/bookmarks (--page / --pages / --limit)
3. Resolve       post bookmarks → parent /threads/… (cached)
4. Crawl         every selected thread, resuming at the last page seen
5. Write state   URL lists on disk
6. Estimate      HEAD direct URLs → ~size known + album TBD
7. Download      per model: direct hosts, then cyberdrop-dl (staged, then
                 content-verified into the model folder)
```

Crawl finishes and saves URLs **before** the heavy download pass.  
`simp scrape` = steps through estimate.  
`simp download --skip-crawl` reuses the last `media_urls.jsonl`.

Direct files log like:

```text
[ok] grettagrand | thread p.7 | image | bbimage | pbs.twimg.com | foo.jpg (12345 B)
```

---

## Notes

- Be polite — default delay is 2–4s between page fetches (avoids 429s).
- Re-export cookies when `check-auth` fails.
- Domain mirrors rotate; set `site.base_url` in `config.toml`.
- Photos → direct downloader; most videos → cyberdrop-dl (`state/cdl_*.txt`). If you only see photos, check `state/cdl/logs/downloader.log`.
- Archives skipped by default: `.zip` `.rar` `.7z` `.tar` `.gz` … (`exclude_extensions` in `config.toml`; `[]` keeps everything, though cyberdrop-dl's `--no-non-media` still drops archives inside albums). `[archives] unpack = true` downloads `.zip`/`.rar`/`.7z` and keeps only the photos and videos inside: see "Archives".
- Image-host viewer pages (e.g. `imgbox.com/…`) are opened and the full image on them is downloaded; a page with no image (dead/parked host) is reported as failed instead of being saved as a fake `.jpg`.
- If `whereto.txt` points at an unmounted drive, `download` / `thread` / `retry` stop with “is the drive mounted?” rather than writing anywhere else.
- `redownload_missing = false` (the server's setting): a direct download whose file was
  deleted (Edging Heaven moves deletions to `.heaven-trash`) is not fetched again.
  The default `true` fetches it again.
- `max_file_bytes`: skip bigger files, direct and cyberdrop-dl alike. The server sets
  4294967295 because the Lexar is FAT32 (no file of 4 GiB or more).
  Direct downloads check decoded bytes while streaming too, so absent or compressed
  `Content-Length` headers cannot bypass the limit. Oversized partial files are removed.
- `min_free_bytes`: stop before the drive has less than this free (the server: 3 GiB).
  Checked before each model and file and while writing; cyberdrop-dl gets
  `--min-free-space`. The run stops cleanly with exit code **3**, keeps nothing
  half-written and records nothing as failed; running it again continues.
- A model folder with files but no `state/done/<model>.jsonl` (downloaded before that
  record existed) is adopted on its first run. With content verification enabled,
  files found by name still need a content comparison before their links are
  recorded. Direct links from previously covered thread pages whose file is gone
  count as deleted (not fetched again with `redownload_missing = false`).
- simp prints `Model folder: <path>` when it starts writing a model; Edging Heaven
  watches for it to add new files while the job runs.
- cyberdrop-dl keeps its own config, cache and logs in `state/cdl/appdata/`
  (`CDL_APPDATA_FOLDER`), not `~/.config`/`~/.cache`/`~/.local/state`, so it also runs
  inside Edging Heaven's sandboxed service. It needs `ffmpeg` for HLS videos.
- cyberdrop-dl exits 0 even when files fail: see "What cyberdrop-dl could not download".
  The next run of the same thread tries them again too.
- Bunkr asks an address of its own to approve every download, and moved it at the end of
  December 2026. cyberdrop-dl 10.10 to 10.18 ask the old one and get 403 for every file.
  `src/simp/launch/cyberdrop_dl_simp.py` starts cyberdrop-dl with the address Bunkr's own
  page names (`signUrl`). Upstream fixed it on 2026-12-29 (issue 2248, not yet in a
  release); with a version that has the fix the launcher changes nothing and can go.
- CDL history lives in `state/cdl/cyberdrop.db` (not next to the files). Deleting model folders does **not** clear that memory — use `simp clear history`.

## Tests

From `scrprsimp/`:

```bash
.venv/bin/python -m pytest -q tests
```

The tests use simulated forum responses and temporary local image servers.
They cover concurrent crawling, incremental retries, streamed size limits,
filename collisions, deleted files, and the web job queue running the real CLI
against a simulated forum. `tests/test_fullsize.py` covers the full-size rules and
replacing smaller copies. `tests/test_archives.py` builds hostile archives
(path escapes, links, zip bombs, fakes, damage; RAR by hand) and unpacks them in
and out of the sandbox; the `.rar`/`.7z` tests need libarchive (`LIBARCHIVE=` may
point at a `libarchive.so.13`), the `.7z` one also a `7z` program (`SEVENZIP=`). They do not use your cookies or media library.
The web app's HTTP integration tests run from the repository root:

```bash
python3 -m unittest discover -s tests -p test_simp_jobs.py -q
```
