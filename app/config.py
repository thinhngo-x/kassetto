"""Settings from the environment: KASSETTO_<NAME>, else YTM_<NAME> (installs from before the rename), else a
neutral default. Shared by the app and the embed service (copied into both images)."""
import os


def env(name, default=None):
    for k in (f"KASSETTO_{name}", f"YTM_{name}"):
        v = os.environ.get(k)
        if v not in (None, ""):
            return v
    return default


def _db_path():
    """/data/kassetto.db; an install from before the rename keeps its /data/ytm.db."""
    p = env("DB")
    if p:
        return p
    new, old = "/data/kassetto.db", "/data/ytm.db"
    return old if os.path.exists(old) and not os.path.exists(new) else new


DB = _db_path()
CACHE = env("CACHE", "/data/cache")
DATA = os.path.dirname(DB) or "."
PORT = int(env("PORT", "8090"))                         # the app (web page + API)
AUDIO_PORT = int(env("AUDIO_PORT", "8091"))             # audio for Cast speakers, signed URLs only
LISTEN = env("LISTEN", "0.0.0.0")                       # the address both listen on (host networking: e.g. the LAN's)
EMBED_URL = env("EMBED_URL", "http://kassetto-embed:8099").rstrip("/")
# open music services (LRCLIB, ListenBrainz) ask clients to say who they are, with a link (the project, not a person)
USER_AGENT = "Kassetto/0.4 (self-hosted music player; +https://github.com/thinhngo-x/kassetto)"


def stream_token(key, vid):
    """Token for the audio-only port: /stream/<vid>?t=… (the speaker can't sign in, so its URLs carry this)."""
    import hashlib, hmac
    return hmac.new(key.encode(), vid.encode(), hashlib.sha256).hexdigest()[:24]
