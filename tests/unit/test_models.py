"""Request bodies checked at the door (server/models.py): what a client may send, and what it gets for the rest."""
import json

import pytest
from aiohttp import web
from pydantic import ValidationError

from server.models import CastPlay, DeviceReport, Event, parse

VID = "dQw4w9WgXcQ"


def bad(model, data):
    with pytest.raises(ValidationError):
        model.model_validate(data)


class TestEvent:
    def test_a_play_outcome(self):
        e = Event.model_validate({"event": "complete", "videoId": VID, "title": "T", "artist": "A", "played": 200,
                                  "duration": 213, "auto": True, "why": "similar", "extra": "ignored"})
        assert e.played == 200 and e.auto and not hasattr(e, "extra")

    def test_things_that_used_to_crash_or_slip_through(self):
        bad(Event, {"event": "complete", "videoId": VID, "played": "abc"})      # was a 500 inside record()
        bad(Event, {"event": "complete", "videoId": VID, "duration": float("inf")})
        bad(Event, {"event": "complete", "videoId": VID, "played": -5})
        bad(Event, {"event": "complete", "videoId": "../../etc"})
        bad(Event, {"event": "drop table", "videoId": VID})
        bad(Event, {"event": "complete"})                                        # about nothing

    def test_a_search_that_named_an_artist(self):
        assert Event.model_validate({"event": "search_artist", "artist": "Daft Punk", "q": "daft punk"}).q
        bad(Event, {"event": "search_artist"})

    def test_long_text_is_cut_not_refused(self):
        assert len(Event.model_validate({"event": "like", "videoId": VID, "title": "x" * 5000}).title) == 300


class TestDeviceReport:
    def test_cleaned_as_before(self):
        songs = [{"videoId": f"vid{i:08d}", "title": "S", "artist": "A", "secret": 1} for i in range(70)]
        r = DeviceReport.model_validate({"id": "phone-1234", "name": "n" * 200, "state": {
            "queue": songs + ["junk"], "idx": 999, "pos": 30, "played": ["old00000001", "nope", 5], "autoplay": True}})
        st = r.state.model_dump(exclude_none=True)
        assert len(st["queue"]) == 60 and "secret" not in st["queue"][0] and st["idx"] == 59
        assert st["played"] == ["old00000001"] and st["autoplay"] is True and len(r.name) == 60

    def test_refused(self):
        bad(DeviceReport, {"id": "x", "state": {}})                              # id too short
        bad(DeviceReport, {"id": "phone-1234"})                                  # no state
        bad(DeviceReport, {"id": "phone-1234", "state": {"pos": float("nan")}})


class TestCastPlay:
    def test_tracks_and_start(self):
        p = CastPlay.model_validate({"start": 93.4, "tracks": [{"videoId": VID, "title": "A\ttab\nnewline", "artist": "B"}]})
        assert p.start == 93.4 and p.tracks[0].title == "A tab newline"          # the speaker player splits on tabs

    def test_refused(self):
        bad(CastPlay, {"tracks": []})
        bad(CastPlay, {"tracks": [{"videoId": VID}] * 101})
        bad(CastPlay, {"tracks": [{"videoId": "short"}]})
        bad(CastPlay, {"tracks": [{"videoId": VID}], "start": float("inf")})     # was clamped to 0 by hand
        bad(CastPlay, {"tracks": [{"videoId": VID}], "start": 90000})


class TestParse:
    def test_ok(self):
        assert parse(Event, json.dumps({"event": "skip", "videoId": VID}).encode()).event == "skip"

    def test_400_with_the_reason(self):
        with pytest.raises(web.HTTPBadRequest) as e:
            parse(Event, json.dumps({"event": "skip", "videoId": VID, "played": "abc"}).encode())
        assert "played" in e.value.text
        with pytest.raises(web.HTTPBadRequest) as e:
            parse(Event, b"{not json")
        assert "isn't JSON" in e.value.text
        with pytest.raises(web.HTTPBadRequest):
            parse(CastPlay, b"")                                                  # empty: no tracks
