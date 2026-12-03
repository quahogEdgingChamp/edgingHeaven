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
