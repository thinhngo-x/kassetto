"""Your devices: what each of them plays (Home: "Playing on …", continue here; same SQLite file as the recommender).
Each browser / installed app reports its player: the song and the queue around it, the position, playing or not,
when that changes and every 20 s while playing (web/src/lib/player.svelte.ts). Only the person's own devices see it.
A device that casts isn't listed: the speaker is, reported by the server (server/cast.py speaker_device)."""
import json
import re
import time

import recommend as rec


def init():
    with rec.db() as c:
        c.execute("""CREATE TABLE IF NOT EXISTS devices(user TEXT, id TEXT, name TEXT, ts INTEGER, state TEXT, cmd TEXT,
                                                       PRIMARY KEY(user, id))""")


DEVICE_DAYS = 30                       # a device not heard from for this long is forgotten
DEVICE_LIVE = 75                       # s: playing and heard from within this -> "playing now"
SONG_KEYS = ("videoId", "title", "artist", "album", "thumb", "duration", "auto", "why", "because")
VID = re.compile(r"[\w-]{11}")


def _device_song(t):
    return {k: t[k] for k in SONG_KEYS if isinstance(t, dict) and t.get(k) not in (None, "")} if isinstance(t, dict) else None


def device_put(user, dev, name, state):
    """Store what a device plays. -> a command waiting for it ("pause") or None (handed over once)."""
    q = [s for s in (_device_song(t) for t in (state.get("queue") or [])[:60]) if s and s.get("videoId")]
    st = {"queue": q, "idx": max(0, min(int(state.get("idx") or 0), max(0, len(q) - 1))),
          "pos": max(0.0, float(state.get("pos") or 0)), "dur": max(0.0, float(state.get("dur") or 0)),
          "playing": bool(state.get("playing")), "cast": (str(state["cast"])[:60] if state.get("cast") else None),
          # the radio session goes with it: what already played (not again) and whether autoplay keeps it going
          "played": [v for v in (state.get("played") or [])[-200:] if isinstance(v, str) and VID.fullmatch(v)][-100:],
          "autoplay": bool(state["autoplay"]) if "autoplay" in state else None}
    now = int(time.time())
    with rec.LOCK, rec.db() as c:
        r = c.execute("SELECT cmd FROM devices WHERE user=? AND id=?", (user, dev)).fetchone()
        c.execute("INSERT INTO devices(user, id, name, ts, state, cmd) VALUES(?,?,?,?,?,NULL) ON CONFLICT(user, id)"
                  " DO UPDATE SET name=excluded.name, ts=excluded.ts, state=excluded.state, cmd=NULL",
                  (user, dev, (name or "A device")[:60], now, json.dumps(st)))
        c.execute("DELETE FROM devices WHERE ts < ?", (now - DEVICE_DAYS * 86400,))
    return r[0] if r else None


def devices(user, exclude=None):
    """The person's other devices, most recent first: {id, name, ts, live, playing, cast, song, pos, dur, idx, queue}.
    pos is where the song is now (counted on from the last report while it plays)."""
    now = time.time()
    with rec.db() as c:
        rows = c.execute("SELECT id, name, ts, state FROM devices WHERE user=? AND id != ? ORDER BY ts DESC",
                         (user, exclude or "")).fetchall()
    out = []
    for dev, name, ts, state in rows:
        st = json.loads(state or "{}")
        q = st.get("queue") or []
        if not q or st.get("cast"):                              # casting: the speaker is shown as its own device
            continue
        live = st.get("playing") and now - ts < DEVICE_LIVE
        pos = st.get("pos", 0) + (now - ts if live else 0)
        if st.get("dur"):
            pos = min(pos, st["dur"])
        out.append({"id": dev, "name": name, "ts": ts, "live": bool(live), "playing": bool(st.get("playing")),
                    "cast": st.get("cast"), "song": q[st.get("idx", 0)], "pos": round(pos, 1), "dur": st.get("dur", 0),
                    "idx": st.get("idx", 0), "queue": q, "played": st.get("played") or [], "autoplay": st.get("autoplay")})
    return out


def device_cmd(user, dev, cmd):
    """Leave a command for one of the person's devices (it gets it with its next report). -> found?"""
    with rec.LOCK, rec.db() as c:
        return c.execute("UPDATE devices SET cmd=? WHERE user=? AND id=?", (cmd, user, dev)).rowcount > 0
