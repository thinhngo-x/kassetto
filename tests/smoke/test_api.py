"""The API answers, without YouTube unless marked `network`. Writes go to throwaway people ("smoke-*")."""
import time, uuid

import pytest

from conftest import AUDIO

VID = "smokeTest01"


def person():
    return f"smoke-{uuid.uuid4().hex[:8]}"


def test_health(api):
    assert api("GET", "/healthz").json() == {"ok": True}


def test_page_and_pwa_files(api):
    r = api("GET", "/")
    assert r.status == 200 and b"<title>" in r.body
    assert api("GET", "/manifest.webmanifest").status == 200
    assert api("GET", "/sw.js").status == 200


def test_me_is_the_owner_without_a_proxy(api):
    me = api("GET", "/api/me").json()
    assert me["owner"] is True and me["user"]
    assert me["listenbrainz"] == "off"                          # no account configured in dev


def test_new_person_is_registered_on_first_visit(api):
    u = person()
    me = api("GET", "/api/me", user=u).json()
    assert me == {**me, "user": u, "owner": False}
    assert u in api("GET", "/api/people").json()["people"]


def test_only_the_owner_manages_people(api):
    assert api("GET", "/api/people", user=person()).status == 403


@pytest.mark.parametrize("path", ["/api/prefs", "/api/likes", "/api/taste", "/api/myplaylists", "/api/stats",
                                  "/api/weekly", "/api/spotify"])
def test_read_endpoints_answer_json(api, path):
    r = api("GET", path, user=person())
    assert r.status == 200, r.body[:300]
    r.json()


def test_like_then_unlike(api):
    u = person()
    s = {"videoId": VID, "title": "Smoke test", "artist": "Nobody", "duration": 100}
    assert api("POST", "/api/event", {**s, "event": "like"}, user=u).status == 200
    assert api("GET", "/api/prefs", user=u).json() == {VID: 1}
    assert [x["videoId"] for x in api("GET", "/api/likes", user=u).json()] == [VID]
    api("POST", "/api/event", {**s, "event": "unlike"}, user=u)
    assert api("GET", "/api/prefs", user=u).json() == {}


def test_bad_event_is_rejected(api):
    assert api("POST", "/api/event", {"videoId": VID, "event": "nonsense"}, user=person()).status == 400
    assert api("POST", "/api/event", {"event": "like"}, user=person()).status == 400


def test_bad_bodies_get_400_with_the_reason(api):
    """Request bodies are checked by models (server/models.py) before any handler code runs."""
    import urllib.error, urllib.request
    from conftest import BASE
    u = person()
    r = api("POST", "/api/event", {"videoId": VID, "event": "complete", "played": "abc"}, user=u)
    assert r.status == 400 and b"played" in r.body                       # was a 500 inside the recommender
    req = urllib.request.Request(BASE + "/api/event", data=b"{not json", method="POST",
                                 headers={"Content-Type": "application/json", "Remote-User": u})
    with pytest.raises(urllib.error.HTTPError) as e:
        urllib.request.urlopen(req, timeout=10)
    assert e.value.code == 400
    assert api("POST", "/api/device", {"id": "x", "state": {}}, user=u).status == 400
    assert api("POST", "/api/nest/play", {"tracks": [{"videoId": VID}], "start": 1e9}).status == 400
    assert api("POST", "/api/nest/play", {"tracks": []}).status == 400


def test_a_device_report_is_seen_by_another_device(api):
    u = person()
    st = {"queue": [{"videoId": VID, "title": "Smoke", "artist": "Nobody", "extra": 1}], "pos": 12, "dur": 100,
          "playing": True, "autoplay": True}
    assert api("POST", "/api/device", {"id": "smoke-phone-1", "name": "Smoke phone", "state": st}, user=u).json() == {"cmd": None}
    [d] = api("GET", "/api/devices?self=smoke-laptop-1", user=u).json()
    assert d["name"] == "Smoke phone" and d["live"] and d["song"]["videoId"] == VID and "extra" not in d["song"]


def test_a_playlist_from_start_to_end(api):
    """Every playlist write goes through its model (server/models.py)."""
    u = person()
    songs = [{"videoId": VID, "title": "Smoke", "artist": "Nobody"}, {"title": "no YouTube id: left out"}]
    pid = api("POST", "/api/myplaylists", {"name": "Smoke list", "songs": songs}, user=u).json()["id"]
    other = {"videoId": "kJQP7kiw5Fk", "title": "Other", "artist": "Somebody"}
    assert api("POST", "/api/myplaylist/add", {"id": pid, "songs": [other]}, user=u).json() == {"added": 1}
    assert api("POST", "/api/myplaylist/move", {"id": pid, "videoId": "kJQP7kiw5Fk", "to": 0}, user=u).status == 200
    assert api("POST", "/api/myplaylist/rename", {"id": pid, "name": "Renamed"}, user=u).status == 200
    pl = api("GET", f"/api/myplaylist?id={pid}", user=u).json()
    assert pl["title"] == "Renamed" and [t["videoId"] for t in pl["tracks"]] == ["kJQP7kiw5Fk", VID]
    assert api("POST", "/api/myplaylist/remove", {"id": pid}, user=u).status == 400        # which song?
    assert api("POST", "/api/myplaylist/remove", {"id": pid, "videoId": VID}, user=u).status == 200
    assert api("POST", "/api/myplaylist/delete", {"id": pid}, user=u).status == 200


def test_settings_writes_are_checked(api):
    people = api("GET", "/api/people").json()                                 # the owner: write it back as it is
    assert api("PUT", "/api/people", {"circles": people["circles"],
                                      "people": {u: {"name": p["name"], "scrobble_as": p.get("scrobble_as")}
                                                 for u, p in people["people"].items()}}).status == 200
    assert api("PUT", "/api/people", {"circles": {"x": {"blend": "half"}}}).status == 400
    before = api("GET", "/api/speaker").json()
    assert api("POST", "/api/speaker", {"bass": 20}).json()["bass"] == 6       # brought into range, as before
    api("POST", "/api/speaker", {"bass": before["bass"]})
    sp = api("GET", "/api/spotify").json()["prior"]
    assert api("POST", "/api/spotify", {"prior": not sp}).json()["prior"] is (not sp)
    api("POST", "/api/spotify", {"prior": sp})
    u = person()                                                              # no ListenBrainz account: not sent
    assert api("POST", "/api/listen", {"title": "T", "artist": "A", "type": "single"}, user=u).json()["ok"] is False
    assert api("POST", "/api/listen", {"type": "loved"}, user=u).status == 400


def test_requests_from_other_sites_are_refused(api):
    """Another site's page can make the browser send requests here; they carry its Origin (server/auth.py)."""
    import urllib.error, urllib.request
    from conftest import BASE

    def post(headers, body=b'{"event": "skip", "videoId": "dQw4w9WgXcQ"}'):
        req = urllib.request.Request(BASE + "/api/event", data=body, method="POST",
                                     headers={"Remote-User": person(), **headers})
        try:
            return urllib.request.urlopen(req, timeout=10).status
        except urllib.error.HTTPError as e:
            return e.code
    own = BASE.split("//", 1)[1].rstrip("/")
    assert post({"Content-Type": "application/json", "Origin": "https://evil.example"}) == 403
    assert post({"Content-Type": "text/plain", "Origin": f"http://{own}"}) == 415      # what a form can send
    assert post({"Content-Type": "application/json", "Origin": f"http://{own}"}) == 200  # the page itself


def test_listens_reach_the_taste_report(api):
    u = person()
    s = {"videoId": VID, "title": "Smoke test", "artist": "Nobody", "duration": 100}
    api("POST", "/api/event", {**s, "event": "complete", "played": 100}, user=u)
    t = api("GET", "/api/taste", user=u).json()
    assert t["ytm_plays"] >= 1


def test_routines_off_without_the_service(api):
    assert api("GET", "/api/routines").json()["available"] is False


def test_nest_status_is_quick_without_a_speaker(api):
    t = time.time()
    st = api("GET", "/api/nest/status").json()
    assert time.time() - t < 2 and st["configured"] is False and st["active"] is False


def test_audio_port_needs_the_speaker_token(api):
    """Nobody on the LAN can make the server download through the speaker's port."""
    for path in (f"/stream/{VID}", f"/prefetch/{VID}", f"/stream/{VID}?t=0123456789abcdef01234567"):
        assert api("GET", path, base=AUDIO).status == 403, path


def test_health_is_open(api):
    assert api("GET", "/healthz").status == 200


@pytest.fixture(scope="module")
def a_song():
    """A song from a real search (needs YouTube)."""
    from conftest import call
    r = call("GET", "/api/search?q=beethoven%20moonlight%20sonata", timeout=40)
    assert r.status == 200
    songs = [x for x in r.json() if x.get("type") == "song" and x.get("videoId")]
    assert songs, r.json()[:3]
    return songs[0]


@pytest.mark.network
def test_search(a_song):
    assert a_song["title"] and a_song["artist"]


@pytest.mark.network
@pytest.mark.parametrize("path", ["/api/home", "/api/foryou", "/api/suggest?q=beeth", "/api/search2?q=beethoven",
                                  "/api/eq/search?q=sennheiser"])
def test_feeds(api, path):
    r = api("GET", path, timeout=60)
    assert r.status == 200, r.body[:300]
    r.json()


@pytest.mark.network
def test_song_pages(api, a_song):
    v = a_song["videoId"]
    for path in (f"/api/radio?videoId={v}", f"/api/versions?id={v}",
                 f"/api/lyrics?videoId={v}&title=Moonlight%20Sonata&artist=Beethoven&duration=300"):
        r = api("GET", path, timeout=60)
        assert r.status == 200, (path, r.body[:300])


@pytest.mark.network
def test_autoplay_explains_its_picks(api, a_song):
    picks = api("GET", f"/api/autoplay?seed={a_song['videoId']}", user=person(), timeout=90).json()
    assert picks and all(p.get("why") for p in picks)


@pytest.mark.network
def test_artist_and_album(api, a_song):
    art = api("GET", "/api/search?q=daft%20punk&filter=artists", timeout=40).json()[0]
    a = api("GET", f"/api/artist?id={art['id']}", timeout=40)
    assert a.status == 200, a.body[:200]
    alb = api("GET", "/api/search?q=discovery%20daft%20punk&filter=albums", timeout=40).json()[0]
    assert api("GET", f"/api/album?id={alb['id']}", timeout=40).status == 200


@pytest.mark.network
def test_audio_streams(api, a_song):
    """Download through yt-dlp and serve the first bytes (Range)."""
    import urllib.request
    from conftest import BASE
    req = urllib.request.Request(f"{BASE}/stream/{a_song['videoId']}", headers={"Range": "bytes=0-1023"})
    with urllib.request.urlopen(req, timeout=120) as r:
        assert r.status in (200, 206) and len(r.read()) > 0


def test_no_speaker_means_no_cast_button(api):
    me = api("GET", "/api/me").json()
    assert me["speaker"] is None and me["can_cast"] is False


def test_only_the_owner_picks_the_speaker(api):
    assert api("GET", "/api/speakers", user=person()).status == 403
    assert api("POST", "/api/speakers", {"host": "192.0.2.10"}, user=person()).status == 403


def test_pick_a_speaker_then_none(api):
    """With a speaker picked, people may cast and the page names it. 192.0.2.10 is a documentation address:
    nothing is contacted."""
    found = api("GET", "/api/speakers", timeout=20).json()
    assert found["current"] is None and isinstance(found["found"], list)
    try:
        assert api("POST", "/api/speakers", {"host": "192.0.2.10", "name": "Test speaker"}).status == 200
        me = api("GET", "/api/me").json()
        assert me["speaker"] == "Test speaker" and me["can_cast"] is True
    finally:
        api("POST", "/api/speakers", {"host": None})
    assert api("GET", "/api/me").json()["speaker"] is None


def test_quiz_is_offered_to_someone_new(api):
    assert api("GET", "/api/quiz/needed", user=person()).json()["needed"] is True


@pytest.mark.network
def test_quiz_rounds_and_answers(api):
    u = person()
    shown_all = set()
    for n in range(1, 7):                                       # 4 wide rounds, then adaptive ones
        r = api("GET", f"/api/quiz?round={n}", user=u, timeout=120).json()
        songs = r["songs"]
        assert r["round"] == n and r["total"] == 10 and len(songs) == 3, (n, songs)
        vids = [s["videoId"] for s in songs]
        assert not set(vids) & shown_all                        # never the same song twice
        if n <= 4:
            assert len({s["artist"] for s in songs}) == 3       # three genres -> three artists
        shown_all |= set(vids)
        liked = vids[:1]
        assert api("POST", "/api/quiz", {"shown": vids, "liked": liked}, user=u).json()["liked"] == n
    assert len(api("GET", "/api/prefs", user=u).json()) == 6    # the likes are real likes
    t = api("GET", "/api/taste", user=u).json()
    assert t["ranker"]["labelled"] >= 18                        # every shown song got an outcome
    assert api("GET", "/api/quiz/needed", user=u).json()["needed"] is False
