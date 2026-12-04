"""Run inside a released image (/app), after init_old.py: made-up listening for two made-up people, stored by that
version's own code (events.record, learn.log_impressions, library playlists), on a simulated clock. No real data."""
import json, random, sqlite3, sys, time

sys.path.insert(0, "/app")
T = [1_750_000_000.0]                                        # June 2025, then a day per session
time.time = lambda: T[0]

import library as lib  # noqa: E402
import numpy as np  # noqa: E402
import recommend  # noqa: E402,F401  (the shim sets the package up as the app does)
from recsys import core, events, learn  # noqa: E402

rng = random.Random(7)
SONGS = [{"videoId": f"fx{i:09d}", "title": f"Made-up song {i}", "artist": f"Artist {'ABCDEF'[i % 6]}",
          "album": f"Album {i % 5}", "duration": 150 + 7 * i} for i in range(40)]
ARMS = ["similar", "familiar", "discovery", "taste", "sound"]


def feats():
    return {k: round(rng.random(), 3) for k in learn.FEATURES}


def session(user, day):
    T[0] = 1_750_000_000.0 + day * 86400 + (3600 if user == "bob" else 0)
    picks = [{**s, "why": rng.choice(ARMS), "_score": round(rng.random(), 3), "_f": feats(), "_prop": 0.5}
             for s in rng.sample(SONGS, 6)]
    ranking = {"n": 6, "b": 0.1, "cands": [(s["videoId"], s["artist"], rng.choice(ARMS), s["videoId"], feats())
                                           for s in rng.sample(SONGS, 12)]}
    try:
        learn.log_impressions(picks, "autoplay", ranking)
    except TypeError:                                         # before off-policy logging (v0.2.0 and older)
        learn.log_impressions(picks, "autoplay")
    for p in picks:
        T[0] += 240
        ev = rng.choice(["complete", "complete", "partial", "skip"])
        played = {"complete": p["duration"], "partial": p["duration"] // 2, "skip": 12}[ev]
        events.record({k: p[k] for k in ("videoId", "title", "artist", "album", "duration")} |
                      {"event": ev, "played": played, "why": p["why"], "auto": True})
    events.record({**SONGS[day % 40], "event": "queue_add"})


for user in ("alice", "bob"):
    tok = core.USER.set(user)
    for day in range(12):
        session(user, day)
    for s in SONGS[:6] if user == "alice" else SONGS[10:14]:
        events.record({**s, "event": "like"})
    events.record({**SONGS[30], "event": "hide"})
    pid = lib.pl_create(f"{user.title()}'s made-up mix")
    lib.pl_add(pid, SONGS[:5] if user == "alice" else SONGS[20:23])
    lib.set_setting("fixture_setting", "kept")
    core.USER.reset(tok)

with sqlite3.connect(core.DB) as c:                          # what the embed service and lyrics would have stored
    v = np.random.default_rng(1).standard_normal((8, 512)).astype(np.float16)
    c.executemany("INSERT OR REPLACE INTO emb(video_id, vec, model, ts) VALUES(?,?,?,?)",
                  [(SONGS[i]["videoId"], v[i].tobytes(), "laion/clap-htsat-unfused", int(T[0])) for i in range(8)])
    c.execute("INSERT OR REPLACE INTO lyrics(video_id, data, ts) VALUES(?,?,?)",
              (SONGS[0]["videoId"], json.dumps({"plain": "la la la"}), int(T[0])))
print("filled", core.DB)
