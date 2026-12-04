# Kassetto

A music player you host yourself, with a recommender that gets to know you. It plays from YouTube Music's
catalogue through your own server, with no ads and no Google account. It learns from what you finish and what you
skip, and it tells you why it picked each song.

**Status:** early days. I use it every day, but it has had very few users so far, so expect rough edges.
[CHANGELOG.md](CHANGELOG.md) has what changed, [docs/backlog.md](docs/backlog.md) what's known and planned.

![Home on a computer: Made for you, and Up next filled by Autoplay, each pick marked with why it was picked](docs/screenshots/desktop-home.webp)

<p>
  <img src="docs/screenshots/phone-player.webp" width="270" alt="The player on a phone, the colours taken from the cover">
  &nbsp;
  <img src="docs/screenshots/phone-why.webp" width="270" alt="A pick's menu: New artist for you, close to a song you like">
</p>

<sub>Screenshots from a demo install with made-up listening.</sub>

> [!WARNING]
> **Personal use only.** Kassetto gets its music from YouTube Music by downloading it to your server, which is
> against YouTube's terms of service. It's meant for you and the people you live with, never as a service for
> others. You're responsible for how you use it. Kassetto has nothing to do with Google or YouTube.

## What it does

- **Search and play** almost anything: albums, artists, playlists, radios, other versions of a song, and lyrics
  that follow along (romanised for Korean, Japanese, Chinese and more).
- **No ads, little waiting.** Your server fetches the audio and starts playing it right away, and gets the songs
  you're likely to play next ready in advance.
- **Recommendations that learn from you:** Autoplay, your own mix, Daily Mixes and weekly playlists.
- **Made for a household.** Everyone gets their own taste, and you can share playlists or blend tastes with the
  people you live with.
- **Moves between your devices.** Start on your phone, carry on at your computer from the same second.
- **Plays on Cast speakers** (Chromecast, Google Home, Nest), with a sleep timer.
- **Sounds even** (with the optional sound service): similar loudness from song to song, no long silences,
  crossfades if you like them.
- **Looks after your data:** a daily copy of everything, and one before every upgrade.

## The recommender

Most players either have no recommendations at all or a black box you can't look into. Kassetto's runs on your
server, learns only from you, and shows its reasoning.

- **It pays attention to real choices.** Finishing a song, skipping it early, jumping past it: each tells it
  something. A song that wouldn't load, or switching to something else, doesn't count against anything. There's no
  dislike button; you can hide a song if you never want to hear it again.
- **It knows your long-term taste and your mood right now.** Skip two songs by the same artist and it backs off
  them for a while.
- **It can listen** (with the optional sound service): it groups your favourites by how they sound, finds songs
  that sound like you, and lets you search by mood ("rainy day piano").
- **It adjusts to you over time,** starting from sensible defaults and trying new things now and then.
- **You choose the mix** in Autoplay: more songs you know, more new ones, or a balance.
- **It explains itself:** "Because you like …", "Sounds like …", "New artist for you".
- **New here?** A two-minute taste quiz gets it started.

How it works and how it's measured: [docs/recommender.md](docs/recommender.md).

## How it compares

| | Kassetto | Navidrome / Jellyfin / Funkwhale | SimpMusic / Metrolist | Spotify / YouTube Music |
|---|---|---|---|---|
| Music | YouTube Music's catalogue (see the warning above) | your own files | YouTube Music's catalogue | theirs |
| Runs on | your server, any browser | your server | your phone | their servers |
| Learns your taste | yes, per person | simple mixes and radios | YouTube's recommendations | yes |
| Explains its picks | yes | no | no | rarely |
| Your listening data | on your server ([what leaves it](docs/privacy.md)) | on your server | on your phone, or Google's if you sign in | theirs |
| Ads | none | none | none | on free plans |

If you have your own music collection, Navidrome, Jellyfin and Funkwhale are the better fit; Kassetto is for
discovering and playing music you don't own. If you just want YouTube Music without ads on your phone, SimpMusic
or Metrolist don't need a server. Kassetto is for a household sharing one place to listen, with recommendations of
its own.

## Quick start

You need Docker with Compose on a 64-bit Linux machine, about 1 GB of memory (a bit more with the sound service)
and a few GB of disk.

```sh
mkdir kassetto && cd kassetto
curl -fsSLO https://raw.githubusercontent.com/thinhngo-x/kassetto/main/docker-compose.yml
curl -fsSL https://raw.githubusercontent.com/thinhngo-x/kassetto/main/.env.example -o .env
sed -i "s/^PUID=.*/PUID=$(id -u)/; s/^PGID=.*/PGID=$(id -g)/" .env   # the containers run as you
mkdir -p data
docker compose up -d                  # or, with the sound service: docker compose --profile embed up -d
```

Then open `http://<your server>:8090`. Out of the box anyone who can reach it is you, so keep it on your home
network, or put it behind a sign-in proxy if several people will use it ([docs/sign-in.md](docs/sign-in.md)).
Everything Kassetto keeps is in `./data`. Have a look at `.env` for your time zone and a few other settings.

## Documentation

- [Setups](docs/setups.md): what the optional parts add, and what they need
- [Configuration](docs/configuration.md): every setting
- [Sign-in](docs/sign-in.md): one person, or several behind Authelia, Authentik or oauth2-proxy
- [Cast speakers](docs/cast.md)
- [Backups](docs/backup.md): what's kept by itself, making and restoring a copy, going back a version
- [Upgrading](docs/upgrading.md) ([what changed](CHANGELOG.md)); [from "ytm"](docs/upgrading-from-ytm.md), its old name
- [The recommender](docs/recommender.md)
- [Privacy](docs/privacy.md): what leaves your server
- [FAQ](docs/faq.md)

## Development

`docker compose -f docker-compose.dev.yml up -d --build`, then open `http://127.0.0.1:18090`. Tests: `uv run
pytest`, `uv run pytest tests/smoke` against the dev stack, and `npm test` in `app/web`.

## Licence

[AGPL-3.0](LICENSE). If you run a modified Kassetto for other people, you must offer them its source.
