"""Upgrading from every released database: tests/fixtures/upgrade/v<version>.sql, made by each release's own code
(tools/upgrade-fixtures/make.sh, made-up listening of two made-up people). After the app's startup on it: the current
schema, nothing lost, a backup of the database as it was, people imported, and the app's main reads work."""
import glob, os, shutil, sqlite3
from contextlib import closing
from pathlib import Path

import pytest

import backup
import devices
import library as lib
import people
import recommend as rec
import spotify as sp
from recsys import core, evaluate, learn, report

FIX = Path(__file__).parent.parent / "fixtures" / "upgrade"
VERSIONS = sorted(p.stem for p in FIX.glob("v*.sql"))
KEPT = ["plays", "prefs", "signals", "impressions", "pl", "pl_tracks", "emb", "lyrics", "rankings"]


def counts(db, only=None):
    """Rows per table kept (those of `only`, a previous count, when given: an upgrade adds empty tables)."""
    with closing(sqlite3.connect(db)) as c:
        tables = {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        return {t: c.execute(f"SELECT count(*) FROM {t}").fetchone()[0] for t in KEPT
                if t in tables and (only is None or t in only)}


def schema(db):
    with closing(sqlite3.connect(db)) as c:
        return c.execute("PRAGMA user_version").fetchone()[0]


def start():
    """What the server does with the database when it starts (server/main.py on_start)."""
    rec.init(); lib.init(); devices.init(); sp.init()


@pytest.fixture(params=VERSIONS)
def old(request, tmp_path, monkeypatch):
    db = str(tmp_path / "kassetto.db")
    with closing(sqlite3.connect(db)) as c:
        c.executescript((FIX / f"{request.param}.sql").read_text())
    shutil.copy(FIX / "people-madeup.json", tmp_path / "people.json")
    monkeypatch.setattr(core, "DB", db)
    monkeypatch.setattr(people, "PATH", str(tmp_path / "people.json"))
    monkeypatch.delenv("KASSETTO_BACKUP_DIR", raising=False)
    people.forget_cache()
    yield request.param, db
    people.forget_cache()


def test_fixtures_cover_every_released_schema():
    assert {"v0.1.1", "v0.2.5", "v0.3.0"} <= set(VERSIONS)


def test_upgrade_keeps_everything_and_backs_up_first(old):
    version, db = old
    was, before = schema(db), counts(db)
    start()
    assert schema(db) == core.SCHEMA
    assert counts(db, before) == before                                  # nothing lost (nor added: tracks aren't counted)
    copies = glob.glob(os.path.join(os.path.dirname(db), "backups", "kassetto-upgrade-*.db"))
    if was < core.SCHEMA:
        assert len(copies) == 1 and copies[0].endswith(f"-schema{was}.db")
        assert schema(copies[0]) == was and counts(copies[0]) == before   # the way back, as it was
    else:
        assert copies == []
    start()                                                      # the next start: nothing more
    assert schema(db) == core.SCHEMA and counts(db, before) == before
    assert len(glob.glob(os.path.join(os.path.dirname(db), "backups", "*.db"))) == len(copies)


def test_people_survive_the_upgrade(old):
    start()
    cfg = people.cfg()
    assert cfg["owner"] == "alice" and set(cfg["people"]) >= {"alice", "bob"}
    assert set(cfg["circles"]["home"]["members"]) == {"alice", "bob"}


def test_the_app_reads_the_upgraded_data(old):
    start()
    tok = core.USER.set("alice")
    try:
        likes = [v for v, p in rec.prefs().items() if p == 1]
        assert len(likes) == 6
        mine = lib.pl_list()
        assert len(mine) == 1 and len(lib.pl_get(mine[0]["id"])["tracks"]) == 5
        assert lib.setting("fixture_setting") == "kept"
        assert report.stats()
        learn.refit()                                            # the ranker learns from the old outcomes
        w, fits = learn.weights()
        assert fits > 0 and all(v == v for v in w.values())     # learned from them; numbers, no NaN
        assert learn.report()
        evaluate.measure("alice")                                # old impressions, old feature names
    finally:
        core.USER.reset(tok)


def test_a_backup_restores_after_a_failed_upgrade(old, monkeypatch):
    """The way back: a newer version's database can't be opened by this one; the copy made before works."""
    version, db = old
    was, before = schema(db), counts(db)
    if was == core.SCHEMA:
        pytest.skip("already at the current schema: no upgrade, no copy")
    start()
    copy = glob.glob(os.path.join(os.path.dirname(db), "backups", "kassetto-upgrade-*.db"))[0]
    with closing(sqlite3.connect(db)) as c:                      # as if a newer Kassetto had run
        c.execute(f"PRAGMA user_version = {core.SCHEMA + 1}")
        c.commit()
    with pytest.raises(RuntimeError, match="newer"):
        start()
    backup.restore(copy, db=db)
    assert schema(db) == was and counts(db, before) == before
    start()
    assert schema(db) == core.SCHEMA and counts(db, before) == before
