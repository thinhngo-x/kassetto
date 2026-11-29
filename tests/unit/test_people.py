"""People and circles in the database (people.py): the old people.json imported by the schema-4 upgrade, defaults
for a new install, one-row registration, changes from another process seen, export / import / check."""
import json
import os
import sqlite3

import pytest

import people
from recsys import core


def fresh_db(tmp_path, monkeypatch, file=None):
    """A database from before schema 4 (no people tables), with or without an old people.json; then the upgrade."""
    monkeypatch.setattr(core, "DB", str(tmp_path / "old.db"))
    monkeypatch.setattr(people, "PATH", str(tmp_path / "people.json"))
    if file is not None:
        with open(people.PATH, "w") as f:
            f.write(file if isinstance(file, str) else json.dumps(file))
    with sqlite3.connect(core.DB) as c:                            # an install at schema 3
        c.execute("CREATE TABLE kv(k TEXT PRIMARY KEY, v TEXT)"); c.execute("PRAGMA user_version = 3")
    people.forget_cache()
    core.init()


OLD = {"owner": "anna", "people": {"anna": {"name": "Anna", "listenbrainz": {"user_env": "LB_U", "token_env": "LB_T"},
                                            "note": "kept"},
                                   "ben": {"name": "Ben", "scrobble_as": "anna", "joined": 123}},
       "circles": {"home": {"name": "Home", "members": ["anna", "ben"], "blend": 0.6, "speaker": True, "concerts": True,
                            "colour": "blue"}},
       "concerts": {"city": "Lyon", "lat": 45.7, "lon": 4.8, "radius_km": 100}, "comment": "hand-written"}


def test_the_upgrade_imports_people_json_and_renames_it(tmp_path, monkeypatch):
    fresh_db(tmp_path, monkeypatch, OLD)
    c = people.cfg()
    assert c["owner"] == "anna" and people.name("ben") == "Ben"
    assert c["people"]["anna"]["listenbrainz"] == {"user_env": "LB_U", "token_env": "LB_T"}
    assert c["people"]["anna"]["note"] == "kept" and c["circles"]["home"]["colour"] == "blue"   # unknown fields kept
    assert c["circles"]["home"]["members"] == ["anna", "ben"] and c["concerts"]["city"] == "Lyon"
    assert c["comment"] == "hand-written"
    assert people.peers("ben") == {"ben": 1.0, "anna": 0.6} and people.can_cast("ben")
    assert not os.path.exists(people.PATH) and os.path.exists(people.PATH + ".imported")
    with core.db() as d:
        assert d.execute("PRAGMA user_version").fetchone()[0] == core.SCHEMA


def test_an_old_file_that_doesnt_fit_stops_the_upgrade(tmp_path, monkeypatch):
    with pytest.raises(SystemExit) as e:
        fresh_db(tmp_path, monkeypatch, {"circles": {"home": {"blend": 2}}})
    assert "blend" in str(e.value)
    assert os.path.exists(people.PATH)                             # left as it was, to fix
    with core.db() as d:
        assert d.execute("PRAGMA user_version").fetchone()[0] == 3  # nothing half done


def test_a_new_install_gets_the_first_household(tmp_path, monkeypatch):
    fresh_db(tmp_path, monkeypatch)
    c = people.cfg()
    assert c["owner"] == people.OWNER_ENV and c["circles"]["home"]["speaker"]


def test_register_adds_one_person_and_takes_the_proxys_name(rs):
    people.register("newbie")
    assert people.cfg()["people"]["newbie"]["name"] == "newbie" and people.cfg()["people"]["newbie"]["joined"] > 0
    people.register("newbie", "New Person")
    assert people.name("newbie") == "New Person"
    people.register("newbie", "Another Name")                      # a real name stays
    assert people.name("newbie") == "New Person"


def test_save_checks(rs):
    with pytest.raises(Exception):
        people.save({"circles": {"x": {"members": "not a list"}}})
    c = people.cfg()
    c["circles"]["new"] = {"members": ["tester"], "blend": 0.5}
    people.save(c)
    assert people.cfg()["circles"]["new"] == {"members": ["tester"], "blend": 0.5, "speaker": False, "concerts": False}


def test_a_change_by_another_process_is_seen(rs, monkeypatch):
    people.cfg()
    with core.db() as d:                                           # e.g. `python people.py import` meanwhile
        d.execute("UPDATE people SET name='Renamed' WHERE id='tester'"); people._bump(d)
    monkeypatch.setitem(people._C, "checked", 0.0)                 # a second later
    assert people.name("tester") == "Renamed"


def test_export_import_check(rs, tmp_path):
    out = tmp_path / "export.json"
    people._cli(["export", str(out)])
    data = json.loads(out.read_text())
    data["people"]["tester"]["name"] = "Edited by hand"
    out.write_text(json.dumps(data))
    assert "fits" in people._cli(["check", str(out)])
    people._cli(["import", str(out)])
    assert people.name("tester") == "Edited by hand"
    out.write_text('{"circles": {"x": {"blend": "half"}}}')
    with pytest.raises(Exception):
        people._cli(["import", str(out)])
    assert people.name("tester") == "Edited by hand"               # a bad import changes nothing
