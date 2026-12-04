# Changelog

Images: `ghcr.io/thinhngo-x/kassetto:<version>` and `kassetto-embed:<version>` (amd64 + arm64). How to upgrade:
[docs/upgrading.md](docs/upgrading.md).

## 0.4.0: your player, your data (not released yet)

**Playing**
- Autoplay now mixes in songs you already love instead of mostly new ones. Choose how much in Settings: *More of
  mine*, *Balanced* (the default) or *More new* (how it was before).
- Repeat and shuffle. The button left of the controls switches between Autoplay, Shuffle and In order; the one on
  the right repeats everything or one song. Autoplay never ends, so shuffle and repeat-all are off while it's on.
  Not while casting yet.
- *Start radio* turns Autoplay on, so a radio keeps going instead of stopping after a few songs.
- Appearance in Settings: let the colours follow the cover or pick your own, and choose a dark, light or automatic
  theme.
- On/off switches instead of checkboxes.

**Your data**
- Backups: Kassetto keeps a daily copy of its database and one before every upgrade, so you can go back if a new
  version misbehaves. You can also make or restore a copy yourself ([docs/backup.md](docs/backup.md)).
- Every upgrade path from an earlier release is now tested.
- Kassetto stops cleanly and quickly with `docker compose stop`.

**Safety and fixes**
- Other websites can no longer change things in Kassetto through your browser. If you open it by a domain name
  without sign-in, see [docs/upgrading.md](docs/upgrading.md#to-v040).
- Opened over plain http by address, the app showed a blank page since 0.2.4. Fixed.
- "Listeners also play" recovers when ListenBrainz has a bad day, instead of giving up on a song for a month.
- New README screenshots.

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
