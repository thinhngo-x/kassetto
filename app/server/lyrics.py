"""Lyrics: YouTube Music (often time-synced) first, LRCLIB (lrclib.net, open, no key) as fallback; cached; phonetics
for Korean / Japanese / Chinese / other scripts (/api/lyrics)."""
import json
import re
import urllib.parse
import urllib.request

import phonetics
import recommend as rec
from aiohttp import web
from config import USER_AGENT

from .common import YT, log, off, song
from .versions import _sim, first_artist, song_title


LRC_LINE = re.compile(r"\[(\d+):(\d+(?:\.\d+)?)\]\s*(.*)")


def _lyrics_ytm(vid):
    w = YT.get_watch_playlist(videoId=vid, limit=1)
    b = w.get("lyrics")
    if not b:
        return None
    l = YT.get_lyrics(b, timestamps=True)
    ls = l.get("lyrics")
    if isinstance(ls, list) and ls:
        lines = [{"t": round(x.start_time / 1000, 2), "text": x.text} for x in ls]
        return {"synced": True, "lines": lines, "source": re.sub(r"^Source:\s*", "", l.get("source") or "") or "YouTube Music"}
    if isinstance(ls, str) and ls.strip():
        return {"synced": False, "lines": [{"t": None, "text": x} for x in ls.splitlines()],
                "source": re.sub(r"^Source:\s*", "", l.get("source") or "") or "YouTube Music"}
    return None


def _lyrics_ytm_song(title, artist, duration):
    """Video without lyrics: use the official YouTube Music audio track of the same song, if it clearly matches."""
    t, a = song_title(title, artist), first_artist(artist)
    for x in YT.search(f"{a} {t}", filter="songs", limit=5)[:5]:
        s = song(x)
        if not s:
            continue
        ok_t = _sim(song_title(s["title"], s["artist"]), t) >= 0.75
        ok_a = any(_sim(a, p) >= 0.7 for p in re.split(r",| & ", s["artist"]))
        ok_d = not duration or not s.get("duration") or abs(s["duration"] - duration) <= 15
        if ok_t and ok_a and ok_d:
            r = _lyrics_ytm(s["videoId"])
            if r:
                return r
    return None


def _lyrics_lrclib(title, artist, duration):
    t, a = song_title(title, artist), first_artist(artist)
    q = urllib.parse.urlencode({"track_name": t, "artist_name": a})
    req = urllib.request.Request(f"https://lrclib.net/api/search?{q}", headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=12) as r:
        res = json.load(r)
    good = []
    for x in res or []:                                       # only accept a result that is clearly this song
        st, sa = _sim(x.get("trackName"), t), _sim(x.get("artistName"), a)
        dd = abs((x.get("duration") or 0) - duration) if duration and x.get("duration") else 0
        if st >= 0.75 and sa >= 0.6 and dd <= 15:
            good.append((not x.get("syncedLyrics"), dd, -st - sa, x))
    if not good:
        return None
    best = sorted(good, key=lambda g: g[:3])[0][3]
    if best.get("syncedLyrics"):
        lines = []
        for ln in best["syncedLyrics"].splitlines():
            m = LRC_LINE.match(ln)
            if m:
                lines.append({"t": round(int(m.group(1)) * 60 + float(m.group(2)), 2), "text": m.group(3)})
        if lines:
            return {"synced": True, "lines": lines, "source": "LRCLIB"}
    if best.get("plainLyrics"):
        return {"synced": False, "lines": [{"t": None, "text": x} for x in best["plainLyrics"].splitlines()], "source": "LRCLIB"}
    return None


def _lyrics(vid, title, artist, duration):
    hit = rec.lyrics_get(vid)
    if hit is not None:
        return hit
    out = None
    for fn in (lambda: _lyrics_ytm(vid), lambda: _lyrics_ytm_song(title, artist, duration),
               lambda: _lyrics_lrclib(title, artist, duration)):
        try:
            r = fn()
        except Exception as e:
            log("lyrics source failed:", repr(e)[:120]); r = None
        if r and (r["synced"] or not out):
            out = r
            if r["synced"]:
                break
    out = out or {"synced": False, "lines": [], "source": None}
    rec.lyrics_put(vid, out)
    return out


async def api_lyrics(req):
    vid = req.query["videoId"]
    if not re.fullmatch(r"[\w-]{11}", vid):
        raise web.HTTPBadRequest()
    dur = req.query.get("duration")
    out = await off(_lyrics, vid, req.query.get("title", ""), req.query.get("artist", ""),
                    float(dur) if dur and dur.replace(".", "", 1).isdigit() else None)
    if out and out.get("lines"):
        try:                                                     # phonetics for Korean / Japanese / Chinese / ...
            roman = await off(phonetics.romanize, [ln.get("text") or "" for ln in out["lines"]])
            if roman:
                out = {**out, "lines": [{**ln, "roman": r} if r else ln for ln, r in zip(out["lines"], roman)]}
        except Exception as e:
            log("phonetics:", repr(e)[:100])
    return web.json_response(out)
