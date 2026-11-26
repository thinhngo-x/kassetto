"""Propensities and off-policy evaluation: rank() logs each pick's chance and its candidate set, evaluate.replay()
reweights logged outcomes for another ranker."""
import random

import numpy as np
import pytest

from recsys import core, evaluate, learn, ranking
from test_rank import batch, history  # noqa: F401  (fixture)


def rows():
    with core.db() as c:
        return c.execute("SELECT video_id, prop, ranking FROM impressions").fetchall()


def items(n_art=6, per=4):
    return [{"v": f"v{a}{i}", "art": f"a{a}", "arm": "similar", "key": (f"t{a}{i}", f"a{a}"),
             "f": {**{k: 0.0 for k in learn.FEATURES}, "sim": 1 - (a * per + i) / 30}} for a in range(n_art) for i in range(per)]


def test_select_keeps_the_rules():
    it = items()
    chosen = ranking.select(it, [x["f"]["sim"] for x in it], 12, 0.0)
    arts = [it[i]["art"] for i in chosen]
    assert all(a != b for a, b in zip(arts, arts[1:]))
    assert max(arts.count(a) for a in set(arts)) <= 3


def test_select_keeps_one_copy_of_a_song():
    it = items()
    it[1]["key"] = it[0]["key"]                                  # the same song uploaded twice
    chosen = ranking.select(it, [x["f"]["sim"] for x in it], 24, 0.0)
    assert 0 in chosen and 1 not in chosen


def test_inclusion_is_certain_without_randomness(monkeypatch):
    monkeypatch.setattr(ranking, "EXPLORE_SLOTS", 0.0)
    it = items()
    share = ranking.inclusion(it, 5, 0.0, lambda: learn.PRIOR, 3)
    assert sorted(share, reverse=True)[:5] == [1.0] * 5 and sum(share) == 5


def test_picks_are_logged_with_propensity_and_candidates(history, monkeypatch):  # noqa: F811
    monkeypatch.setattr(learn, "EXPLORE", 0.3)
    picks = batch(history)
    r = rows()
    assert len(r) == len(picks) and all(0 < p <= 1 for _, p, _ in r)
    assert len({rid for _, _, rid in r}) == 1
    with core.db() as c:
        n, cands = c.execute("SELECT n, cands FROM rankings").fetchone()
    assert n == 20 and len(__import__("json").loads(cands)) >= len(picks)


def test_no_exploration_means_certain_picks(history, monkeypatch):  # noqa: F811
    monkeypatch.setattr(learn, "EXPLORE", 0.0)
    monkeypatch.setattr(ranking, "EXPLORE_SLOTS", 0.0)
    batch(history)
    assert all(p == 1.0 for _, p, _ in rows())


def test_exploration_slots_pick_among_the_top_only(monkeypatch):
    monkeypatch.setattr(ranking, "EXPLORE_SLOTS", 1.0)          # every slot explores
    random.seed(0)
    it = items()
    firsts = {ranking.select(it, [x["f"]["sim"] for x in it], 1, 0.0)[0] for _ in range(300)}
    assert len(firsts) > 1 and max(firsts) < ranking.EXPLORE_TOP   # not always the best, never beyond the top 10
    share = ranking.inclusion(it, 1, 0.0, lambda: learn.PRIOR, 500)
    assert 0 < share[0] < 1


@pytest.mark.parametrize("explore", [0.0, 0.3])
def test_replaying_the_serving_ranker_gives_the_logged_mean(history, clock, monkeypatch, explore):  # noqa: F811
    """With the ranker that served the picks (weights unchanged: too few outcomes to fit), the estimate is the
    plain mean of the outcomes, up to Monte Carlo noise."""
    monkeypatch.setattr(learn, "EXPLORE", explore)
    monkeypatch.setattr(learn, "MIN_PAIRS", 10 ** 6)             # keep serving with the prior
    rng = random.Random(0)
    ys = []
    for s in range(6):
        for p in batch(history, seed=s):
            ev = rng.choice(["complete", "skip"])
            learn.outcome(p["videoId"], ev, 200 if ev == "complete" else 3, 200)
            ys.append(1.0 if ev == "complete" else 0.0)
        clock.advance(600)
    r = evaluate.replay((learn.PRIOR, learn.PRIOR_SD, explore), draws=200)
    assert r["n"] > 0 and abs(r["value"] - np.mean(ys)) < 0.08


def test_replay_without_logged_rankings(rs):
    assert evaluate.replay((learn.PRIOR, learn.PRIOR_SD, 0.0)) is None
