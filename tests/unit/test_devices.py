"""Your devices (library.py): what each one plays, seen from your other devices; pause requests; privacy."""
import pytest

import library as lib
from recsys import core

SONGS = [{"videoId": f"vid{i:08d}", "title": f"Song {i}", "artist": "A", "duration": 200, "auto": i > 0,
          "secret": "dropped"} for i in range(70)]


@pytest.fixture
def devs(rs, clock):
    lib.init()
    return clock


def state(playing=True, pos=30.0, queue=SONGS[:5]):
    return {"queue": queue, "idx": 0, "pos": pos, "dur": 200, "playing": playing, "cast": None}


def test_another_device_sees_what_plays(devs):
    lib.device_put("tester", "phone-1234", "Chrome on Android", state())
    assert lib.devices("tester", exclude="phone-1234") == []          # not yourself
    [d] = lib.devices("tester", exclude="laptop-5678")
    assert d["live"] and d["name"] == "Chrome on Android" and d["song"]["videoId"] == "vid00000000"
    assert d["pos"] == 30.0 and len(d["queue"]) == 5


def test_the_position_moves_on_while_it_plays_then_it_is_no_longer_live(devs):
    lib.device_put("tester", "phone-1234", "Phone", state())
    devs.advance(20)
    assert lib.devices("tester")[0]["pos"] == 50.0
    devs.advance(lib.DEVICE_LIVE)
    d = lib.devices("tester")[0]
    assert not d["live"] and d["pos"] == 30.0                         # a stale report: where it was


def test_paused_is_not_live(devs):
    lib.device_put("tester", "phone-1234", "Phone", state(playing=False))
    devs.advance(10)
    d = lib.devices("tester")[0]
    assert not d["live"] and d["pos"] == 30.0


def test_state_is_cleaned(devs):
    lib.device_put("tester", "phone-1234", "x" * 200, {**state(queue=SONGS), "idx": 999})
    d = lib.devices("tester")[0]
    assert len(d["queue"]) == 60 and "secret" not in d["queue"][0] and d["queue"][1]["auto"] is True
    assert d["idx"] == 59 and len(d["name"]) == 60 and d["cast"] is None


def test_a_device_that_casts_is_not_listed(devs):
    """The speaker stands for it (reported by the server, server/cast.py speaker_device)."""
    lib.device_put("tester", "phone-1234", "Phone", {**state(playing=False), "cast": "Kitchen"})
    assert lib.devices("tester") == []


def test_a_pause_request_is_handed_over_once(devs):
    lib.device_put("tester", "phone-1234", "Phone", state())
    assert lib.device_cmd("tester", "phone-1234", "pause")
    assert lib.device_put("tester", "phone-1234", "Phone", state()) == "pause"
    assert lib.device_put("tester", "phone-1234", "Phone", state()) is None
    assert not lib.device_cmd("tester", "nope-12345678", "pause")


def test_only_your_own_devices(devs):
    lib.device_put("alice", "phone-1234", "Alice's phone", state())
    assert lib.devices("tester") == []
    assert not lib.device_cmd("tester", "phone-1234", "pause")       # can't pause someone else's


def test_old_devices_are_forgotten(devs):
    lib.device_put("tester", "old-12345678", "Old laptop", state(playing=False))
    devs.advance(lib.DEVICE_DAYS * 86400 + 1)
    lib.device_put("tester", "phone-1234", "Phone", state())
    with core.db() as c:
        assert [r[0] for r in c.execute("SELECT id FROM devices")] == ["phone-1234"]


def test_nothing_queued_is_not_shown(devs):
    lib.device_put("tester", "phone-1234", "Phone", state(queue=[]))
    assert lib.devices("tester") == []


def test_the_radio_session_goes_with_it(devs):
    """Continue here keeps a radio a radio: its picks and their reasons, what already played, autoplay on / off."""
    q = [{"videoId": "vid00000001", "title": "Pick", "artist": "A", "auto": True, "why": "sounds like you",
          "because": "Sounds like Numb"}]
    played = [f"old{i:08d}" for i in range(130)] + ["not a video id", 5]
    lib.device_put("tester", "phone-1234", "Phone", {**state(queue=q), "played": played, "autoplay": True})
    d = lib.devices("tester")[0]
    assert d["queue"][0] == {"videoId": "vid00000001", "title": "Pick", "artist": "A", "auto": True,
                             "why": "sounds like you", "because": "Sounds like Numb"}
    assert d["played"] == [f"old{i:08d}" for i in range(30, 130)]     # the last 100, valid ids only
    assert d["autoplay"] is True


def test_autoplay_unknown_from_an_older_player(devs):
    lib.device_put("tester", "phone-1234", "Phone", state())
    d = lib.devices("tester")[0]
    assert d["autoplay"] is None and d["played"] == []
