"""Request bodies checked at the door (server/models.py): what a client may send, and what it gets for the rest."""
import json

import pytest
from aiohttp import web
from pydantic import ValidationError

from server.models import (CastPlay, DeviceReport, Event, Listen, NestSeek, NestSleep, NestVolume, NewPlaylist,
                           PeopleConfig, PlaylistEdit, QuizAnswer, RoutinePlay, SpeakerChoice, SpeakerTune, parse)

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


class TestClampedAsBefore:
    """Where the old hand-written checks brought a value into range, the models do the same; not-a-number and
    infinity are refused."""

    def test_speaker(self):
        assert NestVolume.model_validate({"v": 7}).v == 1 and NestVolume.model_validate({"v": -1}).v == 0
        assert SpeakerTune.model_validate({"bass": 20, "treble": -9}).model_dump(exclude_none=True) == {"bass": 6, "treble": -6}
        assert NestSleep.model_validate({"minutes": 99999}).minutes == 1440
        bad(NestVolume, {"v": float("inf")})
        bad(SpeakerTune, {"bass": "loud"})
        bad(NestSeek, {"t": -1})

    def test_routine(self):
        r = RoutinePlay.model_validate({"volume": 2, "fade": -5, "minutes": 1000, "source": {"kind": "liked"}})
        assert (r.volume, r.fade, r.minutes, r.source.kind) == (0.8, 0, 180, "liked")
        assert RoutinePlay.model_validate({}).source.kind == "mix"
        bad(RoutinePlay, {"source": {"kind": "playlist"}})                     # a playlist needs its id
        bad(RoutinePlay, {"source": {"kind": "podcast"}})

    def test_circle_blend(self):
        c = PeopleConfig.model_validate({"circles": {"home": {"members": ["a", "b"], "blend": 3}},
                                         "people": {"a": {"name": "n" * 99}}})
        assert c.circles["home"].blend == 1 and len(c.people["a"].name or "") == 40
        bad(PeopleConfig, {"circles": {"home": {"blend": "half"}}})


class TestPlaylists:
    def test_songs_without_a_youtube_id_are_left_out(self):
        p = NewPlaylist.model_validate({"name": "Mine", "songs": [{"videoId": VID, "title": "A"},
                                                                  {"title": "Spotify-only song"}, {"videoId": "bad"}, 5]})
        assert [s.videoId for s in p.songs] == [VID]
        assert len(NewPlaylist.model_validate({"songs": [{"videoId": VID}] * 600}).songs) == 500

    def test_edits(self):
        assert PlaylistEdit.model_validate({"id": "p1", "videoId": VID, "to": 3}).to == 3
        bad(PlaylistEdit, {"videoId": VID})                                     # which playlist?
        bad(PlaylistEdit, {"id": "p1", "to": -2})
        bad(PlaylistEdit, {"id": "../x"})


class TestSpeakerChoice:
    def test_addresses(self):
        assert SpeakerChoice.model_validate({"host": "192.168.1.20", "name": "Kitchen"}).host == "192.168.1.20"
        assert SpeakerChoice.model_validate({"host": "fe80::1%eth0"}).host
        assert SpeakerChoice.model_validate({}).host is None                     # none: back to the default
        bad(SpeakerChoice, {"host": "evil; rm -rf /"})


class TestListenAndQuiz:
    def test_listen(self):
        assert Listen.model_validate({"type": "playing_now", "title": "T", "artist": "A"}).type == "playing_now"
        assert Listen.model_validate({}).artist is None                          # answered "not sent", not refused
        bad(Listen, {"type": "loved"})
        bad(Listen, {"listened_at": -1})

    def test_quiz(self):
        assert QuizAnswer.model_validate({"shown": [VID], "liked": [VID]}).liked == [VID]
        bad(QuizAnswer, {"shown": [VID] * 11})
        bad(QuizAnswer, {"liked": ["nope"]})
