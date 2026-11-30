"""Made-up listening for the README screenshots: two invented people (Alex, the owner, and Sam), a few weeks' worth of
plays of well-known songs, likes and a playlist. Runs *inside* the demo install's container (run.sh:
`docker compose -f compose.yml exec -T kassetto python - < seed.py`), against its API and its database in memory.

The plays go through the API (as the player sends them); between rounds everything recorded so far is moved a few
days back in the database, so the history spans weeks (stats, "on repeat", time decay). The songs' metadata (cover
included) goes into `tracks`, as browsing would have put it there. It refuses to run on a database that already
has plays: never anything but a fresh demo install. Standard library only."""
import json
import os
import random
import sqlite3
import sys
import urllib.parse
import urllib.request

URL = os.environ.get("KASSETTO_URL", "http://127.0.0.1:8090").rstrip("/")
DB = os.environ.get("KASSETTO_DB", "/data/kassetto.db")

ALEX = [  # (artist, title): French house, funk, neo-soul, dream pop
    ("Daft Punk", "Get Lucky"), ("Daft Punk", "Something About Us"), ("Phoenix", "Lisztomania"), ("Justice", "D.A.N.C.E."),
    ("Parcels", "Tieduprightnow"), ("Kaytranada", "Glowed Up"), ("Anderson .Paak", "Come Down"), ("Vulfpeck", "Dean Town"),
    ("Tom Misch", "Disco Yes"), ("Men I Trust", "Show Me How"), ("Kali Uchis", "Telepatía"),
    ("Jamiroquai", "Virtual Insanity"), ("Chromeo", "Jealous"), ("Jungle", "Busy Earnin'"), ("Khruangbin", "Time (You and I)"),
    ("Erykah Badu", "On & On"), ("D'Angelo", "Brown Sugar"), ("Thundercat", "Them Changes"), ("Air", "La femme d'argent"),
    ("Breakbot", "Baby I'm Yours"),
]
SAM = [("Phoebe Bridgers", "Motion Sickness"), ("Mitski", "Nobody"), ("Big Thief", "Not"),
       ("Japanese Breakfast", "Be Sweet"), ("Alvvays", "Dreams Tonite"), ("Khruangbin", "Time (You and I)")]
LIKED = {"Get Lucky", "Show Me How", "Dean Town", "Come Down", "Tieduprightnow", "Them Changes"}


def call(path, data=None, user=None, method=None):
    req = urllib.request.Request(URL + path, method=method or ("POST" if data is not None else "GET"))
    if data is not None:
        req.data = json.dumps(data).encode()
        req.add_header("Content-Type", "application/json")
    if user:
        req.add_header("Remote-User", user)
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read() or b"null")


def find(artist, title, user):
    """The first song by that artist (YouTube's top result for a title can be another song of the same name)."""
    for s in call("/api/search?" + urllib.parse.urlencode({"q": f"{artist} {title}"}), user=user):
        if s.get("type") == "song" and s.get("videoId") and artist.lower() in (s.get("artist") or "").lower():
            return s
    print("not found:", artist, title, file=sys.stderr)


def back(dbpath, days):
    """Everything recorded so far, `days` days earlier (plus up to half a day, so plays don't all share a time)."""
    with sqlite3.connect(dbpath, timeout=30) as c:
        for t in ("plays", "signals", "prefs", "impressions"):
            c.execute(f"UPDATE {t} SET ts = ts - ? - abs(random()) % 43200", (days * 86400,))
        c.execute("UPDATE signals SET hour = CAST(strftime('%H', ts, 'unixepoch') AS INTEGER)")


def known(dbpath, songs):
    """What browsing would have taught the server about these songs (the Library shows covers from here)."""
    with sqlite3.connect(dbpath, timeout=30) as c:
        c.executemany("INSERT OR REPLACE INTO tracks(video_id, title, artist, album, thumb, duration) VALUES(?,?,?,?,?,?)",
                      [(s["videoId"], s.get("title"), s.get("artist"), s.get("album"), s.get("thumb"), s.get("duration"))
                       for s in songs])


def listen(user, queries, rounds, dbpath):
    rnd = random.Random(7)
    songs = [s for s in (find(a, t, user) for a, t in queries) if s]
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
    dbpath = DB
    me = call("/api/me")
    if me.get("user") != "alex":
        sys.exit(f"expected the demo install, whose owner is 'alex' (got {me.get('user')!r}); see the docstring")
    with sqlite3.connect(f"file:{dbpath}?mode=ro", uri=True) as c:
        if c.execute("SELECT count(*) FROM plays").fetchone()[0]:
            sys.exit(f"{dbpath} already has plays: seed.py only fills a fresh demo install")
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
    known(dbpath, alex)                                          # last: recording plays rewrites tracks
    print("seeded:", len(alex), "songs for Alex, playlist", pl)


if __name__ == "__main__":
    main()
