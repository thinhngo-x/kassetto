# Upgrading

Releases are images tagged with their version (`ghcr.io/thinhngo-x/kassetto:0.3.0`, no "v"); `latest` follows the
newest. To upgrade: set `KASSETTO_VERSION` in `.env` (or keep `latest`), then `docker compose pull && docker compose up
-d` (add the same `-f` files and `--profile embed` you start it with). The database is upgraded at start. From 0.4
on, Kassetto first keeps a copy of it as it was (`data/backups/`), and going back is a restore of that copy:
[backup.md](backup.md#go-back-to-the-previous-version). Upgrading from an older version: copy `./data` first, with
Kassetto stopped. Every upgrade path from a released version is tested (`tests/unit/test_upgrade.py`).

What changed: [CHANGELOG.md](../CHANGELOG.md). From the app's old name, "ytm": [upgrading-from-ytm.md](upgrading-from-ytm.md).

## To v0.3.1

**Without sign-in (`KASSETTO_AUTH=none`) and opened by a domain name** (not an IP address, `localhost`, a `.local`
or one-word name): add that name, `KASSETTO_HOSTS=music.home.example`, or Kassetto answers 403 with this hint. It's
a protection against other web pages driving Kassetto through your browser (DNS rebinding). Behind a sign-in proxy
nothing to do: the proxy only serves its own names, and the page's address is taken from the request (or the
proxy's `X-Forwarded-Host`).

Scripts that call the API: bodies must be JSON (`Content-Type: application/json`), and a request that carries an
`Origin` must come from Kassetto's own address; requests without `Origin` (curl, scripts) are fine.

## To v0.3.0

**Before you upgrade, check `data/people.json`.** People and circles move from that file into the database at the
first start of 0.3.0 (the file is then renamed `people.json.imported`). If the file doesn't fit (a blend above 1,
members that aren't a list…, typically after editing it by hand), the upgrade stops with the reason and nothing
changes. Check it with the new image before switching:

```sh
docker run --rm -v ./data/people.json:/p.json:ro ghcr.io/thinhngo-x/kassetto:0.3.0 python people.py check /p.json
```

Fix what it says, or run it again until it answers "fits". After the upgrade, edit people in Settings → People, or
as a file: `docker compose exec kassetto python people.py export > people.json`, edit, then
`docker compose exec -T kassetto python people.py import /dev/stdin < people.json`.

| What | Before | Now | What to do |
|---|---|---|---|
| People and circles | `data/people.json` | the database | the check above; nothing else |
| The sound service's songs | downloaded by itself (yt-dlp) | fetched from the app's audio port | nothing, unless the app's service isn't called `kassetto` (an install from "ytm"): set `KASSETTO_APP_URL=http://<its name>:8091` for the sound service |
| `./models` folder | the sound model, downloaded at first start | not used since 0.2.3 (the model is in the image) | delete it, and its line in your compose file if you added one |
| Memory | app 512-768 MB, sound service 2-2.5 GB | app 1 GB (768 MB at least), sound service 1 GB | `mem_limit` in your compose file (the example has these) |
| Ports | fixed 8090 / 8091 | `KASSETTO_PORT` / `KASSETTO_AUDIO_PORT` | nothing; set them if 8090 / 8091 are taken |
| Finding Cast speakers | edit the compose file (`network_mode: host`) | `docker-compose.cast.yml` | optional: [cast.md](cast.md) |
| Healthcheck | a fixed URL | `python app.py health` | nothing with the example compose file; your own: use this command |
| Request bodies | some bad ones were 500s | 400 with the reason | nothing (a client sending something odd sees why) |

A speaker queue that plays while you upgrade stops; start it again.
