import pytest

from recsys import core


def version():
    with core.db() as c:
        return c.execute("PRAGMA user_version").fetchone()[0]


def test_fresh_database_is_at_the_current_schema(rs):
    assert version() == core.SCHEMA


def test_init_is_idempotent(rs):
    core.init()
    assert version() == core.SCHEMA


def test_migrations_run_once_in_order(rs, monkeypatch):
    ran = []
    n = core.SCHEMA
    monkeypatch.setattr(core, "SCHEMA", n + 2)
    monkeypatch.setattr(core, "MIGRATIONS", {**core.MIGRATIONS, n + 1: lambda c: ran.append(n + 1),
                                             n + 2: lambda c: ran.append(n + 2)})
    core.init()
    core.init()
    assert ran == [n + 1, n + 2] and version() == n + 2


def test_refuses_a_newer_database(rs):
    with core.db() as c:
        c.execute(f"PRAGMA user_version = {core.SCHEMA + 1}")
    with pytest.raises(RuntimeError, match="newer"):
        core.init()
