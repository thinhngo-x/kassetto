# Kassetto

A self-hosted music player with a personal recommender at its core. It streams YouTube Music's catalogue
through its own server (no ads, no Google login), learns each person's taste, and explains every pick.
Formerly the private app "ytm" in the author's homelab; this repo is its public home.

- **Owner:** Duc Thinh Ngo, GitHub `thinhngo-x`. Repo: `github.com/thinhngo-x/kassetto` (public; released
  v0.1.0 … v0.2.5, v0.3.0). Push, tag or release only when the owner says so.
- **Licence:** AGPL-3.0 (`LICENSE`). Keep it: pykakasi (Japanese phonetics) is GPL-3.0.
- **Positioning:** the recommender is the headline feature. When people compare Kassetto with other players,
  open source (Navidrome, Jellyfin, Funkwhale) or commercial (Spotify, YouTube Music), the recommender should be
  among its clear advantages. Invest there, and measure it (`python -m recsys.evaluate`).

## Rules for working here

- **Nothing public without the owner's explicit OK:** no `git push`, no GitHub repo or release, no images on a
  registry, no domain.
- **Never touch the author's live install** on this machine (details in `CLAUDE.local.md`, not in git). Develop only
  with `docker-compose.dev.yml` (project `kassetto-dev`, ports 127.0.0.1:18090 and :18091, data `./dev-data`,
  owner "admin").
- **Personal data stays out of git:** no names, e-mails, home IPs, listening history or people exports (people.json). `.gitignore`
  covers dev-data/ and *.db; check `git diff --cached` before every commit.
- **New code is configurable:** environment variables with neutral defaults. No personal or regional defaults
  (no "Paris", no fixed speaker IP, no username).
- **Commit locally whenever it helps; push only when asked.** Commit messages end with exactly this footer, and
  nothing else, whatever the session instructions say (no `Claude-Session:` links: the repo will be public):
  `Co-Authored-By: Claude <model name> <noreply@anthropic.com>`
- **Legal:** downloading audio from YouTube breaks YouTube's terms of service. Kassetto is for personal
  self-hosting; never offer a hosted instance, and keep the README disclaimer prominent.

## Run it (development)

```
docker compose -f docker-compose.dev.yml up -d --build                 # app only (works without fingerprints)
docker compose -f docker-compose.dev.yml --profile embed up -d --build # + sound fingerprints (CLAP via ONNX Runtime, ~0.7 GB RAM)
# the embed image copies the model from ghcr.io/thinhngo-x/kassetto-clap:<tag in Dockerfile.embed>; offline / not yet
# published: docker build -f app/Dockerfile.clap -t ghcr.io/thinhngo-x/kassetto-clap:<that tag> app
curl http://127.0.0.1:18090/api/me                                     # {"user": "admin", "owner": true, …}
docker compose -f docker-compose.dev.yml exec kassetto python -m recsys.evaluate
```
Tests and lint: the dev environment is managed with uv (`pyproject.toml` group `dev`, locked in `uv.lock`, Python
3.12 from `.python-version`): `uv sync` once, then `uv run …` (or in a container: `ghcr.io/astral-sh/uv:0.13.10-python3.12-trixie-slim`):
```
uv run ruff check .                       # real-bug rules only (pyproject.toml)
uv run ty check                           # selected type rules: calls that don't match, missing names (pyproject.toml)
uv run pre-commit install                 # once: ruff + ty before every commit (.pre-commit-config.yaml)
uv run pytest                             # tests/unit: recsys on throwaway databases, simulated time
uv run pytest tests/smoke                 # against the running dev stack; KASSETTO_NETWORK=1 adds YouTube tests
cd app && uv run python -m recsys.synth   # synthetic listener: learned ranker vs prior, AUC (offline benchmark)
cd app/web && npm run check && npm test && npm run build   # svelte-check, vitest (skip rules), build
```
CI: `.github/workflows/ci.yml` (the same, plus the dev stack for the smoke tests).
Containers run as `PUID:PGID` (default 1000:1000; `.env`, not in git, holds this machine's values).
`KASSETTO_REGION=VN docker compose … up -d` turns the regional content on. No sign-in proxy in dev (`KASSETTO_AUTH=dev`): every request is the owner "admin". A `Remote-User` header acts as
that user (`curl -H 'Remote-User: alice' …`); people are auto-registered on their first request. To try the real
modes: `KASSETTO_AUTH=proxy KASSETTO_TRUSTED_PROXIES=172.16.0.0/12 docker compose … up -d` (docs/sign-in.md).

## Layout

```
app/
  app.py            entry point (`python app.py` -> server.main)
  server/           the aiohttp server, in layers (a module imports only from the ones above it):
    common          YouTube Music clients, log, off() (blocking work off the loop), HTTP client, result -> song dicts
    streaming       download queue + workers, cache (served while downloading), look-ahead resolver, loudness data
    memory          the extraction gate: yt-dlp lookups at once (deno ~300 MB each), from the cgroup memory limit
    catalogue       search (+ search2: library, Spotify history, vibe), suggest, home feed, radio, album / playlist /
                    artist, image proxy
    versions, lyrics   versions of a song (+ the audio track behind a video, title helpers); lyrics (YouTube Music,
                    LRCLIB, cached, phonetics)
    mixes           autoplay, Your mix, Made for you, ListenBrainz playlists, Daily Mixes, weekly lists
    listening       events -> recsys, ListenBrainz scrobble + sync, /api/me, likes, prefs, taste, Spotify setting
    playlists, circles   your playlists; people & circles (owner only), stats, together, concerts
    cast            which speaker (discovery / pick / KASSETTO_SPEAKER), play via castplayer.py (a detached
                    player process), the speaker as a device, sleep timer
    tuning          speaker tuning (versions rendered by the embed service), the speaker's audio stream
    routines        morning routines proxy (optional external service)
    quiz            first-run taste quiz
    autoeq, web     headphone EQ profiles; page, assets, service worker, manifest, icons
    auth            sign-in modes (KASSETTO_AUTH none / proxy / dev), the audio port's stream tokens
    models          every request body checked at the door (pydantic): body(req, Model) -> the model or 400 with
                    the reason; clamps / drops what the old hand checks clamped / dropped
    main            middleware (who is listening), routes, startup, ports 8090 + 8091
  recsys/           the recommender package (overview in recsys/__init__.py)
    core            DB, who is listening (contextvar USER, people weights), normalisation, listen_weight
    events          plays / prefs / signals, boredom (short-term "autoplay isn't holding you")
    taste           long-term taste: artist affinity, track scores, anchors (decay, time of day)
    sound           CLAP embeddings: taste clusters, "sounds like you", Daily Mix groups
    session         this listening session (plays < 30 min apart): sound + artist mood
    learn           per-person learned ranker: impressions + outcomes -> Bayesian pairwise ranking (refit per
                    outcome, prior = hand-tuned weights), Thompson-sampled weights per ranking
    bandit          keep rate per candidate source (display only; the source is a ranker feature)
    ranking         rank(): candidates -> features -> learned score -> sources/diversity -> flow order -> "because"
    listenbrainz    listens sync, collaborative filtering, LB playlists
    search          library search, search re-ranking, vibe search (CLAP text -> audio)
    store, report   small tables; /api/taste
    evaluate        `python -m recsys.evaluate [user]`: AUC as served, start vs learned, per feature, per source
    share           the anonymised report people can send the project (Settings, `python -m recsys.share`): a GitHub
                    issue they submit themselves (`.github/ISSUE_TEMPLATE/recommender-report.yml`), no telemetry
    synth           synthetic catalogue + listener with a hidden taste, run through rank -> record -> learn
  config.py         env(): KASSETTO_<NAME>, else the old YTM_<NAME>; DB path, embed URL (also in the embed image)
  region.py         optional KASSETTO_REGION: charts, local-language feed/shelf, Daily Mix language split
  recommend.py      compatibility shim (`import recommend as rec`)
  library.py        playlists, weekly / daily lists, stats, per-user settings (kv)
  devices.py        your devices: what each one plays (player.svelte.ts reports it, Home shows "Playing on …" /
                    "Continue here"), pause requests
  people.py         people + circles (taste blend, speaker owner, concerts): tables people / circles /
                    circle_members (schema 4 imported /data/people.json); `python people.py export|import|check`
  backup.py         copies of the database (online backup): before an upgrade (core.init), daily (server), by hand;
                    restore (refuses while the server's heartbeat is fresh, kv server:alive); docs/backup.md
  spotify.py        import of Spotify's "Extended streaming history" (kept apart, small capped influence)
  phonetics.py      romanized lyrics (Korean, Japanese, Chinese, other scripts)
  embed.py          ytm-embed service: ffmpeg loudness/silence analysis, CLAP fingerprints, speaker renders
  clap_onnx.py      CLAP without PyTorch: ONNX Runtime + numpy log-mel features + `tokenizers` (embed image)
  embed_export.py   CLAP (PyTorch) -> audio.onnx + text.onnx: Dockerfile.clap -> image kassetto-clap (clap.yml, only
                    when the model / export changes; never overwritten: bump CLAP_IMAGE's tag in Dockerfile.embed)
  web/              Svelte 5 + Vite PWA (views: Home, Search, Detail, Library, Settings, Stats)
tests/unit, tests/smoke      pytest (see "Run it")
tools/upgrade-fixtures   make.sh <versions>: each release's database with made-up data, made by its own image ->
                    tests/fixtures/upgrade/v*.sql (tests/unit/test_upgrade.py); rerun for a release that changes the schema
tools/screenshots   run.sh: the README screenshots from a throwaway demo install (made-up listening)
docker-compose.dev.yml
```
Data (`/data`): `kassetto.db` (`ytm.db` on installs from before the rename; SQLite, `PRAGMA user_version` =
`recsys.core.SCHEMA`, migrations in `core.MIGRATIONS`: plays, prefs, signals, tracks, emb, impressions, pl/pl_tracks, kv, lyrics,
audio, spotify_plays, cf_map, rankings, devices, people, circles, circle_members), `cache/` (audio LRU), `autoeq/`
(`people.json.imported`: what schema 4 moved into the database).

How things fit (more detail in the docstrings):
- **Playback:** yt-dlp downloads each track as Opus 251 (AAC fallback) into the cache. Files are served while
  still downloading. YouTube makes non-Premium clients wait out an ad countdown (5–10 s), so `/api/resolve` looks
  up likely taps ahead of time.
- **Recommender:** read `recsys/__init__.py` first. Every pick is logged with its features (table `impressions`).
  Outcomes (finished, skipped, liked, picked from Up next, jumped past, left behind) train the per-person weights.
- **Skips** count only when they're a real choice: next pressed early, cancellable for 20 s. Errors, songs that
  never started and switching to something else don't count. There is no dislike button; *Hide from
  recommendations* is in the song menu.

## Releases

- **v0.1** (2026-11-26, tags v0.1.0 / v0.1.1): the public repo, scrubbed of personal data; rename ytm → Kassetto
  (`config.env()` reads `KASSETTO_*` then `YTM_*`, `kassetto.db` with fallback to `ytm.db`; kept on purpose:
  the stored value `plays.source='ytm'` and the API field `ytm_plays`); `app.py` split into `server/`; sign-in
  modes and stream tokens; Cast with discovery and a picker; graceful degradation (~130 MB without embed); taste
  quiz; images on ghcr (amd64 + arm64, tags `0.1.1`, no "v"); docs. Not done: an optional password for mode
  `none` (a proxy is the answer for now). README screenshots: done in v0.4.0.
- **v0.2.0** (2026-11-26): the ranker rework (`recsys/learn.py`, `docs/recommender.md`). Bayesian pairwise
  ranking (Laplace, refit after every outcome, prior = hand-tuned weights times a fitted scale), Thompson sampling
  (`KASSETTO_EXPLORE`, 0.3), the source and your history with the song as features, best-score-first selection.
  `recsys.synth` made honest (paired by seed with a standard error, fixed hash seed, `--jobs`, 900 songs, "AUC as
  served"). On it: learning +2.1 ± 1.0 (the first learner: −2.4 ± 1.0); as run, +2.5 ± 1.4 over v0.1. An oracle
  (the listener's true taste) gets only ~4–5 points more than the hand-tuned weights: **the candidates are the
  bottleneck now, not the weights.**

- **v0.2.1** (2026-11-28): fixes issue #1 (OOM during bursts of cold plays): yt-dlp extractions pass a gate
  sized from the cgroup memory limit (`server/memory.py`, `KASSETTO_EXTRACTIONS`; deno ~300 MB each), example
  `mem_limit: 1g` (minimum 768m), yt-dlp 2026.11.23. Also carries Milestone 3 steps 1-2 so far (schema 3:
  propensities + logged candidate sets, off-policy evaluation, exploration slots; ListenBrainz "listeners also
  play", on by default).

- **v0.2.2** (2026-11-28): recommender reports people can send (`recsys/share.py`, Settings -> *Help improve the
  recommender*, a GitHub issue form; no telemetry); the player's volume controls the Cast speaker while casting;
  the install files (manifest, icons, service worker) open without a user, so the app installs behind a sign-in
  proxy; the image knows its version (`KASSETTO_BUILD`).

- **v0.2.3** (2026-11-28): the embed service without PyTorch (ONNX Runtime; fingerprints unchanged), the model in
  its own image (kassetto-clap, quantized: 234 MB), an audio-only ffmpeg built in the image, songs fetched through
  the app (no yt-dlp / deno in the embed image): kassetto-embed 1.87 -> 0.56 GB, ~0.5-0.7 GB of memory. Images
  built natively per architecture. Upgrading: the `./models` folder can be deleted; the embed service needs to
  reach the app's port 8091 (`KASSETTO_APP_URL`, default `http://kassetto:8091`).

- **v0.2.4** (2026-11-28): your devices: Home shows what your other devices play (or played last) with Play here /
  Pause there / Continue here (`library.py` devices, `/api/device(s)`, `OtherDevices.svelte`); the Cast speaker
  as a device of its own, reported by the server (`cast.py` speaker_device, who started it). Backlog: OIDC
  sign-in, casting from the device in your hand.

- **v0.2.5** (2026-11-28): Continue here keeps the radio session: autoplay picks stay picks (flag, reasons), what
  already played there isn't repeated, autoplay follows the session; taking over isn't "leaving autoplay".

- **v0.3.0** (2026-11-29; "lighter and sturdier"; `CHANGELOG.md`, `docs/upgrading.md`): mid-song
  casting and its review fixes, the device card on phones, people and circles in the database (schema 4, imported
  from people.json), request bodies checked (pydantic), first-install fixes (sound service crash, data-folder
  message, ports, docker-compose.cast.yml, Quick start), images with uv; inside: the player refactor, explicit
  imports, module splits, ty, uv. The recommender milestone moved to v0.4.0 (owner's call: release what's done
  first). Tagged before the speaker test (owner's call). **Still to do:** the speaker test on the Nest Mini (daytime, low volume: cast mid-song, the speaker
  card with the phone closed, Play here, a new queue while one plays); the homelab session checks the live
  install's people.json (`python people.py check`) and its sound service's `KASSETTO_APP_URL` (the app's service is
  `ytm` there), switches `mem_limit` to 1g.

- **v0.4.0** (prepared 2026-12-04, not tagged; "your player, your data"; was going to be v0.3.1, renamed for its
  new features, owner's call): requests from other sites refused (`server/auth.py` check_request: Origin on writes,
  JSON bodies, Host allow-list without sign-in, `KASSETTO_HOSTS`); Appearance (`web/src/lib/theme.svelte.ts`);
  README screenshots and a plainer README; no blank page over plain http (`crypto.randomUUID`); Autoplay's mix
  (per person, `ranking.MIX`, default Balanced: the owner found too many new songs); repeat / shuffle (the left
  button cycles Autoplay -> Shuffle -> In order, `player.svelte.ts`; not while casting); Start radio turns Autoplay
  on; switches; ListenBrainz failures not cached as "no match"; backups + upgrade tests (1.0 items 4, 5); clean
  stop on SIGTERM. The speaker test (above) still to do.

## Milestone: better candidates, measured on real listening (was Milestone 3; planned for v0.4.0)

Planned 2026-11-27. Order: measurement first, so every later step is judged by it. **Re-scoped 2026-12-04:** v0.4.0
shipped without its gate (owner's call: release what's done, then share). Steps 3-5 were tried and dropped as
neutral; the gain that came was from real listening (Autoplay's mix). Still open, for v0.5: step 2's keep rate on a
real install (`recsys.evaluate` from the homelab session a few weeks after v0.4.0), and the goal itself: candidates
that raise the oracle ceiling.

**Gate (kept for whichever release claims better candidates):** on `recsys.synth`, learning still helps, the oracle
ceiling is higher and variety within a session is no worse; on the author's install, `recsys.evaluate` "AUC as
served" no worse than before (run from the homelab session, not here).

1. [x] **Measure on real listening** (2026-11-27). Schema 2: `impressions.prop` (chance of being in the batch,
   Monte Carlo over 30 re-draws of `ranking.select`) and `impressions.ranking` -> table `rankings` (the candidate
   set, ~3.4 KB, kept 120 days). `evaluate.replay()`: self-normalised IPS of another ranker on the logs, with ESS.
   Thompson draws alone hardly change the winner, so 5 % exploration slots (`KASSETTO_EXPLORE_SLOTS`: a random one
   of the top 10 eligible); with them the estimate for a deliberately bad ranker is right on average (0.739 vs
   0.753 actual; without: half the effect), noisy per run (ESS ~20 of 480). `recsys.synth`: artists per pick, new
   artists kept, 3 of 10 artists per genre left out of the history; `--check` in CI. Results in
   `docs/recommender.md`: learning's effect on picks finished is small (+2.1, +0.6, −0.3, +2.1 across runs), its
   prediction consistently better; new artists kept < 1 % either way, i.e. discovery is up to the sources (step 2).
2. [~] **ListenBrainz similar recordings** (built 2026-11-27, `recsys/listenbrainz.py` `similar_to`, source
   "together" in `server/mixes.py` autoplay; schema 3: caches `yt_mbid`, `lb_similar`; on by default
   (owner's call 2026-11-27: people don't mind, often want, others knowing what they listen to; `KASSETTO_LB_SIMILAR=0`
   turns it off). Labs
   endpoints, keyless: `recording-search`, `similar-recordings` (algorithm `…days_7500…top_n_listeners_1000`); the
   token-free `/1/metadata/lookup` now needs auth. Checked: Get Lucky -> Modjo, Stardust, Capital Cities …, 17/18
   mapped back to the right YouTube songs; no data for Vietnamese pop. Source features now say both how a song
   relates to you (familiar / discovery) and where it came from (`source_features(arm, src)`), else a new artist
   from "together" or cf was only "discovery". Not in `recsys.synth` (it has no co-listening model). **Still to
   do:** keep rate on a real install. Done when its keep rate on a real
   install is at least the radios'. 2026-12-01: the owner's install had no "together" pick with an outcome in 1502
   served. Cause: the labs API was unsteady (recording-search 503 "temporarily unavailable" for days, connections
   reset, similar-recordings empty even for Get Lucky), and a failed similar-recordings call was stored as "no match"
   for 30 days (fixed for v0.4.0: retried, old "no match" rows asked again once). Tried and dropped: MusicBrainz's
   own search as a fallback (+ labs `recording-mbid-lookup` for the canonical recording): it finds the songs, but
   their recordings had no similarity data either. Ask the homelab session for `recsys.evaluate` again a few weeks
   after v0.4.0 is live.
3. [-] **Grow the sound index when idle**: tried 2026-11-28 and reverted (the owner's call: neutral result). Built:
   while nobody listened, deeper radios + ListenBrainz "together" songs around 1-2 favourites per taste cluster
   queued at negative priorities, the embed service taking them every other fetch when idle; caps. On a
   `recsys.synth --index` comparison (fingerprints only for played songs at first, 10 more per gap) it was
   neutral: grown 55.4 %, played + seen 55.8 %, every song fingerprinted from the start 54.9 % (8 seeds x 60).
   Even the full index doesn't help there because the synthetic radios are sound neighbours already. Lessons if
   it comes back: candidates alone keep the embed queue full (each ranking adds up to 30), so growth needs its
   own share of fetches; grow only for recently active people; measure on real listening first (the "sounds
   like you" keep rate in `recsys.evaluate`). The code is on the local branch `attempt/sound-index-growth`.
4. [-] **A better start for new people**: tried 2026-11-28, not merged (neutral, as the owner decided for step 3).
   Built: `learn.prior()`, the hand-tuned weights (as 300 outcomes) pooled with the other people's learned weights
   (each counted by outcomes, at most 2000, from 100 up); `recsys.synth --household`: A listens 60 sessions, then
   B (another taste, 3 days of history) 20. Result, 16 seeds: B's picks finished 85.5 % vs 85.8 % hand-tuned
   (-0.3 ± 1.1); AUC as served 0.592 vs 0.555. The synthetic listeners share one taste *structure*, so this was
   its best case. Local branch `attempt/household-prior` (also has the synth refactor: `_history`, `_session`).
   Real reports (below) could show whether real people's weights differ from the hand-tuned ones.
   **Reports from real installs** (2026-11-28): `recsys/share.py`, Settings -> *Help improve the recommender*:
   anonymised numbers, sent only by the person, as a GitHub issue (form `recommender-report.yml`, prefilled by
   the link up to ~7.5 KB, about 8 people; else pasted). The image passes its tag as `KASSETTO_BUILD`. Use them
   to judge steps 2-5 on real listening instead of the synthetic listener.
5. [-] **Variety as an objective:** tried 2026-11-30, not merged (no gain). Built: MMR in `ranking.select` (each
   next pick loses `KASSETTO_VARIETY` x its sound likeness to the closest pick so far); `recsys.synth` also measured
   the picks' sound spread and genres per session. 8 seeds x 60 sessions: variety 0.3 / 0.6 / 1.0 finished
   -3.5 / -1.6 / -3.7 points (± ~2.4) for spread 0.76 -> 0.77-0.79. The synthetic listener has no taste for variety
   (a mood per session, fatigue only on the same song), and its batches already span ~4 genres in 12 picks: if
   anything, picks that stay closer to the session's mood could help. Local branch `attempt/variety-mmr`. Worth
   revisiting only if the owner finds Up next samey in real listening.
6. [ ] Smaller: word-level synced lyrics from LRCLIB; a "plays YouTube Music" column in the
   README comparison (SimpMusic, Metrolist: on-device, YouTube's recommendations).

## Milestone: 1.0.0, what "official" means (planned 2026-11-29)

1.0 = a stranger can run it for months without surprises: safe on a home network, upgrades never lose data, the
headline feature proven on real listening, promises written down. Order: v0.4.0 (items 1, 4, 5, 11; done),
v0.5.0 (the candidates milestone's open part, 2, 3, 6-8, 10, 12, the speaker test, real reports),
then 1.0 once a few installs ran v0.5 for some weeks without data or playback problems.

Security
1. [x] Requests from other sites refused (v0.4.0): Origin on writes, JSON bodies, Host allow-list without sign-in.
2. [ ] Speaker links expire: the audio port's tokens are an HMAC of the video id with no expiry (a leaked URL works
   forever); add an expiry.
3. [ ] A security review (sign-in modes, the audio port, people import); dependency / image vulnerability scanning in
   CI; SECURITY.md.

Your data
4. [x] Backup and restore (2026-12-04): `backup.py` (copy, list, restore), automatic before an upgrade and daily
   (`KASSETTO_BACKUPS`), docs/backup.md; the server stops cleanly on SIGTERM (heartbeat for restore).
5. [x] Upgrades tested from every released version (2026-12-04): tests/unit/test_upgrade.py on databases made by
   v0.1.1 / v0.2.0 / v0.2.5 / v0.3.0's own images (tools/upgrade-fixtures). A new schema: add MIGRATIONS[n], then
   `make.sh <that release>` once it's tagged.
6. [ ] Remove a person (and their data); export one person's data.

Reliability
7. [ ] Surviving YouTube changes (the pinned yt-dlp broke this week): a visible "playback broken, update" signal,
   the weekly image rebuild documented, maybe KASSETTO_YTDLP_UPDATE on by default.
8. [ ] A browser end-to-end test in CI (search, play, next, like, continue on another device); a documented manual
   check on a real Chromecast / Nest, iPhone Safari (AAC, background), Android.

The headline feature
9. [ ] Recommender evidence from real listening (the v0.4.0 milestone, recsys.evaluate on the author's install, a
   few share reports): the README's main claim is proven on the synthetic listener only.

Promises and polish
10. [ ] A versioning policy: what's breaking (settings, API, database, compose files), how long YTM_* names are read,
    supported platforms.
11. [x] README screenshots (2026-11-30): `tools/screenshots/run.sh` regenerates `docs/screenshots/*.webp` on its own
    (compose project `kassetto-demo`: no host ports, data in memory, seed.py's made-up people and plays, shoot.js in a
    pinned headless Chrome, everything removed after). Rerun it when the UI changes visibly; look before committing
    (YouTube's results drift).
12. [ ] Accessibility basics (keyboard, screen-reader labels); a decision on languages (the UI is English only).

Not needed for 1.0: OIDC sign-in, native apps, casting outside the home network (backlog), federation.

Decided against (2026-11-27), with the reasons:
- **Federated learning across installs:** song-level updates leak listening; secure aggregation + differential
  privacy need many installs; it needs a project-run coordinator, which is operations for the owner and legal
  exposure (a project service coordinating YouTube-downloading installs). ListenBrainz already gives the
  cross-user signal openly. Maybe later, if installs number in the hundreds: an opt-in share of the 15 ranker
  weights only (to improve the default prior).
- **Publishing CLAP embeddings:** derived from audio downloaded against YouTube's terms, so publishing moves
  Kassetto from personal use to distribution; an install's embedded songs reveal its household's listening; low
  value (a few thousand songs, tied to one model and to YouTube IDs). Instead: steps 2-3, and maybe an export /
  import between one person's own installs.

Backlog (not scheduled): **OIDC sign-in** (`KASSETTO_AUTH=oidc`, then device pairing for apps): the plan is in
`docs/backlog.md`; do it with the phone / desktop apps.
Backlog (not scheduled): **cast from the device in your hand** to speakers outside the home network (Remote
Playback API / Cast sender, AirPlay; signed expiring public song URLs): `docs/backlog.md`; also with the apps.

Not planned (maybe later):
- morning routines, i.e. the external service `routines.py` with the spoken briefing; the author's briefing uses
  a Vietnamese TTS model under a non-commercial licence;
- the concerts job (Ticketmaster);
- Spotify import UI (the module exists; import is a CLI today).

## History

Built 2026-11-23 → 25 in the author's homelab and moved here. Notable decisions:
- Opus instead of AAC.
- Look-ahead resolving to beat YouTube's ad countdown.
- CLAP model `laion/clap-htsat-unfused`. `larger_clap_music` was tried first, but its text tower is collapsed.
- Hearts only, no dislikes.
- Skips must be real choices.
- Boredom + learned ranker + flow ordering.
- Learn the order, not a probability (v0.2): pairwise, Bayesian, Thompson sampling; the source is a feature.
- Old Spotify history kept apart, with a capped influence.
- People and circles moved from /data/people.json into the database (2026-11-29, schema 4): one source of truth
  with what refers to them (playlists' circles, devices, likes), real updates instead of rewriting a file per new
  person, no polling of the file; hand edits / backups through `python people.py export|import|check`.
- CLAP runs on ONNX Runtime, not PyTorch (2026-11-28): exported at image build (fp32, same weights); features
  equal to transformers' (max diff 0.0), vectors equal to PyTorch's (cosine 1.0), so stored fingerprints stay
  valid. Image 1.87 -> 1.53 GB with the model inside (no ~1.2 GB download at first start), RSS 1.7 GB -> 0.44 GB
  (1.1 GB with the text model, loaded on the first vibe search), 0.72 -> 0.54 s per song. Text model kept fp32:
  int8 moved text vectors to cosine 0.96-0.98, enough to reorder vibe search.
- Embed image slimmed further (2026-11-28): 1.53 -> 0.95 GB (0.56 GB with the quantized model, below). The model comes from its own image (kassetto-clap, built
  only when it changes: no PyTorch in release builds, the model layer stays the same between releases); ffmpeg is
  built in the image with only what embed.py uses (`--disable-everything` + Matroska/MP4/Ogg/MP3/FLAC/WAV in,
  Opus/AAC/Vorbis/MP3/FLAC/PCM decoders, the filters of the analysis and the speaker chain, float32 / null /
  Opus-in-WebM out, libopus static; source pinned by sha256): 6.9 MB instead of Debian's 448 MB with LLVM / Mesa.
  Checked: same loudness / silence numbers, same fingerprints (cosine 1.0), M4A decodes; a filter or format added
  to embed.py needs adding to its configure line too. Songs to fingerprint come from the app
  (`/fetch/<id>` on the audio port, token as for the speaker; downloaded outside the audio cache, lookups in the
  memory gate at the lowest priority), so the embed image has no yt-dlp and no deno. Images build natively per
  architecture (ubuntu-24.04 / ubuntu-24.04-arm runners, pushed by digest, joined by a merge job): no emulation.
- The CLAP model smaller (2026-11-28, kassetto-clap tag -2): audio weights stored as fp16 (fingerprints at cosine
  1.000000 to the fp32 ones, stored ones stay valid); the text model's matrix weights in 8 bits (MatMulNBits, block
  32, 8-bit arithmetic) and its embedding tables as fp16: cosine >= 0.997, vibe search's top 10 the same 97 % of
  the time, 16 ms a query. 621 -> 234 MB; memory after a vibe search 1.14 GB -> 0.70 GB; embed image 0.56 GB.
  Rejected: 4 bits (cosine 0.82-0.93), the plain 8-bit quantizer (0.96-0.98), quantizing the audio model's
  arithmetic (every fingerprint would have to be made again).
