# Changelog

Images: `ghcr.io/thinhngo-x/kassetto:<version>` and `kassetto-embed:<version>` (amd64 + arm64). How to upgrade:
[docs/upgrading.md](docs/upgrading.md).

## 0.3.1 (not released yet)

- Backups: a copy of the database before every upgrade (the last 3 kept, so a new version can be rolled back) and
  once a day (`KASSETTO_BACKUPS`, 7 days; `0` = off), in `data/backups/`; `python backup.py` makes one while
  Kassetto runs, `python backup.py restore` puts one back with Kassetto stopped ([docs/backup.md](docs/backup.md)).
- Upgrades are tested from every released version's database (v0.1.1, v0.2.0, v0.2.5, v0.3.0: made by each
  release's own code, `tools/upgrade-fixtures/`): nothing lost, people kept, the recommender learns from old data.
- `docker compose stop` stops Kassetto cleanly at once (it used to be killed after 10 s).
- Requests from other sites are refused: a web page you open could make your browser change things in Kassetto
  (people, playlists, the speaker), with no sign-in nothing stopped it. Now a request that changes something must
  come from Kassetto's own page (Origin), bodies must be JSON, and without sign-in Kassetto only answers to IP
  addresses, `localhost`, `.local` / one-word names and `KASSETTO_HOSTS` (DNS rebinding). Upgrading: see
  [docs/upgrading.md](docs/upgrading.md#to-v031) if you open it by a domain name without sign-in.
- Appearance (Settings, per device): the main colour follows the song's cover as before, or pick one of eight;
  theme System / Dark / Light. The light theme no longer gets the dark theme's tints from the cover.
- Opened over plain http by address or name (`http://192.168.1.10:8090`, `http://server:8090`), the app showed a
  blank page since 0.2.4 ("Your devices" used a browser feature only https pages have). Fixed.
- README screenshots, from a throwaway demo install with made-up listening: `tools/screenshots/run.sh`.
- Autoplay played too many songs you'd never heard (85 % on a real install, though the songs you know were among
  its candidates and kept more often). Now a share of it is always songs you love or play often, set per person in
  Settings → Autoplay: *More of mine* (about half), *Balanced* (about a third, the default) or *More new* (as before).
- Repeat (off → all → one) and Shuffle as modes, per device. The player's left button cycles what plays next:
  ∞ Autoplay → Shuffle → In order; the right one Repeat (off → all → one). Repeat all
  plays Up next again from the start (Autoplay adds nothing meanwhile); repeat one plays the song again. Shuffle puts
  your songs in Up next in random order (Autoplay's picks stay after them) and back in order when it's off; tapping a
  song of a list with Shuffle on plays it first, then the rest shuffled. With Autoplay on (it never ends, its order is
  the flow) there is no shuffle and no repeat all, only repeat one; a list's Shuffle button then plays the list once,
  shuffled. Not while casting yet.
- *Start radio* is Autoplay from that song: it turns Autoplay on. With Autoplay off, a radio used to stop after
  one batch.
- "Listeners also play" (ListenBrainz similar recordings): a dropped connection to ListenBrainz was remembered as
  "this song has no match" for 30 days, so while their service was unsteady most songs got none. Now a failure is
  tried again later (and once more at once), and the songs stored as "no match" so far are asked again once.

## 0.3.0: lighter and sturdier

Upgrading: **check `data/people.json` first** ([docs/upgrading.md](docs/upgrading.md#to-v030)); people and circles
move into the database.

**Listening**
- Casting continues the song from where it was playing (it used to start again), without counting the play twice;
  in the last seconds of a song the speaker starts the next one. Starting a new speaker queue waits for the old one
  to stop (it could end the new one).
- Your devices: the card on Home fits a phone (the buttons go under the song).

**Running it**
- People and circles are in the database (schema 4) instead of `people.json`, next to what refers to them;
  `python people.py export | import | check` for backups and hand edits, checked.
- First install: the sound service no longer crashes at the very first start; a data folder Kassetto can't write
  gives a message with the fix instead of a traceback; the Quick start downloads two files (no clone, no `sudo`).
- `KASSETTO_PORT` / `KASSETTO_AUDIO_PORT`; `docker-compose.cast.yml` finds Cast speakers without editing the compose
  file (host network, the sound service on 127.0.0.1 only).
- Every request body is checked (pydantic): something odd gets a 400 with the reason, not a 500.
- Images install with uv (same versions, the app image a little smaller).

**Inside** (no change in behaviour): the player's play / scrobble state in one place, with tests; the server's
lyrics, versions, speaker tuning and devices in their own modules; explicit imports in the recommender; ty (selected
rules) and ruff in CI and as pre-commit hooks; the dev environment with uv.

**Moved to 0.4.0:** the recommender milestone (better candidates, variety as an objective, measured on real
listening; CLAUDE.md "Milestone: v0.4.0").

## 0.2.5
Continue here keeps the radio session (autoplay picks, what already played, autoplay on / off).

## 0.2.4
Your devices: see what your other devices play and continue it here; the Cast speaker as a device of its own.

## 0.2.3
The sound service on ONNX Runtime with a quantized model and an audio-only ffmpeg (1.87 -> 0.56 GB); songs fetched
through the app; images built natively per architecture.

## 0.2.2
Recommender reports you can send; the player's volume controls the Cast speaker; installable behind a sign-in proxy.

## 0.2.1
yt-dlp lookups limited by the container's memory (no more out-of-memory during bursts of cold plays).

## 0.2.0
The ranker reworked: Bayesian pairwise ranking with Thompson sampling, measured on a synthetic listener.

## 0.1.0, 0.1.1
The first public release.
