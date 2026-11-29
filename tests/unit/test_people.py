"""people.json checked when it's read (people.py PeopleFile): defaults filled in, unknown fields kept, a bad file
stops the start with the reason, a bad edit while running keeps the last good version."""
import json
import os

import pytest

import people


def write(raw, bump=0):
    with open(people.PATH, "w") as f:
        f.write(raw if isinstance(raw, str) else json.dumps(raw))
    t = os.path.getmtime(people.PATH) + bump
    os.utime(people.PATH, (t, t))                                  # a new mtime: cfg() reads it again


def test_defaults_filled_in_and_unknown_fields_kept(rs):
    write({"owner": "tester", "people": {"tester": {"joined": 123, "note": "mine"}},
           "circles": {"home": {"members": ["tester"]}}}, bump=5)
    c = people.cfg()
    assert c["circles"]["home"] == {"members": ["tester"], "blend": 0.0, "speaker": False, "concerts": False}
    assert c["people"]["tester"] == {"joined": 123, "note": "mine"}            # kept as written
    assert c["concerts"]["radius_km"] == 150
    assert people.name("tester") == "tester"


def test_a_bad_file_stops_the_start_with_the_reason(rs, monkeypatch):
    write({"circles": {"home": {"blend": 2}}}, bump=5)
    monkeypatch.setitem(people._C, "cfg", None)                    # as at start: nothing good loaded yet
    with pytest.raises(SystemExit) as e:
        people.cfg()
    assert "blend" in str(e.value)


@pytest.mark.parametrize("edit", [{"circles": {"home": {"members": "tester"}}}, '{"people": {"tester": '])
def test_a_bad_edit_while_running_keeps_the_last_good_one(rs, capsys, edit):
    good = people.cfg()
    write(edit, bump=10)
    assert people.cfg() == good
    assert "keeping the last good version" in capsys.readouterr().err
    people.cfg()
    assert capsys.readouterr().err == ""                           # said once, not on every request


def test_save_writes_the_checked_form(rs):
    c = people.cfg()
    c["circles"]["new"] = {"members": ["tester"], "blend": 0.5}
    people.save(c)
    assert json.load(open(people.PATH))["circles"]["new"]["speaker"] is False
