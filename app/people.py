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

Stored in the database (tables people, circles, circle_members; the owner and the concerts area in kv), next to
everything that refers to them. Edited in Kassetto (owner only: Settings → People & circles), or as a file:

  python people.py export [file]     the whole setup as JSON (the people.json format; a backup, or to edit by hand)
  python people.py import file       checked (PeopleFile), then replaces the setup; the app sees it within a second
  python people.py check file        only checks

Installs from before schema 4 had /data/people.json: the upgrade imports it (a file that doesn't fit stops the start
with the reason) and renames it people.json.imported. Fields Kassetto doesn't know are kept (the column `extra`).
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
_C = {"cfg": None, "version": None, "checked": 0.0}
RECHECK = 1.0                                              # s: how often to ask the database whether people changed

TABLES = """
CREATE TABLE IF NOT EXISTS people(id TEXT PRIMARY KEY, name TEXT, lb_user_env TEXT, lb_token_env TEXT, scrobble_as TEXT,
                                  joined INTEGER, extra TEXT);
CREATE TABLE IF NOT EXISTS circles(id TEXT PRIMARY KEY, name TEXT, blend REAL NOT NULL DEFAULT 0,
                                   speaker INTEGER NOT NULL DEFAULT 0, concerts INTEGER NOT NULL DEFAULT 0, extra TEXT);
CREATE TABLE IF NOT EXISTS circle_members(circle TEXT NOT NULL REFERENCES circles(id) ON DELETE CASCADE,
                                          person TEXT NOT NULL, pos INTEGER NOT NULL, PRIMARY KEY(circle, person));
"""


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


_READY = {"done": False}


def _db():
    """The database, initialised (migrations, so the old people.json is imported) before people are first read in
    this process, whoever asks first (the server logs its ListenBrainz accounts before its startup hook runs)."""
    from recsys import core                                # lazily: recsys.core imports this module
    if not _READY["done"]:
        _READY["done"] = True                              # core.init -> finish_import -> _db: once
        core.init()
    return core.db()


def _kv(c, k, default=None):
    r = c.execute("SELECT v FROM kv WHERE k=?", (k,)).fetchone()
    return json.loads(r[0]) if r else default


def _bump(c):
    v = (_kv(c, "people:version", 0) or 0) + 1
    c.execute("INSERT OR REPLACE INTO kv VALUES('people:version', ?)", (json.dumps(v),))
    return v


_PERSON = {"name", "listenbrainz", "scrobble_as", "joined"}
_CIRCLE = {"name", "members", "blend", "speaker", "concerts"}


def _write(c, cfg):
    """Replace the whole setup with cfg (already checked), in the caller's transaction. -> the new version."""
    c.execute("DELETE FROM circle_members"); c.execute("DELETE FROM circles"); c.execute("DELETE FROM people")
    for u, p in cfg["people"].items():
        lb = p.get("listenbrainz") or {}
        extra = {k: v for k, v in p.items() if k not in _PERSON}
        c.execute("INSERT INTO people VALUES(?,?,?,?,?,?,?)", (u, p.get("name"), lb.get("user_env"), lb.get("token_env"),
                  p.get("scrobble_as"), p.get("joined"), json.dumps(extra, ensure_ascii=False) if extra else None))
    for k, ci in cfg["circles"].items():
        extra = {x: v for x, v in ci.items() if x not in _CIRCLE}
        c.execute("INSERT INTO circles VALUES(?,?,?,?,?,?)", (k, ci.get("name"), ci["blend"], int(ci["speaker"]),
                  int(ci["concerts"]), json.dumps(extra, ensure_ascii=False) if extra else None))
        c.executemany("INSERT OR IGNORE INTO circle_members VALUES(?,?,?)", [(k, m, i) for i, m in enumerate(ci["members"])])
    c.execute("INSERT OR REPLACE INTO kv VALUES('people:owner', ?)", (json.dumps(cfg["owner"]),))
    c.execute("INSERT OR REPLACE INTO kv VALUES('people:concerts', ?)", (json.dumps(cfg["concerts"], ensure_ascii=False),))
    extra = {k: v for k, v in cfg.items() if k not in ("owner", "people", "circles", "concerts")}
    c.execute("INSERT OR REPLACE INTO kv VALUES('people:extra', ?)", (json.dumps(extra, ensure_ascii=False),))
    return _bump(c)


def _read(c):
    """The setup from the tables, in the people.json shape, checked."""
    people = {}
    for u, name, ue, te, sa, joined, extra in c.execute("SELECT * FROM people ORDER BY rowid"):
        p = {**(json.loads(extra) if extra else {}), "name": name, "scrobble_as": sa, "joined": joined}
        if ue or te:
            p["listenbrainz"] = {"user_env": ue, "token_env": te}
        people[u] = p
    members = {}
    for k, m in c.execute("SELECT circle, person FROM circle_members ORDER BY circle, pos"):
        members.setdefault(k, []).append(m)
    circles = {k: {**(json.loads(extra) if extra else {}), "name": name, "members": members.get(k, []), "blend": blend,
                   "speaker": bool(spk), "concerts": bool(conc)}
               for k, name, blend, spk, conc, extra in c.execute("SELECT * FROM circles ORDER BY rowid")}
    return checked({**(_kv(c, "people:extra", {}) or {}), "owner": _kv(c, "people:owner", OWNER_ENV), "people": people,
                    "circles": circles, "concerts": _kv(c, "people:concerts", {}) or {}})


def create_tables(c):
    """Schema 4 (recsys.core.MIGRATIONS): the tables, and the old /data/people.json imported if there is one."""
    c.executescript(TABLES)
    if os.path.exists(PATH):
        try:
            cfg = checked(json.load(open(PATH)))
        except (ValueError, ValidationError) as e:
            raise SystemExit(f"{PATH} doesn't fit, so it can't be moved into the database: {_problem(e)}\n"
                             f"Fix it (check with: python people.py check {PATH}) and start again.")
        _write(c, cfg)
        c.execute("INSERT OR REPLACE INTO kv VALUES('people:imported_from', ?)", (json.dumps(PATH),))


def finish_import():
    """After the migration's commit: the imported file renamed, so nobody edits it expecting an effect."""
    with _db() as c:
        path = _kv(c, "people:imported_from")
        if path:
            c.execute("DELETE FROM kv WHERE k='people:imported_from'")
    if path and os.path.exists(path):
        os.replace(path, path + ".imported")
        print(time.strftime("%H:%M:%S"), f"people and circles moved from {path} into the database "
              f"(the file is now {path}.imported)", file=sys.stderr, flush=True)


def cfg():
    """The setup: {owner, people, circles, concerts}, checked. Cached; asks the database whether it changed at most
    every RECHECK seconds (changes made here update the cache at once)."""
    with _LOCK:
        now = time.monotonic()
        if _C["cfg"] is not None and now - _C["checked"] < RECHECK:
            return _C["cfg"]
        with _db() as c:
            v = _kv(c, "people:version")
            if v is None:                                    # nobody yet: the first start's household
                v = _write(c, checked(_default()))
            if v != _C["version"] or _C["cfg"] is None:
                _C.update(cfg=_read(c), version=v)
        _C["checked"] = now
        return _C["cfg"]


def save(c):
    """Replace the whole setup (the people editor, an import)."""
    c = checked(c)
    with _LOCK, _db() as d:
        v = _write(d, c)
        _C.update(cfg=c, version=v, checked=time.monotonic())


def forget_cache():
    """Tests: another database (or a change made by another process) is seen at the next cfg()."""
    _C.update(cfg=None, version=None, checked=0.0)


def owner():
    return cfg().get("owner") or OWNER_ENV


def name(u):
    return (cfg()["people"].get(u) or {}).get("name") or u


def register(u, display=None):
    """First visit of someone the sign-in proxy let in: a person with their own taste, in no circle yet. One row
    (not the whole setup rewritten); a display name from the proxy replaces a name that was just the user name."""
    cur = cfg()["people"].get(u)
    if cur is not None and not (display and cur.get("name") in (None, u)):
        return
    with _LOCK, _db() as c:
        if cur is None:
            c.execute("INSERT OR IGNORE INTO people(id, name, joined) VALUES(?,?,?)", (u, display or u, int(time.time())))
        else:
            c.execute("UPDATE people SET name=? WHERE id=?", (display, u))
        _bump(c)
    with _LOCK:
        _C["checked"] = 0.0                                 # read it back at the next cfg()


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


def _cli(args):
    """python people.py export [file] | import file | check file"""
    cmd, *rest = args or ["help"]
    if cmd == "check" and rest:
        c = checked(json.load(open(rest[0])))
        return f"{rest[0]} fits: {len(c['people'])} people, {len(c['circles'])} circles"
    from recsys import core
    core.init()
    if cmd == "export":
        out = json.dumps(cfg(), ensure_ascii=False, indent=2)
        if rest:
            open(rest[0], "w").write(out + "\n")
            return f"written to {rest[0]}"
        return out
    if cmd == "import" and rest:
        c = checked(json.load(open(rest[0])))
        save(c)
        return f"imported {rest[0]}: {len(c['people'])} people, {len(c['circles'])} circles"
    raise SystemExit(__doc__.split("Installs from")[0].split("as a file:")[1])


if __name__ == "__main__":
    try:
        print(_cli(sys.argv[1:]))
    except (ValueError, ValidationError) as e:
        sys.exit(f"doesn't fit: {_problem(e)}")
