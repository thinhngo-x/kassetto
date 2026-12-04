# Backups

Everything Kassetto knows about you is one SQLite database in `./data` (`kassetto.db`, or `ytm.db` on installs from
before the rename): listening history, likes, playlists, people, what the recommender learned. The audio cache
(`./data/cache`) isn't worth backing up: songs are downloaded again when needed.

## What Kassetto does by itself

- **Before every database upgrade** (a new version that changes the database), a copy of the database as it was:
  `data/backups/kassetto-upgrade-<date>-<time>-schema<N>.db`. The last 3 are kept. With one you can go back to the
  previous version (below).
- **Once a day**, a copy: `data/backups/kassetto-daily-<date>-<time>.db`, the last 7 kept (`KASSETTO_BACKUPS=7`;
  `0` turns them off). Each is about the size of the database (a few MB to a few hundred).

These copies are on the same disk as the database: they protect against a bad upgrade or a mistake, not against
the disk failing. For that, copy `data/backups/` (or a copy you make, below) somewhere else now and then.

## Make a copy

While Kassetto runs (the copy is consistent even while songs are being played):

```sh
docker compose exec kassetto python backup.py          # -> data/backups/kassetto-manual-<date>-<time>.db
docker compose exec kassetto python backup.py list     # the copies, with their size and schema
```

Don't copy `kassetto.db` by hand while Kassetto runs: its latest changes are in `kassetto.db-wal` beside it, and
a copy of the one file without the other can miss them or be damaged. Stopped, copying `./data` is fine.

## Restore a copy

With Kassetto stopped (the restore refuses while it runs):

```sh
docker compose stop kassetto
docker compose run --rm kassetto python backup.py restore /data/backups/<file>
docker compose start kassetto
```

The database it replaces is kept first, as `data/backups/kassetto-before-restore-<date>-<time>.db`. A copy from
an older version is upgraded at the next start, as usual. If Kassetto stopped without saying so (a crash, a
power cut), the restore waits 3 minutes after the last sign of life, or add `--force`.

## Go back to the previous version

An upgraded database can't be opened by an older Kassetto (it stops with "newer than this version"). To go back,
restore the copy made before the upgrade with the version you have now (versions before 0.4 have no `backup.py`),
then switch:

```sh
docker compose exec kassetto python backup.py list      # the kassetto-upgrade-…-schema<N>.db made before it
docker compose stop kassetto
docker compose run --rm kassetto python backup.py restore /data/backups/kassetto-upgrade-<…>.db
# .env: KASSETTO_VERSION=<the previous version>, e.g. 0.3.0
docker compose pull && docker compose up -d
```

Don't start the newer version in between: it would upgrade the copy again. What you listened to since the upgrade
is in the replaced database (`kassetto-before-restore-….db`), not in the copy.
