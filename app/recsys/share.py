"""A report of how the recommender does on this install, for sharing with the Kassetto project.

  docker compose exec kassetto python -m recsys.share          # prints the report and a link to send it
  Settings -> Help improve the recommender                      # the same in the app

Nothing is sent by Kassetto itself: the person reads the report, then submits it as a GitHub issue from their own
account (the link opens the form with the report filled in) or pastes it wherever they like.

What is in it: only aggregates from recsys.evaluate.measure() per person (picks served / with an outcome, AUCs,
off-policy estimates, keep rate per source, the learned weights and their uncertainty), people with at least
MIN_OUTCOMES outcomes as "person 1", "person 2" (most data
first), the Kassetto version, the schema, how many days of data, the number of fingerprints (rounded to 100) and
the recommender settings. Not in it: songs, artists, titles, video ids, names, dates, the region, addresses.
"""
import json, os, sys, time, urllib.parse

import config

from .core import SCHEMA, db
from . import learn
from .evaluate import measure

REPORT_URL = config.env("REPORT_URL", "https://github.com/thinhngo-x/kassetto/issues/new")
URL_MAX = 7500                                                   # GitHub refuses much longer links
MIN_OUTCOMES = 10                                                # people with fewer: nothing to tell yet


def _round(x):
    if isinstance(x, float):
        return round(x, 2)
    if isinstance(x, dict):
        return {k: _round(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [_round(v) for v in x]
    return x


def report(users=None):
    """-> the report (a dict). users: whose data (default: everyone with picks served)."""
    from .listenbrainz import LB_SIMILAR
    from .ranking import EXPLORE_SLOTS
    with db() as c:
        everyone = [r[0] for r in c.execute("SELECT user FROM impressions GROUP BY user ORDER BY COUNT(*) DESC")]
        first = c.execute("SELECT MIN(ts) FROM impressions").fetchone()[0]
        fps = c.execute("SELECT COUNT(*) FROM emb WHERE vec IS NOT NULL").fetchone()[0]
    users = [u for u in everyone if users is None or u in users]
    persons = sorted((measure(u) for u in users), key=lambda m: -m["labelled"])
    feats = learn.FEATURES[1:]
    for m in persons:                                            # per feature: lists in the order of "features"
        w = m.pop("weights")
        m["w"], m["sd"] = [w[k][1] for k in feats], [w[k][2] for k in feats]   # (the start is fixed per version)
        if "auc_feature" in m:
            m["auc_feature"] = [m["auc_feature"][k] for k in feats]
    return _round({
        "report": 1,
        "kassetto": os.environ.get("KASSETTO_BUILD", "dev"),
        "schema": SCHEMA,
        "days": round((time.time() - first) / 86400) if first else 0,
        "fingerprints": round(fps, -2),
        "features": feats,
        "settings": {"explore": learn.EXPLORE, "explore_slots": EXPLORE_SLOTS, "lb_similar": LB_SIMILAR},
        "persons": {f"person {i + 1}": m for i, m in enumerate(p for p in persons if p["labelled"] >= MIN_OUTCOMES)},
    })


def text(rep):
    return json.dumps(rep, indent=1)


def issue_url(rep):
    """A link to a new GitHub issue with the report filled in (without it if the link would be too long: then the
    report is pasted by hand). -> (url, the report is in it)."""
    q = {"template": "recommender-report.yml",
         "title": f"Recommender report: {rep['kassetto']}, {len(rep['persons'])} people, {rep['days']} days"}
    full = REPORT_URL + "?" + urllib.parse.urlencode({**q, "report": json.dumps(rep, separators=(",", ":"))})
    if len(full) <= URL_MAX:
        return full, True
    return REPORT_URL + "?" + urllib.parse.urlencode(q), False


def main():
    rep = report(sys.argv[1:] or None)
    print(text(rep))
    url, inside = issue_url(rep)
    print("\nThis is everything in the report (no songs, names or dates). To share it with the Kassetto project:")
    print(("open this link (the report is filled in), check it and submit:\n" if inside else
           "open this link and paste the report above into the form:\n") + url)


if __name__ == "__main__":
    main()
