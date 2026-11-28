"""The shareable recommender report (recsys/share.py): numbers only, people anonymised, a working link."""
import json
import urllib.parse

from recsys import events, ranking, share, synth


def serve_and_play(cat, user_songs):
    picks = ranking.rank([synth.song(v, cat) for v in user_songs], [], [], set(), n=8, ctx="autoplay")
    for i, p in enumerate(picks):
        events.record({**p, "event": "complete" if i % 2 else "skip", "played": 200 if i % 2 else 5,
                       "duration": 200})


def test_report_has_numbers_but_no_songs_or_names(rs, cat, clock):
    vids = list(cat)
    serve_and_play(cat, vids[:30])
    serve_and_play(cat, vids[30:60])
    rep = share.report()
    blob = json.dumps(rep)
    assert "tester" not in blob and "Tester" not in blob
    assert not any(v in blob for v in cat) and not any(t["artist"] in blob for t in cat.values())
    assert list(rep["persons"]) == ["person 1"]
    p = rep["persons"]["person 1"]
    assert p["served"] == 16 and p["labelled"] == 16 and "keep_by_source" in p
    assert len(p["w"]) == len(p["sd"]) == len(p["auc_feature"]) == len(rep["features"])


def test_too_few_outcomes_left_out(rs, cat, clock):
    serve_and_play(cat, list(cat)[:30])                         # 8 outcomes
    assert share.report()["persons"] == {}


def test_the_link_carries_the_report(rs, cat, clock):
    serve_and_play(cat, list(cat)[:30])
    serve_and_play(cat, list(cat)[30:60])
    rep = share.report()
    url, inside = share.issue_url(rep)
    q = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
    assert inside and q["template"] == ["recommender-report.yml"] and json.loads(q["report"][0]) == rep


def test_too_long_for_a_link(rs, cat, clock, monkeypatch):
    monkeypatch.setattr(share, "URL_MAX", 200)
    url, inside = share.issue_url(share.report())
    assert not inside and "report=" not in url and "template=" in url


def test_only_some_people(rs, cat, clock):
    serve_and_play(cat, list(cat)[:30])
    assert share.report(["someone else"])["persons"] == {}
