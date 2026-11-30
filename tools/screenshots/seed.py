"""Made-up listening for the README screenshots: two invented people (Alex, the owner, and Sam), a few weeks' worth of
plays of well-known songs, likes and a playlist, sent through the API of a *fresh* dev stack. Never point it at a
real install: it adds plays to whoever the server takes you for.

    KASSETTO_DEV_DATA=./demo-data KASSETTO_DEV_OWNER=alex KASSETTO_LOCATION=US docker compose -f docker-compose.dev.yml up -d --build
    python3 tools/screenshots/seed.py demo-data/kassetto.db   # http://127.0.0.1:18090 (KASSETTO_URL to change it)
The plays go through the API (as the player sends them); between rounds everything recorded so far is moved a few
days back in the demo database, so the history spans weeks (stats, "on repeat", time decay). Standard library only.
Then the pictures: shoot.js; afterwards the dev stack as usual (without these variables), and demo-data can go."""
import json
import os
import random
import sqlite3
import sys
import urllib.parse
import urllib.request

URL = os.environ.get("KASSETTO_URL", "http://127.0.0.1:18090").rstrip("/")

ALEX = [  # French house, funk, neo-soul, city pop
    "Daft Punk Get Lucky", "Daft Punk Something About Us", "Phoenix Lisztomania", "Justice D.A.N.C.E.",
    "Parcels Tieduprightnow", "Kaytranada Glowed Up", "Anderson .Paak Come Down", "Vulfpeck Dean Town",
    "Tom Misch Disco Yes", "Mariya Takeuchi Plastic Love", "Tatsuro Yamashita Ride on Time", "Jamiroquai Virtual Insanity",
    "Chromeo Jealous", "Jungle Busy Earnin'", "Khruangbin Time (You and I)", "Erykah Badu On & On",
    "D'Angelo Brown Sugar", "Thundercat Them Changes", "Air La femme d'argent", "Breakbot Baby I'm Yours",
]
SAM = ["Phoebe Bridgers Motion Sickness", "Mitski Nobody", "Big Thief Not", "Japanese Breakfast Be Sweet",
       "Alvvays Dreams Tonite", "Khruangbin Time (You and I)"]
LIKED = {"Get Lucky", "Plastic Love", "Dean Town", "Come Down", "Tieduprightnow", "Them Changes"}


def call(path, data=None, user=None, method=None):
    req = urllib.request.Request(URL + path, method=method or ("POST" if data is not None else "GET"))
    if data is not None:
        req.data = json.dumps(data).encode()
        req.add_header("Content-Type", "application/json")
    if user:
        req.add_header("Remote-User", user)
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read() or b"null")


def find(q, user):
    for s in call("/api/search?" + urllib.parse.urlencode({"q": q}), user=user):
        if s.get("type") == "song" and s.get("videoId"):
            return s
    print("not found:", q, file=sys.stderr)


def back(dbpath, days):
    """Everything recorded so far, `days` days earlier (plus up to half a day, so plays don't all share a time)."""
    with sqlite3.connect(dbpath, timeout=30) as c:
        for t in ("plays", "signals", "prefs", "impressions"):
            c.execute(f"UPDATE {t} SET ts = ts - ? - abs(random()) % 43200", (days * 86400,))
        c.execute("UPDATE signals SET hour = CAST(strftime('%H', ts, 'unixepoch') AS INTEGER)")


def listen(user, queries, rounds, dbpath):
    rnd = random.Random(7)
    songs = [s for s in (find(q, user) for q in queries) if s]
    for _ in range(rounds):
        back(dbpath, 5)
        for s in rnd.sample(songs, k=len(songs)):
            d = s.get("duration") or 200
            song = {k: s.get(k) for k in ("videoId", "title", "artist", "album", "duration")}
            if rnd.random() < 0.12:                              # a few real skips
                call("/api/event", {**song, "event": "skip", "played": 20}, user)
            else:
                call("/api/event", {**song, "event": "complete", "played": d}, user)
    return songs


def main():
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    dbpath = sys.argv[1]
    me = call("/api/me")
    if me.get("user") != "alex":
        sys.exit(f"expected a fresh demo stack whose owner is 'alex' (got {me.get('user')!r}); see the docstring")
    alex = listen("alex", ALEX, 6, dbpath)
    listen("sam", SAM, 3, dbpath)
    for s in alex:
        if any(t in s["title"] for t in LIKED):
            call("/api/event", {**{k: s.get(k) for k in ("videoId", "title", "artist", "album", "duration")},
                                "event": "like"}, "alex")
    pl = call("/api/myplaylists", {"name": "Sunday morning", "songs": alex[8:16]}, "alex")
    call("/api/people", {"people": {"alex": {"name": "Alex"}, "sam": {"name": "Sam"}},
                         "circles": {"home": {"name": "Home", "members": ["alex", "sam"], "blend": 0.2,
                                              "speaker": True}}}, "alex", method="PUT")
    print("seeded:", len(alex), "songs for Alex, playlist", pl)


if __name__ == "__main__":
    main()
