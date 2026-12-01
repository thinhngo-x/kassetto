"""ListenBrainz similar recordings: matching a song to a MusicBrainz recording, caching, the quality gate."""
import pytest

from recsys import core, listenbrainz as lbz

GOOD = [[f"sim-{i}", f"Song {i}", f"Artist {i}", 100 - i] for i in range(30)]


@pytest.fixture
def labs(rs, monkeypatch):
    """A fake Labs API: two search hits for "Daft Punk Get Lucky", only the album one has similar recordings."""
    calls = []

    def fake(path, params):
        calls.append((path, dict(params)))
        if path == "/recording-search/json":
            return [{"recording_mbid": "compilation", "recording_name": "Get Lucky", "artist_credit_name": "Daft Punk"},
                    {"recording_mbid": "album", "recording_name": "Get Lucky",
                     "artist_credit_name": "Daft Punk feat. Pharrell Williams"},
                    {"recording_mbid": "other", "recording_name": "Lose Yourself", "artist_credit_name": "Eminem"}]
        if path == "/similar-recordings/json":
            rows = GOOD if params["recording_mbids"] == "album" else []
            return [{"recording_mbid": m, "recording_name": t, "artist_credit_name": a, "score": s} for m, t, a, s in rows]
        raise AssertionError(path)

    monkeypatch.setattr(lbz, "_labs", fake)
    monkeypatch.setattr(lbz, "LB_SIMILAR", True)
    with core.db() as c:
        c.execute("INSERT INTO tracks VALUES('vidLucky001', 'Get Lucky (Official Audio)', 'Daft Punk, Pharrell Williams',"
                  " '', NULL, 248)")
    return calls


def test_picks_the_recording_with_similarity_data(labs):
    assert lbz.recording_for("vidLucky001", "Get Lucky (Official Audio)", "Daft Punk, Pharrell Williams") == "album"


def test_matches_are_cached(labs):
    lbz.recording_for("vidLucky001", "Get Lucky", "Daft Punk")
    n = len(labs)
    lbz.recording_for("vidLucky001", "Get Lucky", "Daft Punk")
    lbz.similar_recordings("album")
    assert len(labs) == n


def test_no_match_is_remembered_for_a_while(labs, clock):
    assert lbz.recording_for("vidOther0001", "Some Unknown Song", "Nobody") is None
    n = len(labs)
    assert lbz.recording_for("vidOther0001", "Some Unknown Song", "Nobody") is None
    assert len(labs) == n
    clock.advance(lbz.NO_MATCH_TTL + 1)
    lbz.recording_for("vidOther0001", "Some Unknown Song", "Nobody")
    assert len(labs) > n                                        # tried again


def test_similar_to_returns_co_listened_songs_with_their_origin(labs):
    sims = lbz.similar_to(["vidLucky001"])
    assert [x["mbid"] for x in sims[:3]] == ["sim-0", "sim-1", "sim-2"]
    assert all(x["origin"] == "vidLucky001" for x in sims) and sims[0]["score"] == 1.0


def test_too_little_data_is_not_used(labs, monkeypatch):
    monkeypatch.setattr(lbz, "SIM_MIN", 50)
    assert lbz.similar_to(["vidLucky001"]) == []


def test_switched_off_sends_nothing(labs, monkeypatch):
    monkeypatch.setattr(lbz, "LB_SIMILAR", False)
    assert lbz.similar_to(["vidLucky001"]) == [] and labs == []


def test_a_failure_is_not_cached_as_none(labs, monkeypatch):
    def down(path, params):
        raise OSError("network down")
    monkeypatch.setattr(lbz, "_labs", down)
    assert lbz.similar_recordings("album") is None
    with core.db() as c:
        assert c.execute("SELECT COUNT(*) FROM lb_similar").fetchone()[0] == 0


def test_on_unless_switched_off(monkeypatch):
    import importlib
    for value, on in ((None, True), ("1", True), ("0", False)):
        if value is None:
            monkeypatch.delenv("KASSETTO_LB_SIMILAR", raising=False)
        else:
            monkeypatch.setenv("KASSETTO_LB_SIMILAR", value)
        assert importlib.reload(lbz).LB_SIMILAR is on
    monkeypatch.delenv("KASSETTO_LB_SIMILAR", raising=False)
    importlib.reload(lbz)


def test_a_dropped_connection_is_not_a_no_match(labs, monkeypatch):
    """The search works but the similar recordings can't be fetched: try again later, don't remember "no match"."""
    real = lbz._labs
    def flaky(path, params):
        if path.startswith("/similar-recordings"):
            raise OSError("connection reset")
        return real(path, params)
    monkeypatch.setattr(lbz, "_labs", flaky)
    assert lbz.recording_for("vidLucky001", "Get Lucky", "Daft Punk") is None
    with core.db() as c:
        assert c.execute("SELECT COUNT(*) FROM yt_mbid").fetchone()[0] == 0


def test_old_failed_lookups_are_asked_again_once(labs):
    with core.db() as c:
        c.execute("INSERT INTO yt_mbid VALUES('vidLucky001', '', 0)")
    assert lbz.recording_for("vidLucky001", "Get Lucky", "Daft Punk") == "album"
    with core.db() as c:
        c.execute("INSERT OR REPLACE INTO yt_mbid VALUES('vidOther0001', '', ?)", (int(lbz.time.time()),))
    assert lbz.recording_for("vidOther0001", "Some Unknown Song", "Nobody") is None   # remembered from now on
