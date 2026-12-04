"""Shared state for the recommender: database, who is listening, text normalisation."""
import os, re, sqlite3, threading, unicodedata
from contextlib import closing

import backup
import config
DB = config.DB
OWNER = config.env("OWNER", "admin")
import contextvars
import people
USER = contextvars.ContextVar("user", default=OWNER)


def me():
    return USER.get()


def uw(row_user):
    """Your own data counts fully, circle-mates' at their circle's blend, everyone else's not at all (people.py)."""
    return people.peers(me()).get(row_user or OWNER, 0.0)


def mine_or_peers(rows, ucol):
    """Keep only rows from people whose data shapes my taste (weight > 0)."""
    P = people.peers(me())
    return [r for r in rows if (r[ucol] or OWNER) in P]
HALF_LIFE_DAYS = 45
W = {"complete": 1.0, "partial": 0.4, "skip": -1.0, "lb": 0.7}
LOCK = threading.Lock()


def db():
    c = sqlite3.connect(DB, timeout=10)
    c.execute("PRAGMA journal_mode=WAL")
    c.execute("PRAGMA synchronous=NORMAL")                    # safe with WAL; no fsync on every commit
    return c


def migrate_users(c):
    cols = lambda t: {r[1] for r in c.execute(f"PRAGMA table_info({t})")}
    for t in ("plays", "signals"):
        if t in {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")} and "user" not in cols(t):
            c.execute(f"ALTER TABLE {t} ADD COLUMN user TEXT DEFAULT '{OWNER}'")
    if "user" not in cols("prefs"):
        c.executescript(f"""
        CREATE TABLE prefs_u(user TEXT, video_id TEXT, title TEXT, artist TEXT, pref INTEGER, ts INTEGER,
                             PRIMARY KEY(user, video_id));
        INSERT INTO prefs_u SELECT '{OWNER}', video_id, title, artist, pref, ts FROM prefs;
        DROP TABLE prefs; ALTER TABLE prefs_u RENAME TO prefs;""")


# Schema version (PRAGMA user_version). Version 1 = the tables as created below (+ migrate_users, library.init,
# learn.init: idempotent, from before versioning). A schema change = a new function in MIGRATIONS and SCHEMA + 1;
# it runs once, in order, inside one transaction.
SCHEMA = 4


def _v2(c):
    """Off-policy evaluation: each pick's propensity and its ranking; the candidate sets of rankings."""
    cols = {r[1] for r in c.execute("PRAGMA table_info(impressions)")}
    for col, typ in (("prop", "REAL"), ("ranking", "INTEGER")):
        if col not in cols:
            c.execute(f"ALTER TABLE impressions ADD COLUMN {col} {typ}")
    c.executescript("""
        CREATE TABLE IF NOT EXISTS rankings(id INTEGER PRIMARY KEY, user TEXT, ts INTEGER, ctx TEXT, n INTEGER,
            b REAL, feats TEXT, cands TEXT);
        CREATE INDEX IF NOT EXISTS rankings_uts ON rankings(user, ts);""")


def _v3(c):
    """ListenBrainz similar recordings: YouTube song -> MusicBrainz recording, and the similar ones (caches)."""
    c.executescript("""
        CREATE TABLE IF NOT EXISTS yt_mbid(video_id TEXT PRIMARY KEY, mbid TEXT, ts INTEGER);
        CREATE TABLE IF NOT EXISTS lb_similar(mbid TEXT PRIMARY KEY, data TEXT, ts INTEGER);""")


def _v4(c):
    """People and circles in the database (they were /data/people.json): the tables, and that file imported."""
    people.create_tables(c)


MIGRATIONS = {1: lambda c: None, 2: _v2, 3: _v3, 4: _v4}


def migrate(c):
    v = c.execute("PRAGMA user_version").fetchone()[0]
    if v > SCHEMA:
        raise RuntimeError(f"the database is schema {v}, newer than this version of Kassetto ({SCHEMA}): "
                           "upgrade Kassetto or restore a backup")
    for n in range(v + 1, SCHEMA + 1):
        MIGRATIONS[n](c)
        c.execute(f"PRAGMA user_version = {n}")


def init():
    os.makedirs(os.path.dirname(DB) or ".", exist_ok=True)
    if os.path.exists(DB) and os.path.getsize(DB):              # an existing database: newer? older? (before any change)
        with closing(sqlite3.connect(DB, timeout=10)) as c:
            v = c.execute("PRAGMA user_version").fetchone()[0]
        if v > SCHEMA:
            raise RuntimeError(f"the database is schema {v}, newer than this version of Kassetto ({SCHEMA}): "
                               "upgrade Kassetto, or restore a backup made before the upgrade (python backup.py list)")
        if v < SCHEMA:
            backup.before_upgrade(DB, v)                         # a way back: backups/kassetto-upgrade-…-schema<v>.db
    with db() as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS plays(id INTEGER PRIMARY KEY, ts INTEGER, video_id TEXT, title TEXT, artist TEXT,
            album TEXT, duration INTEGER, played INTEGER, event TEXT, source TEXT, UNIQUE(source, ts, title, artist));
        CREATE INDEX IF NOT EXISTS plays_ts ON plays(ts);
        CREATE INDEX IF NOT EXISTS plays_vid ON plays(video_id);
        CREATE TABLE IF NOT EXISTS prefs(video_id TEXT PRIMARY KEY, title TEXT, artist TEXT, pref INTEGER, ts INTEGER);
        CREATE TABLE IF NOT EXISTS cf_map(mbid TEXT PRIMARY KEY, video_id TEXT, title TEXT, artist TEXT, ts INTEGER);
        CREATE TABLE IF NOT EXISTS kv(k TEXT PRIMARY KEY, v TEXT);
        CREATE TABLE IF NOT EXISTS lyrics(video_id TEXT PRIMARY KEY, data TEXT, ts INTEGER);
        CREATE TABLE IF NOT EXISTS signals(id INTEGER PRIMARY KEY, ts INTEGER, video_id TEXT, artist TEXT, kind TEXT,
            value REAL, hour INTEGER);
        CREATE INDEX IF NOT EXISTS signals_ts ON signals(ts);
        CREATE TABLE IF NOT EXISTS tracks(video_id TEXT PRIMARY KEY, title TEXT, artist TEXT, album TEXT, thumb TEXT, duration INTEGER);
        CREATE TABLE IF NOT EXISTS emb(video_id TEXT PRIMARY KEY, vec BLOB, model TEXT, ts INTEGER);
        CREATE TABLE IF NOT EXISTS emb_queue(video_id TEXT PRIMARY KEY, prio REAL, ts INTEGER, tries INTEGER DEFAULT 0);
        INSERT OR IGNORE INTO tracks(video_id, title, artist) SELECT video_id, title, artist FROM prefs WHERE title IS NOT NULL;
        INSERT OR IGNORE INTO tracks(video_id, title, artist, album, duration)
            SELECT video_id, title, artist, album, duration FROM plays WHERE video_id IS NOT NULL AND title IS NOT NULL;
        """)
        migrate_users(c)
    from . import learn                                          # impressions (the learning ranker)
    learn.init()
    with db() as c:
        migrate(c)
    people.finish_import()                                       # after the commit: people.json -> .imported


def norm(s):
    s = unicodedata.normalize("NFKD", (s or "").lower())
    s = "".join(ch for ch in s if not unicodedata.combining(ch)).replace("đ", "d")
    return re.sub(r"\s+", " ", re.sub(r"[^\w ]", " ", s)).strip()


def split_artists(a):
    parts = re.split(r",| & | x | feat\.? | ft\.? | và | and ", a or "", flags=re.I)   # "Soap&Skin" stays one artist
    return [p for p in (norm(x) for x in parts) if p]

def listen_weight(played, duration, event):
    """How much a listen says, from the share actually heard (not just complete/partial/skip)."""
    if not duration:
        return {"complete": 1.0, "partial": 0.3, "skip": -1.0}.get(event, 0)
    r = max(0.0, min(1.0, (played or 0) / duration))
    if r >= 0.8:
        return 1.0
    if (played or 0) < 10:
        return -1.2                                           # rejected in the first seconds
    if r < 0.3:
        return -0.6 + r                                       # gave it a chance, then left
    return 0.2 + (r - 0.3)                                    # most of it: mildly positive
