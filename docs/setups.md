# Minimal and full setups

Kassetto runs on its own; everything else is optional and it carries on without it.

| | Minimal | Full |
|---|---|---|
| Containers | `kassetto` | `kassetto` + `kassetto-embed` |
| RAM | `mem_limit` at least 768 MB, 1 GB recommended ([below](#memory)) | + ~0.5 GB while fingerprinting, ~0.7 GB after a vibe search (the model unloads after 10 idle minutes) |
| Disk | the audio cache (`KASSETTO_CACHE_MB`, default 3,000 MB) | + the `kassetto-embed` image (~0.56 GB, 0.23 GB of it the CLAP model) |
| CPU | light | fingerprinting a song takes a few seconds on 2 cores; it works through a queue at low priority |

What each optional part adds, and what happens without it:

| Optional part | Adds | Without it |
|---|---|---|
| `kassetto-embed` (CLAP sound fingerprints) | "sounds like you", sound-based taste clusters, vibe search ("rainy day piano"), Daily Mixes by sound, even loudness, silence trimming, speaker tuning | recommendations use artists, radios and your listening only; Daily Mixes are grouped by artist; vibe search and speaker tuning are off |
| ListenBrainz account | your listens from other players, collaborative filtering ("listeners with your taste"), ListenBrainz playlists, scrobbling | Kassetto learns from what you play in Kassetto |
| A Cast speaker | play on the speaker, sleep timer, wake-up music | no cast button |
| `KASSETTO_REGION` | that country's charts and local-language shelves | YouTube Music's own home feed |
| Spotify history import (CLI) | a small, capped head start for artists you already play | nothing missing |

Everything above was checked running without it (`tests/smoke`).

## Memory

The app itself needs ~150 MB (measured: 130 MB after searching, streaming and autoplay). Looking a song up is
the expensive part: yt-dlp solves YouTube's JavaScript challenge in a `deno` process that peaks at **~300 MB** for
2–3 seconds (yt-dlp 2026.11.23). A song is looked up when it is first played, and ahead of time when you are
likely to tap it (search results, the next songs in a queue).

Kassetto reads the container's memory limit at start and lets only as many lookups run at once as fit: 1 under
1 GB, 2 at 1 GB, 3 from 1.2 GB or with no limit (`KASSETTO_EXTRACTIONS` sets the number). Songs someone is
waiting to hear go first, guesses last. The log says what it chose (`memory limit 1024 MB: up to 2 extraction(s)
at once`) and warns under 768 MB.

- **768 MB:** the minimum. One lookup at a time; skipping quickly through songs that aren't cached yet waits a
  little more between them.
- **1 GB:** recommended (the example `docker-compose.yml`).
- Below 768 MB (older example files had 512 MB), a burst of cold plays can get the container killed for running
  out of memory: raise `mem_limit`.

Cached songs cost nothing extra: they are served from disk (the page cache, which the kernel gives back).
