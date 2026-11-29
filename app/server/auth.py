"""Who is listening. Sign-in modes (KASSETTO_AUTH):

  none   (default) one person, no sign-in: every request is the owner (KASSETTO_OWNER), the user header is ignored.
         Anyone who can reach port 8090 is the owner: keep it on a private network.
  proxy  behind a sign-in proxy (Authelia, Authentik, oauth2-proxy, …) that sets a user header
         (KASSETTO_AUTH_HEADER, default Remote-User; display name: KASSETTO_AUTH_NAME_HEADER, default Remote-Name).
         The header is accepted only from KASSETTO_TRUSTED_PROXIES (comma-separated addresses / networks, required);
         requests from anywhere else are refused, and requests without the header too. New people are registered
         on their first visit.
  dev    development only (docker-compose.dev.yml): the header is trusted from anywhere, no header = the owner.

The audio-only port (8091) is for the speaker, which can't sign in: /stream and /prefetch there need a token
(config.stream_token) under a key kept in the database, which castplayer.py gets from the app.
"""
import hmac, ipaddress, re, secrets, sqlite3, urllib.parse

from aiohttp import web

import people
import recommend as rec
from config import env, stream_token

MODES = ("none", "proxy", "dev")
MODE = (env("AUTH", "none") or "none").lower()
HEADER = env("AUTH_HEADER", "Remote-User")
NAME_HEADER = env("AUTH_NAME_HEADER", "Remote-Name")
TRUSTED = [ipaddress.ip_network(x.strip(), strict=False) for x in (env("TRUSTED_PROXIES", "") or "").split(",") if x.strip()]
USER_RE = re.compile(r"[\w.@+-]{1,64}")
# Served to anyone, no user needed: the health check, and what a browser fetches to install the app (the
# manifest, its icons, the service worker). Browsers often fetch those without the session, or a sign-in
# proxy's bypass rule lets them through without a user header; none of them holds anything personal.
OPEN_PATHS = {"/healthz", "/manifest.webmanifest", "/icon-192.png", "/icon-512.png", "/sw.js"}


# ---------- requests from other sites ----------
# A web page you open can make your browser send requests to Kassetto (it's on your network; with KASSETTO_AUTH=none
# nothing else stops them). Three checks, before any handler:
#  - a request that changes something (POST / PUT / PATCH / DELETE) sent by a browser carries Origin: it must be
#    Kassetto's own address (the Host, the trusted proxy's X-Forwarded-Host, or KASSETTO_HOSTS). No Origin = not a
#    browser page (curl, the routines service): allowed.
#  - a body must be JSON: another site's HTML form can't send that without the browser asking first (CORS).
#  - DNS rebinding (a name of the attacker's pointing at your server: same-origin to the browser): with
#    KASSETTO_AUTH=none the Host must be an IP address, localhost, a .local or one-word name, or in KASSETTO_HOSTS.
#    Behind a sign-in proxy the proxy only serves its own names.
HOSTS = {h.strip().lower() for h in (env("HOSTS", "") or "").split(",") if h.strip()}
WRITES = {"POST", "PUT", "PATCH", "DELETE"}


def _hostport(h):
    """host[:port] lowercased, the default port dropped (browsers leave it out of Origin)."""
    h = (h or "").strip().lower()
    for d in (":80", ":443"):
        if h.endswith(d):
            return h[: -len(d)]
    return h


def _plain_host(h):
    """The host without port or IPv6 brackets."""
    h = _hostport(h)
    if h.startswith("["):
        return h[1:h.find("]")]
    return h.rsplit(":", 1)[0] if h.count(":") == 1 else h


def _local_name(h):
    host = _plain_host(h)
    try:
        ipaddress.ip_address(host); return True
    except ValueError:
        pass
    return host == "localhost" or host.endswith(".local") or "." not in host or host in HOSTS or _hostport(h) in HOSTS


def own_addresses(req):
    """What this server is called in this request: the Host, the proxy's X-Forwarded-Host (when it's a trusted
    proxy), KASSETTO_HOSTS."""
    out = {_hostport(req.host)} | HOSTS
    fwd = req.headers.get("X-Forwarded-Host")
    if fwd and _trusted(req.remote):
        out.add(_hostport(fwd.split(",")[0]))
    return out


def check_request(req):
    """Refuse what another site's page made the browser send (403 / 415, with what to set if it's you)."""
    if MODE == "none" and not _local_name(req.host):
        raise web.HTTPForbidden(text=f"Kassetto doesn't answer to the name {_plain_host(req.host)!r} (a protection "
                                     "against other sites). If that's your address for it: KASSETTO_HOSTS=" +
                                     _plain_host(req.host))
    if req.method not in WRITES:
        return
    origin = req.headers.get("Origin")
    if origin is not None:
        netloc = urllib.parse.urlsplit(origin).netloc if origin != "null" else ""
        if not netloc or _hostport(netloc) not in own_addresses(req):
            raise web.HTTPForbidden(text=f"refused: a request from another site ({origin}). If that's your address for "
                                         f"Kassetto: KASSETTO_HOSTS={_plain_host(netloc) or '…'}")
    if (req.content_length or req.headers.get("Transfer-Encoding")) and req.content_type != "application/json":
        raise web.HTTPUnsupportedMediaType(text="send JSON (Content-Type: application/json)")


def check_config():
    """-> a warning to log, or raises SystemExit for a setup that would be unsafe."""
    if MODE not in MODES:
        raise SystemExit(f"KASSETTO_AUTH={MODE!r}: use one of {', '.join(MODES)}")
    if MODE == "proxy" and not TRUSTED:
        raise SystemExit("KASSETTO_AUTH=proxy needs KASSETTO_TRUSTED_PROXIES (the sign-in proxy's address or network)")
    if MODE == "dev":
        return "KASSETTO_AUTH=dev: the user header is trusted from anywhere. For development only."
    return None


def _trusted(addr):
    try:
        ip = ipaddress.ip_address((addr or "").split("%")[0])
    except ValueError:
        return False
    return any(ip in n for n in TRUSTED)


def identify(req):
    """-> (user, display name or None) for this request, or raises 401 / 403."""
    if MODE == "none":
        return people.owner(), None
    raw = req.headers.get(HEADER, "")
    if MODE == "proxy":
        if not _trusted(req.remote):
            raise web.HTTPForbidden(text="sign in through the sign-in proxy")
        if not raw:
            raise web.HTTPUnauthorized(text=f"no {HEADER} header from the sign-in proxy")
    user = (raw or people.owner()).strip().lower()
    if not USER_RE.fullmatch(user):
        raise web.HTTPBadRequest(text="unusable user name")
    return user, req.headers.get(NAME_HEADER) or None


# ---------- the audio-only port ----------

_KEY = {}


def stream_key():
    """A random key made once and kept in the database (it survives restarts: a running speaker queue keeps working)."""
    if "k" not in _KEY:
        with rec.db() as c:
            r = c.execute("SELECT v FROM kv WHERE k='stream_key'").fetchone()
            if not r:
                k = secrets.token_hex(16)
                try:
                    c.execute("INSERT INTO kv VALUES('stream_key', ?)", (k,))
                except sqlite3.IntegrityError:
                    pass
                r = c.execute("SELECT v FROM kv WHERE k='stream_key'").fetchone()
        _KEY["k"] = r[0]
    return _KEY["k"]


def check_stream_token(req):
    vid = req.match_info.get("vid", "")
    if not hmac.compare_digest(req.query.get("t", ""), stream_token(stream_key(), vid)):
        raise web.HTTPForbidden(text="the audio port serves the speaker only")
