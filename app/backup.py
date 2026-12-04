"""Backups of the database: consistent copies made while Kassetto runs (SQLite's online backup), in <data>/backups.

  python backup.py                   a copy now: backups/kassetto-manual-<date>-<time>.db
  python backup.py list              the copies there, with their date, size and schema
  python backup.py restore FILE      put a copy back, with Kassetto stopped (the database it replaces is kept
                                     as backups/kassetto-before-restore-….db); --force skips the "is it running" check

In Docker: `docker compose exec kassetto python backup.py` (while it runs); a restore: `docker compose stop kassetto`,
`docker compose run --rm kassetto python backup.py restore /data/backups/<file>`, `docker compose start kassetto`.

Made by themselves: before a database upgrade (kassetto-upgrade-…-schema<N>.db, the last 3 kept: a newer Kassetto
can be rolled back with them) and once a day (kassetto-daily-…, KASSETTO_BACKUPS days kept, default 7; 0 = off).
The audio cache isn't backed up: it's downloaded again when needed. Doesn't import the recommender at load."""
import glob, os, sqlite3, sys, time

from config import DB, env

DAILY = int(env("BACKUPS", "7"))                    # daily copies kept; 0 = no daily copies
UPGRADES = 3                                        # copies made before an upgrade, kept
ALIVE = "server:alive"                              # kv: when the server last said it runs (0 = stopped cleanly)


def _schema(path):
    with sqlite3.connect(f"file:{path}?mode=ro", uri=True) as c:
        return c.execute("PRAGMA user_version").fetchone()[0]


def copy(src, dest):
    """A consistent copy of the database src (even while it's written to) at dest, checked; atomic."""
    os.makedirs(os.path.dirname(dest) or ".", exist_ok=True)
    tmp = dest + ".part"
    if os.path.exists(tmp):
        os.remove(tmp)
    s, d = sqlite3.connect(src, timeout=30), sqlite3.connect(tmp)
    try:
        s.backup(d)
        if d.execute("PRAGMA quick_check").fetchone()[0] != "ok":
            raise RuntimeError(f"the copy of {src} failed its check")
    finally:
        s.close(); d.close()
    os.replace(tmp, dest)
    return dest


def folder(db=None):
    """Where the copies go: KASSETTO_BACKUP_DIR, else backups/ beside the database."""
    return env("BACKUP_DIR") or os.path.join(os.path.dirname(os.path.abspath(db or DB)), "backups")


def _name(kind, db, extra=""):
    return os.path.join(folder(db), f"kassetto-{kind}-{time.strftime('%Y%m%d-%H%M%S')}{extra}.db")


def prune(kind, keep, db=None):
    """Only the newest `keep` copies of this kind stay."""
    old = sorted(glob.glob(os.path.join(folder(db), f"kassetto-{kind}-*.db")))
    for f in old[:max(0, len(old) - keep)]:
        os.remove(f)


def make(kind="manual", db=None, extra=""):
    return copy(db or DB, _name(kind, db, extra))


def before_upgrade(db, schema):
    """The database as it was before an upgrade from `schema` (recsys.core.init calls it before changing anything)."""
    out = make("upgrade", db, f"-schema{schema}")
    prune("upgrade", UPGRADES, db)
    return out


def daily(db=None):
    """Once a day (the server asks every hour): today's copy if there isn't one yet; the oldest go."""
    if DAILY <= 0 or not os.path.exists(db or DB):
        return None
    if glob.glob(os.path.join(folder(db), f"kassetto-daily-{time.strftime('%Y%m%d')}-*.db")):
        return None
    out = make("daily", db)
    prune("daily", DAILY, db)
    return out


def alive(db=None, ts=None):
    """The server's heartbeat (every minute; 0 when it stops): a restore refuses while it's recent."""
    with sqlite3.connect(db or DB, timeout=10) as c:
        c.execute("CREATE TABLE IF NOT EXISTS kv(k TEXT PRIMARY KEY, v TEXT)")
        c.execute("INSERT OR REPLACE INTO kv VALUES(?, ?)", (ALIVE, str(int(time.time() if ts is None else ts))))


def running(db=None):
    """Seems to run: its heartbeat is less than 3 minutes old."""
    try:
        with sqlite3.connect(f"file:{db or DB}?mode=ro", uri=True) as c:
            r = c.execute("SELECT v FROM kv WHERE k=?", (ALIVE,)).fetchone()
    except sqlite3.Error:
        return False
    return bool(r) and time.time() - float(r[0] or 0) < 180


def check(path):
    """A file fit to restore: a Kassetto database, intact, not newer than this Kassetto. Returns its schema."""
    from recsys.core import SCHEMA
    if not os.path.isfile(path):
        raise SystemExit(f"no such file: {path}")
    try:
        with sqlite3.connect(f"file:{path}?mode=ro", uri=True) as c:
            ok = c.execute("PRAGMA quick_check").fetchone()[0]
            tables = {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            v = c.execute("PRAGMA user_version").fetchone()[0]
    except sqlite3.Error as e:
        raise SystemExit(f"{path} isn't a database Kassetto can read: {e}")
    if ok != "ok":
        raise SystemExit(f"{path} is damaged (quick_check: {ok})")
    if "plays" not in tables:
        raise SystemExit(f"{path} isn't a Kassetto database (no plays table)")
    if v > SCHEMA:
        raise SystemExit(f"{path} is schema {v}, newer than this Kassetto ({SCHEMA}): restore it with a newer version")
    return v


def restore(path, force=False, db=None):
    """Put the copy at path back as the database; the current one is kept as a before-restore copy first."""
    db = db or DB
    v = check(path)
    if not force and os.path.exists(db) and running(db):
        raise SystemExit("Kassetto seems to be running (it said so less than 3 minutes ago): stop it first "
                         "(docker compose stop kassetto), or add --force if it isn't")
    kept = make("before-restore", db) if os.path.exists(db) else None
    for f in (db, db + "-wal", db + "-shm"):
        if os.path.exists(f):
            os.remove(f)
    copy(path, db)
    alive(db, 0)
    return v, kept


def listing(db=None):
    rows = []
    for f in sorted(glob.glob(os.path.join(folder(db), "kassetto-*.db"))):
        try:
            v = _schema(f)
        except sqlite3.Error:
            v = "?"
        rows.append((f, os.path.getsize(f), v))
    return rows


def main(args):
    if not args:
        print(make())
    elif args[0] == "list":
        rows = listing()
        for f, size, v in rows:
            print(f"{os.path.basename(f)}  {size / 1e6:.1f} MB  schema {v}")
        if not rows:
            print(f"no backups in {folder()}")
    elif args[0] == "restore" and len(args) >= 2:
        v, kept = restore(args[1], "--force" in args)
        print(f"restored {args[1]} (schema {v}) as {DB}" + (f"; the database it replaced: {kept}" if kept else ""))
        print("start Kassetto again; it upgrades the copy if it's from an older version")
    else:
        print(__doc__)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
