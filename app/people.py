"""People and circles: who uses Kassetto and what they share.

Anyone the sign-in proxy lets in is a *person*, auto-registered on first visit with their own,
separate taste. *Circles* (a household, a couple, friends…) group people; each circle has:

  blend    0..1: how much the other members' listening counts in each member's taste (0 = taste stays personal;
           shared playlists / stats still work). A person in several circles gets the highest blend per peer.
  speaker  true for the circle that owns the Cast speaker (Nest): only its members can cast to it, and its
           wake-up music setting belongs to the circle.
  concerts true for the circle whose artists "Concerts near you" looks up (one circle).

ListenBrainz per person: `"listenbrainz": {"user_env": "...", "token_env": "..."}` = own account (names of
variables in the .env file), or `"scrobble_as": "<person>"` = scrobble into that person's account (merged taste,
e.g. a partner without an account), or nothing = not scrobbled.

Stored in /data/people.json (it holds names: keep it out of git). Edited in Kassetto (owner only:
Settings → People & circles) or by hand; reloaded when the file changes. Checked when it's read (PeopleFile): missing
fields get their defaults, unknown ones are kept; a file that doesn't fit stops Kassetto at start with the reason, and
an edit that doesn't fit while it runs is logged and the last good version kept.
"""
import json, os, sys, threading, time

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from config import env

PATH = env("PEOPLE", "/data/people.json")
OWNER_ENV = env("OWNER", "admin")


class _M(BaseModel):
    model_config = ConfigDict(extra="allow")              # fields Kassetto doesn't know (notes added by hand) are kept


class LBAccount(_M):
    user_env: str | None = None                           # names of variables in .env, not the account itself
    token_env: str | None = None


class Person(_M):
    name: str | None = None
    listenbrainz: LBAccount | None = None
    scrobble_as: str | None = None


class Circle(_M):
    name: str | None = None
    members: list[str] = []
    blend: float = Field(0.0, ge=0, le=1)
    speaker: bool = False
    concerts: bool = False


class Concerts(_M):
    city: str = ""
    lat: float | None = None
    lon: float | None = None
    radius_km: float = Field(150, gt=0)


class PeopleFile(_M):
    owner: str = OWNER_ENV
    people: dict[str, Person] = {}
    circles: dict[str, Circle] = {}
    concerts: Concerts = Concerts()


def checked(c):
    """people.json's content checked and completed (defaults filled in) -> a plain dict. Raises ValidationError."""
    return PeopleFile.model_validate(c).model_dump(exclude_none=True)


def _problem(e):
    if isinstance(e, ValidationError):
        return "; ".join(f"{'.'.join(map(str, x['loc']))}: {x['msg']}" for x in e.errors()[:3])
    return f"not JSON ({e})"[:200]
_LOCK = threading.Lock()
_C = {"mtime": None, "cfg": None}


def _default():
    """First start: reproduce the original two-person setup (owner + one partner, blend 0.6, merged LB)."""
    partner = env("PARTNER", "")
    people = {OWNER_ENV: {"name": env("OWNER_NAME", OWNER_ENV),
                          "listenbrainz": {"user_env": "LISTENBRAINZ_USER", "token_env": "LISTENBRAINZ_USER_TOKEN"}}}
    circles = {}
    if partner:
        people[partner] = {"name": env("PARTNER_NAME", partner), "scrobble_as": OWNER_ENV}
        circles["home"] = {"name": "Home", "members": [OWNER_ENV, partner],
                           "blend": float(env("PARTNER_WEIGHT", "0.6")), "speaker": True, "concerts": True}
    else:
        circles["home"] = {"name": "Home", "members": [OWNER_ENV], "blend": 0.6, "speaker": True, "concerts": True}
    return {"owner": OWNER_ENV, "people": people, "circles": circles,
            "concerts": {"city": "", "lat": None, "lon": None, "radius_km": 150}}   # set your area to enable concerts


def cfg():
    with _LOCK:
        try:
            m = os.path.getmtime(PATH)
        except OSError:
            m = None
        if m is None:
            c = checked(_default()); _save(c); m = os.path.getmtime(PATH)
            _C.update(mtime=m, cfg=c)
        elif m != _C["mtime"]:
            try:
                _C.update(mtime=m, cfg=checked(json.load(open(PATH))))
            except (ValueError, ValidationError) as e:   # half-written or wrong by hand: keep the last good one
                if _C["cfg"] is None:                    # nothing good yet (start): say so and stop
                    raise SystemExit(f"{PATH} doesn't fit: {_problem(e)}")
                _C["mtime"] = m                          # don't repeat the message on every request
                print(time.strftime("%H:%M:%S"), f"{PATH} doesn't fit ({_problem(e)}): keeping the last good version",
                      file=sys.stderr, flush=True)
        return _C["cfg"]


def _save(c):
    os.makedirs(os.path.dirname(PATH), exist_ok=True)
    with open(PATH + ".tmp", "w") as f:
        json.dump(c, f, ensure_ascii=False, indent=2)
    os.replace(PATH + ".tmp", PATH)


def save(c):
    c = checked(c)
    with _LOCK:
        _save(c)
        _C.update(mtime=os.path.getmtime(PATH), cfg=c)


def owner():
    return cfg().get("owner") or OWNER_ENV


def name(u):
    return (cfg()["people"].get(u) or {}).get("name") or u


def register(u, display=None):
    """First visit of someone the sign-in proxy let in: a person with their own taste, in no circle yet."""
    c = cfg()
    if u in c["people"]:
        if display and c["people"][u].get("name") in (None, u):
            c["people"][u]["name"] = display; save(c)
        return
    c["people"][u] = {"name": display or u, "joined": int(time.time())}
    save(c)


def circles_of(u):
    return {k: v for k, v in cfg()["circles"].items() if u in v.get("members", [])}


def peers(u):
    """{person: weight} whose data shapes u's taste: u itself 1.0, circle-mates at the circle's blend (max)."""
    out = {u: 1.0}
    for ci in circles_of(u).values():
        b = float(ci.get("blend") or 0)
        if b > 0:
            for m in ci["members"]:
                if m != u:
                    out[m] = max(out.get(m, 0), b)
    return out


def mates(u):
    """Everyone u shares at least one circle with (any blend): who sees u's shared playlists / circle stats."""
    return {m for ci in circles_of(u).values() for m in ci["members"]} - {u}


def lb_account(u, _seen=None):
    """-> (ListenBrainz user, token, owning person) for u: own account, or the one u scrobbles as; else Nones."""
    p = cfg()["people"].get(u) or {}
    lb = p.get("listenbrainz") or {}
    if lb.get("user_env") or lb.get("token_env"):
        return os.environ.get(lb.get("user_env", ""), ""), os.environ.get(lb.get("token_env", ""), ""), u
    t = p.get("scrobble_as")
    if t and t != u and t not in (_seen or set()):
        return lb_account(t, (_seen or set()) | {u})
    return "", "", None


def lb_accounts():
    """Every own ListenBrainz account: [(person, lb user, token)] (for pulling listens)."""
    out = []
    for u, p in cfg()["people"].items():
        lb = p.get("listenbrainz") or {}
        user = os.environ.get(lb.get("user_env", ""), "")
        if user:
            out.append((u, user, os.environ.get(lb.get("token_env", ""), "")))
    return out


def speaker_circle():
    return next((k for k, v in cfg()["circles"].items() if v.get("speaker")), None)


def can_cast(u):
    sc = speaker_circle()
    return sc is None or u in cfg()["circles"][sc].get("members", []) or u == owner()


def concerts_circle():
    return next((k for k, v in cfg()["circles"].items() if v.get("concerts")), None)


def public(u):
    """What the page needs to know about the viewer."""
    own, _, via = lb_account(u)
    return {"user": u, "name": name(u), "owner": u == owner(), "can_cast": can_cast(u),
            "listenbrainz": ("own" if via == u else f"as {name(via)}") if own else "off",   # no LB user set = off
            "blend": [{"user": m, "name": name(m), "weight": w} for m, w in peers(u).items() if m != u],
            "circles": [{"id": k, "name": v.get("name", k), "blend": v.get("blend", 0), "speaker": bool(v.get("speaker")),
                         "members": [{"user": m, "name": name(m)} for m in v.get("members", [])]}
                        for k, v in circles_of(u).items()]}


if __name__ == "__main__":                                # python people.py [path]: check a people.json, start nothing
    path = sys.argv[1] if len(sys.argv) > 1 else PATH
    try:
        c = checked(json.load(open(path)))
    except (ValueError, ValidationError) as e:
        sys.exit(f"{path} doesn't fit: {_problem(e)}")
    print(f"{path} fits: {len(c['people'])} people, {len(c['circles'])} circles")
