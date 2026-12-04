# Configuration

Everything is set with environment variables, in `.env` (start from [`.env.example`](../.env.example), which lists
them all with comments). All are optional. Older installs: each `KASSETTO_X` also reads `YTM_X`.

| Setting | Default | What it does |
|---|---|---|
| `PUID`, `PGID` | `1000` | user / group the containers run as (own `./data`) |
| `TZ` | `UTC` | time zone: weekly / daily lists, time-of-day taste |
| `KASSETTO_BIND` | `0.0.0.0` | address the ports listen on (e.g. your LAN address) |
| `KASSETTO_PORT`, `KASSETTO_AUDIO_PORT` | `8090`, `8091` | the app's port and the audio port for Cast speakers |
| `KASSETTO_OWNER` | `admin` | the owner's user name |
| `KASSETTO_AUTH` | `none` | `none` (one person) or `proxy` ([sign-in.md](sign-in.md)) |
| `KASSETTO_TRUSTED_PROXIES` | — | with `proxy`, required: the proxy's addresses / networks, comma-separated |
| `KASSETTO_HOSTS` | — | other names you open Kassetto by, comma-separated. Without sign-in (`none`) only IP addresses, `localhost`, `.local` and one-word names are answered, and requests that change something must come from Kassetto's own page: a protection against other web pages driving it through your browser ([sign-in.md](sign-in.md)) |
| `KASSETTO_AUTH_HEADER` | `Remote-User` | header with the user name (proxy mode) |
| `KASSETTO_AUTH_NAME_HEADER` | `Remote-Name` | header with the display name (proxy mode) |
| `KASSETTO_LANGUAGE` | `en` | YouTube Music's language |
| `KASSETTO_LOCATION` | YouTube Music's default | country code for the catalogue and home feed |
| `KASSETTO_REGION` | off | extra regional content: charts; for known regions (`VN`) also local-language shelves |
| `KASSETTO_REGION_NAME` | — | display name for a region Kassetto doesn't know |
| `KASSETTO_CACHE_MB` | `3000` | audio cache size |
| `KASSETTO_TARGET_LUFS` | `-14` | loudness levelling target (with the embed service) |
| `KASSETTO_EXTRACTIONS` | from the memory limit | how many songs are looked up with yt-dlp at once (each ~300 MB for a few seconds): 1 under 1 GB, 2 at 1 GB, 3 from 1.2 GB or with no limit ([setups.md](setups.md#memory)) |
| `KASSETTO_YTDLP_UPDATE` | off | `1`: the newest yt-dlp at start, into `data/.yt-dlp` (the app; the embed service gets its songs through the app) |
| `KASSETTO_EXPLORE` | `0.3` | how much the recommender tries what it's unsure of (Thompson draw scale; `0` = never) |
| `KASSETTO_EXPLORE_SLOTS` | `0.05` | share of autoplay slots given to a random one of the 10 best songs (lets `recsys.evaluate` compare rankers; `0` = never) |
| `KASSETTO_SPEAKER` | — | a fixed Cast speaker address ([cast.md](cast.md)) |
| `KASSETTO_SPEAKER_NAME` | `Speaker` | its display name |
| `KASSETTO_STREAM_BASE` | guessed with `docker-compose.cast.yml` | how the speaker reaches the audio port, e.g. `http://192.168.1.10:8091` |
| `LISTENBRAINZ_USER`, `LISTENBRAINZ_USER_TOKEN` | — | the owner's ListenBrainz account |
| `KASSETTO_LB_SIMILAR` | on | `0`: off. Autoplay also offers songs that listeners of your seed / favourites play (ListenBrainz Labs, no account; sends those titles, [privacy.md](privacy.md)) |
| `KASSETTO_REPORT_URL` | the project's new-issue page | where *Help improve the recommender* sends you with the report (a GitHub "new issue" URL) |
| `KASSETTO_EMBED_URL` | `http://kassetto-embed:8099` | where the embed service is |
| `KASSETTO_APP_URL` | `http://kassetto:8091` | embed service: the app's audio port, which downloads the songs it fingerprints (with a token, like the speaker's) |
| `EMBED_THREADS` | `2` | embed service: CPU threads |
| `IDLE_UNLOAD` | `600` | embed service: free the model after this many idle seconds |
| `KASSETTO_BACKUPS` | `7` | daily copies of the database kept in `data/backups/` (`0` = none); [backup.md](backup.md) |
| `KASSETTO_BACKUP_DIR` | `backups/` beside the database | where the copies go |
| `KASSETTO_DB`, `KASSETTO_CACHE`, `KASSETTO_PEOPLE` | under `/data` | file locations inside the container |

People and circles (names, taste blend, who owns the speaker, ListenBrainz per person) are edited by the owner in
Settings → People, and stored in Kassetto's database. For a backup, or to edit it by hand as a file:

```
docker compose exec kassetto python people.py export > people.json   # the whole setup as JSON
docker compose exec -T kassetto python people.py import /dev/stdin < people.json   # checked, then replaces it
docker compose exec -T kassetto python people.py check /dev/stdin < people.json    # only checks
```

A file that doesn't fit (a blend above 1, members that aren't a list…) is refused with the reason and changes nothing;
fields Kassetto doesn't know are kept. Installs from before v0.3 kept this in `data/people.json`: the upgrade moves it
into the database and renames the file `people.json.imported`. If that file doesn't fit, the upgrade stops with the
reason; to check it before upgrading:
`docker run --rm -v ./data/people.json:/p.json:ro ghcr.io/thinhngo-x/kassetto:<version> python people.py check /p.json`.
