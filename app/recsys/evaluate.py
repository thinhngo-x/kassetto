"""How well does the ranker predict what you actually finish? Offline check on your labelled picks.

  docker compose exec kassetto python -m recsys.evaluate [user]

For every pick Kassetto served that later got an outcome (impressions.label), compares scores against what
happened: AUC = the chance that a pick you kept (label >= 0.5) scored higher than one you didn't (0.5 = coin flip,
1 = perfect).
  as served   each pick's score when it was served, before its outcome was learned (the honest number)
  in-sample   the starting (hand-tuned) and the current weights re-scoring the same picks they learned from
              (flatters the current weights)
  by feature  each feature alone
  off-policy  how the start weights / the current weights (with and without exploration) would have done on your
              logged rankings: self-normalised inverse propensity scoring, from each pick's logged chance of being
              served and its chance under the other ranker (replayed on the logged candidates)
Also: the weights (start -> now ± uncertainty), keep rate per source.
"""
import json, random, sys

from .core import USER, db, me
from . import learn


def auc(scores, ys):
    pos = [s for s, y in zip(scores, ys) if y >= 0.5]
    neg = [s for s, y in zip(scores, ys) if y < 0.5]
    if not pos or not neg:
        return None
    wins = sum((p > q) + 0.5 * (p == q) for p in pos for q in neg)
    return wins / (len(pos) * len(neg))


def policies():
    """The rankers compared off-policy: name -> (means, sds, Thompson scale)."""
    m, sd, _ = learn.posterior()
    return {"start weights": (learn.PRIOR, learn.PRIOR_SD, learn.EXPLORE),
            "current, as served": (m, sd, learn.EXPLORE),
            "current, no exploration": (m, sd, 0.0)}


def replay(policy, user=None, draws=None, seed=0):
    """Off-policy estimate of a ranker on your logged rankings: for every served pick that got an outcome, its
    chance of being in its batch under `policy` (replayed on the logged candidate set) over its chance under the
    policy that served it (logged), as weights on the outcomes (self-normalised IPS). Assumes a pick's outcome
    doesn't depend on which other songs were in the batch.
    -> {"value": estimated mean label, "ess": effective sample size, "n": picks used} or None."""
    from .ranking import EXPLORE_SLOTS, inclusion
    m, sd, scale = policy
    k = draws or 2 * learn.PROPENSITY_DRAWS
    rnd = random.Random(seed)
    draw = lambda: {f: m[f] + scale * sd[f] * rnd.gauss(0, 1) for f in learn.FEATURES}
    with db() as c:
        rows = c.execute("""SELECT r.id, r.n, r.b, r.feats, r.cands, i.video_id, i.label, i.prop FROM impressions i
                            JOIN rankings r ON r.id = i.ranking WHERE i.user=? AND i.label IS NOT NULL
                            AND i.prop > 0 ORDER BY r.id""", (user or me(),)).fetchall()
    by = {}
    for rid, n, b, feats, cands, vid, y, mu in rows:
        by.setdefault(rid, (n, b, feats, cands, []))[4].append((vid, y, mu))
    num = den = sq = 0.0
    state = random.getstate()
    random.seed(seed)                                            # boredom's chance, reproducibly
    try:
        for n, b, feats, cands, served in by.values():
            names = json.loads(feats)
            items = [{"v": v, "art": a, "arm": s, "key": key, "f": dict(zip(names, x))}
                     for v, a, s, key, x in json.loads(cands)]
            pi = dict(zip([x["v"] for x in items], inclusion(items, n, b, draw, 1 if b == 0 and scale == 0 and not EXPLORE_SLOTS else k)))
            for vid, y, mu in served:
                rho = pi.get(vid, 0.0) / mu
                num += rho * y; den += rho; sq += rho * rho
    finally:
        random.setstate(state)
    if not den:
        return None
    return {"value": num / den, "ess": den * den / sq, "n": len(rows)}


def measure(user=None):
    """Everything main() prints, as data (aggregates only: no song, artist or person in it)."""
    u = user or me()
    with db() as c:
        rows = c.execute("SELECT feats, label, why, event, score FROM impressions WHERE user=? AND label IS NOT NULL"
                         " ORDER BY label_ts", (u,)).fetchall()
        served = c.execute("SELECT COUNT(*) FROM impressions WHERE user=?", (u,)).fetchone()[0]
    token = USER.set(u)
    try:
        w, sd, n = learn.posterior()
        out = {"served": served, "labelled": len(rows), "fits": n,
               "weights": {k: [learn.PRIOR[k], round(w[k], 3), round(sd[k], 3)] for k in learn.FEATURES[1:]}}
        if not rows:
            return out
        F = [json.loads(r[0]) for r in rows]; Y = [r[1] for r in rows]
        late = rows[len(rows) // 3:]                             # after the first third: the ranker had data
        out.update(auc_served=auc([r[4] or 0 for r in late], [r[1] for r in late]), auc_served_n=len(late),
                   auc_start=auc([learn.score(f, learn.PRIOR) for f in F], Y), auc_now=auc([learn.score(f, w) for f in F], Y),
                   auc_feature={k: auc([f.get(k, 0) for f in F], Y) for k in learn.FEATURES[1:]},
                   offpolicy={name: replay(pol, u) for name, pol in policies().items()},
                   logged_mean=sum(Y) / len(Y))
        by = {}
        for r in rows:
            by.setdefault(r[2] or "?", []).append(r[1])
        out["keep_by_source"] = {k: [round(sum(v) / len(v), 3), len(v)] for k, v in by.items()}
        return out
    finally:
        USER.reset(token)


def main(user=None):
    if user:
        USER.set(user)
    m = measure()
    fmt = lambda a: "n/a" if a is None else f"{a:.2f}"
    print(f"{me()}: {m['served']} picks served, {m['labelled']} with an outcome")
    if m["labelled"] < 10:
        print("not enough outcomes yet to measure (needs ~10+; they accumulate as you listen)")
    if m["labelled"]:
        print(f"AUC  as served {fmt(m['auc_served'])}  (last {m['auc_served_n']} picks)")
        print(f"AUC  in-sample: start weights {fmt(m['auc_start'])}   current weights {fmt(m['auc_now'])}  ({m['fits']} fits)")
        print("AUC by feature alone (sign: higher = keep):")
        for k, a in m["auc_feature"].items():
            print(f"  {k:11s} {fmt(a)}")
        print("off-policy (self-normalised IPS on your logged rankings; ESS = how many picks the estimate is worth):")
        for name, r in m["offpolicy"].items():
            print(f"  {name:24s} " + ("n/a (no logged rankings yet)" if not r else
                                       f"mean label {r['value']:.3f}  (ESS {r['ess']:.0f} of {r['n']})"
                                       + ("  little overlap: trust the direction, not the size" if r["ess"] < 50 else "")))
        print(f"  {'(as logged)':24s} mean label {m['logged_mean']:.3f}")
        print("keep rate by source:", {k: f"{v[0]:.0%} of {v[1]}" for k, v in m["keep_by_source"].items()})
    print("weights (start -> now ± sd):")
    for k, (p0, w, sd) in m["weights"].items():
        print(f"  {k:13s} {p0:+.2f} -> {w:+.2f} ± {sd:.2f}")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else None)
