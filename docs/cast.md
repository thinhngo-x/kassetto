# Playing on a speaker (Chromecast / Google Home / Nest)

Kassetto can hand the queue to a Cast speaker. The speaker fetches the audio from Kassetto itself (no YouTube app,
no ads), and a small player process on the server feeds it song by song, so the music keeps going when you close
the page.

## Set up

1. **Let Kassetto see the speakers.** They announce themselves with mDNS, which doesn't cross Docker's default
   network. Either start it with the host's network, using the second compose file that comes with Kassetto:

   ```sh
   curl -fsSLO https://raw.githubusercontent.com/thinhngo-x/kassetto/main/docker-compose.cast.yml
   docker compose -f docker-compose.yml -f docker-compose.cast.yml up -d       # (+ --profile embed)
   ```

   (the app then listens on the host's ports 8090 / 8091, or `KASSETTO_PORT` / `KASSETTO_AUDIO_PORT`, at
   `KASSETTO_BIND`), or skip discovery and give the speaker's address: `KASSETTO_SPEAKER=192.168.1.50` (optional
   display name: `KASSETTO_SPEAKER_NAME`).
2. **Pick it:** Settings → Speaker → *Find speakers* (owner only). Everyone allowed to use it then gets a cast
   button in the player.
3. **Let the speaker reach the audio port.** The speaker downloads from port **8091** of your server, so that port
   must be reachable from the speaker's network. With `docker-compose.cast.yml` Kassetto works out the address itself.
   Behind Docker's NAT (or a reverse proxy) set it: `KASSETTO_STREAM_BASE=http://192.168.1.10:8091`.

Port 8091 serves the speaker only: its URLs are signed (see [sign-in.md](sign-in.md#the-audio-port-8091)). Don't
expose it to the internet.

## Who can use it

With circles, the circle marked *speaker* owns it (Settings → People): its members can cast, and wake-up music
follows its taste. Without a speaker circle, everyone can.

## Also there

- **On your other devices:** while something plays on the speaker, Home on your phones and computers shows it
  ("Playing on Kitchen speaker · started by …", from the server, even when the phone that started it is closed),
  with *Pause there* and *Play here* (takes the queue over at the same second and stops the speaker).
- **Volume:** while casting, the player's volume slider and mute button set the speaker's own volume (on a phone:
  the slider in the full player; a web page can't send the phone's volume buttons to the speaker). Changes made on
  the speaker or in Google Home show up in the slider within a few seconds.
- **Speaker tuning** (Settings): even loudness, an EQ for small speakers, mono mix, gentle compression. Needs the
  embed service (it renders the tuned files with ffmpeg).
- **Sleep timer:** fades out and stops on the speaker, even with the page closed.
