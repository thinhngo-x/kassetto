"""backup.py: consistent copies, the daily ones and their pruning, restore and its checks."""
import glob, os, sqlite3
from contextlib import closing

import pytest

import backup
from recsys import core


def plays(db):
    with closing(sqlite3.connect(db)) as c:
        return c.execute("SELECT count(*) FROM plays").fetchone()[0]


def add_play(n=1):
    with core.db() as c:
        c.executemany("INSERT INTO plays(ts, video_id, title, artist, event, source, user) VALUES(?,?,?,?,?,?,?)",
                      [(i, f"v{i}", "t", "a", "complete", "ytm", "tester") for i in range(n)])


def files(kind):
    return sorted(glob.glob(os.path.join(backup.folder(core.DB), f"kassetto-{kind}-*.db")))


def test_a_copy_while_the_database_is_open_has_everything(rs):
    add_play(5)
    keep = core.db()                                             # the app holds it open (WAL, uncheckpointed writes)
    try:
        out = backup.make(db=core.DB)
    finally:
        keep.close()
    assert os.path.dirname(out) == backup.folder(core.DB) and plays(out) == 5


def test_daily_once_a_day_and_only_the_last_ones_kept(rs, monkeypatch):
    monkeypatch.setattr(backup, "DAILY", 2)
    day = [20260101]
    monkeypatch.setattr(backup.time, "strftime", lambda f, *a: str(day[0]) if f == "%Y%m%d" else f"{day[0]}-120000")
    assert backup.daily(core.DB) and backup.daily(core.DB) is None   # a second time the same day: nothing
    for d in (20260102, 20260103):
        day[0] = d
        backup.daily(core.DB)
    assert [os.path.basename(f) for f in files("daily")] == ["kassetto-daily-20260102-120000.db",
                                                              "kassetto-daily-20260103-120000.db"]


def test_no_daily_copies_when_turned_off(rs, monkeypatch):
    monkeypatch.setattr(backup, "DAILY", 0)
    assert backup.daily(core.DB) is None and files("daily") == []


def test_restore_puts_the_copy_back_and_keeps_the_replaced_one(rs):
    add_play(3)
    copy = backup.make(db=core.DB)
    with core.db() as c:                                         # listened on after the copy
        c.execute("INSERT INTO plays(ts, video_id, title, artist, event, source, user) VALUES(99,'x','t','a','skip','ytm','tester')")
    v, kept = backup.restore(copy, db=core.DB)
    assert v == core.SCHEMA and plays(core.DB) == 3 and plays(kept) == 4
    assert not backup.running(core.DB)


def test_restore_waits_for_the_server_to_stop(rs, clock):
    copy = backup.make(db=core.DB)
    backup.alive(core.DB)                                        # the server said it runs, just now
    with pytest.raises(SystemExit, match="running"):
        backup.restore(copy, db=core.DB)
    clock.advance(600)                                           # it crashed 10 minutes ago
    backup.restore(copy, db=core.DB)
    backup.alive(core.DB)
    backup.restore(copy, force=True, db=core.DB)
    backup.alive(core.DB, 0)                                     # stopped cleanly
    backup.restore(copy, db=core.DB)


def test_restore_refuses_what_isnt_a_fit_copy(rs, tmp_path):
    newer = backup.make(db=core.DB)
    with closing(sqlite3.connect(newer)) as c:
        c.execute(f"PRAGMA user_version = {core.SCHEMA + 1}")
        c.commit()
    other = str(tmp_path / "other.db")
    with closing(sqlite3.connect(other)) as c:
        c.execute("CREATE TABLE x(a)")
        c.commit()
    junk = tmp_path / "junk.db"
    junk.write_bytes(b"not a database at all" * 100)
    for path, why in ((newer, "newer"), (other, "isn't a Kassetto"), (str(junk), "can read"),
                      (str(tmp_path / "missing.db"), "no such file")):
        with pytest.raises(SystemExit, match=why):
            backup.restore(path, db=core.DB)


def test_upgrade_copies_keep_the_last_three(rs):
    for v in range(5):
        backup.before_upgrade(core.DB, v)
    assert len(files("upgrade")) <= 3


def test_the_command_line(rs, capsys, monkeypatch):
    monkeypatch.setattr(backup, "DB", core.DB)
    assert backup.main([]) == 0
    assert backup.main(["list"]) == 0 and f"schema {core.SCHEMA}" in capsys.readouterr().out
    assert backup.main(["nonsense"]) == 2
