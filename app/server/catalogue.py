"""YouTube Music's catalogue: search (+ the smarter /api/search2 with library, Spotify history and vibe search),
suggestions, the home feed, radios, albums / playlists / artists, image proxy. Lyrics: lyrics.py; versions of a song:
versions.py."""
import asyncio
import re
import time
import urllib.parse
import urllib.request

import recommend as rec
import region
import spotify as sp
from aiohttp import ClientTimeout, web
from config import EMBED_URL

from .common import YT, YT_REGION, app_http, artists, clean, item, local_language, log, off, song, thumb

RADIO = {}                        # videoId -> (ts, [songs])  (1 h cache)


async def api_search(req):
    q = req.query.get("q", "").strip()
    f = req.query.get("filter", "songs")
    if not q:
        return web.json_response([])
    res = clean(item(x) for x in await off(YT.search, q, filter=None if f == "top" else f, limit=30))
    await off(rec.track_meta_put, [x for x in res if x.get("type") == "song"])
    if f in ("songs", "videos"):
        res = await off(rec.rerank_search, res, q)                  # taste-aware + covers/karaoke down + dedupe
    return web.json_response(res)


# ---------- search intelligence (/api/search2, /api/suggest2) ----------

SIMILAR_Q = re.compile(r"^(?:songs?|music|nhạc|bài(?: hát)?|chansons?)?\s*(?:like|similar to|giống|kiểu như|như|comme|style)\s+(.+)$", re.I)
MOOD = set("""sad buon chill relax relaxing happy vui love yeu tinh rock piano acoustic guitar study focus sleep ngu workout gym
rain mua dark epic calm soft energetic upbeat dance party romantic melancholic nostalgic morning sang night dem cafe jazz
lofi indie ballad rap edm cinematic orchestral triste douce doux heavy angry emotional dreamy ambient summer winter
nhe nhang tam trang hung phan quay tre sau lang man vibe vibes mood moody haunting""".split())


async def text_vec(q):
    try:
        async with app_http().post(f"{EMBED_URL}/text", json={"q": q}, timeout=ClientTimeout(total=4)) as r:
            return (await r.json()).get("vec")
    except Exception as e:
        log("text embedding unavailable:", repr(e)[:80]); return None
# reference descriptions spanning moods / genres / instruments: their mean = the "text side" of CLAP's space
REF_PROMPTS = ["sad piano ballad", "happy upbeat pop song", "heavy metal with screaming vocals", "calm acoustic guitar",
               "energetic electronic dance music", "slow jazz with saxophone", "epic orchestral film score",
               "lo-fi hip hop beat", "rap with heavy bass", "romantic love song", "dark ambient drone",
               "folk song with banjo", "classical string quartet", "punk rock", "soul music with gospel choir",
               "reggae", "country music", "rainy day melancholic indie", "party anthem", "soft lullaby",
               "aggressive rock with distorted guitars", "dreamy synth pop", "traditional east asian folk music",
               "french chanson", "male vocal ballad with piano", "female vocal indie folk", "instrumental hip hop",
               "cinematic trailer music", "acoustic cafe music", "80s synthwave"]
TEXT_MEAN = {}


async def text_mean():
    if "v" not in TEXT_MEAN:
        vecs = [v for v in await asyncio.gather(*[text_vec(p) for p in REF_PROMPTS]) if v]
        if len(vecs) < len(REF_PROMPTS) // 2:
            return None
        import numpy as np
        TEXT_MEAN["v"] = np.mean(np.asarray(vecs, dtype=np.float32), axis=0)
    return TEXT_MEAN["v"]


def vibe_query(q):
    toks = rec._tokens(q)
    return bool(toks) and sum(t in MOOD for t in toks) >= max(1, len(toks) // 3)


async def api_search2(req):
    """All-in-one search: top result, your library, songs (taste-ranked, cleaned), 'songs like X', vibe matches,
    artists / albums / playlists."""
    q = req.query.get("q", "").strip()[:200]
    if not q:
        return web.json_response({})
    m = SIMILAR_Q.match(q)
    like_of = m.group(1).strip() if m else None
    lex = like_of or q

    async def s(filter_, query):
        try:
            return clean(item(x) for x in await off(YT.search, query, filter=filter_, limit=25))
        except Exception as e:
            log("search failed:", filter_, repr(e)[:100]); return []

    vibe = vibe_query(q) and not like_of
    top, songs, artists, albums, playlists, library, vec = await asyncio.gather(
        s(None, lex), s("songs", lex), s("artists", lex), s("albums", lex), s("playlists", lex),
        library_with_spotify(lex, 6, 3), text_vec(q) if vibe else asyncio.sleep(0, None))
    await off(rec.track_meta_put, [x for x in songs + top if x.get("type") == "song"])   # names for later (vibe, library)
    songs = await off(rec.rerank_search, songs, lex)
    out = {"q": q, "library": library, "songs": songs[:20], "artists": artists[:12], "albums": albums[:12],
           "playlists": playlists[:12]}
    if like_of and songs:                                        # "songs like X": personal similar list
        seed = songs[0]
        sim = await radio(seed["videoId"])
        out["similar"] = {"seed": seed, "songs": await off(rec.rank, sim, [], [], {seed["videoId"]}, 25)}
    if vec:
        out["vibe"] = await off(rec.semantic, vec, 20, await text_mean())
    # top result: your library when it clearly matches > YouTube's own top pick (a song version preferred over
    # its music video) ; vibe queries have none (the vibe list leads)
    ql = rec.norm(lex)
    yt = top[0] if top else None
    if yt and yt.get("type") == "song" and songs and rec.norm(songs[0]["title"]).startswith(rec.norm(yt["title"])[:12]):
        yt = songs[0]
    lib = library[0] if library and rec.norm(library[0]["title"]).startswith(ql[: max(4, len(ql) // 2)]) else None
    named = next((a["title"] for a in artists[:3] if rec.norm(a["title"]) == ql), None)
    if named:                                                    # you searched an artist by name: interest signal
        await off(rec.record, {"event": "search_artist", "artist": named, "q": q})
    out["top"] = None if vibe else (lib or yt)
    out["intent"] = "similar" if like_of else "vibe" if vibe else "lookup"
    return web.json_response(out)


# ---------- old Spotify history (spotify.py) ----------

async def sp_resolve(songs, limit=4):
    """Spotify songs without a YouTube Music id: look up <= limit of them (cached, misses too); -> playable songs."""
    out, looked = [], 0
    for s in songs:
        if not s.get("videoId") and not s.get("tried") and looked < limit:
            looked += 1
            try:
                res = clean(item(x) for x in await off(YT.search, f"{s['artist']} {s['title']}", filter="songs", limit=5))
            except Exception as e:
                log("spotify match failed:", repr(e)[:100]); continue
            r = sp.match(s, res)
            await off(sp.remember, s, r)
            if r:
                await off(rec.track_meta_put, [r]); s["videoId"] = r["videoId"]; s["_r"] = r
        if s.get("videoId") and s["videoId"] not in {x["videoId"] for x in out}:
            m = s.get("_r") or {}
            out.append({"type": "song", "videoId": s["videoId"], "title": m.get("title") or s["title"],
                        "artist": m.get("artist") or s["artist"], "album": m.get("album") or s.get("album") or "",
                        "thumb": m.get("thumb") or f"https://i.ytimg.com/vi/{s['videoId']}/hqdefault.jpg",
                        "duration": m.get("duration"), "why": "from your Spotify years"})
    return out


async def library_with_spotify(q, n, lookups):
    mine = await off(rec.library_search, q, n)
    if len(mine) >= n:
        return mine
    hits = [s for _, s in await off(sp.search, q, rec.me(), n)]
    have = {x["videoId"] for x in mine}
    extra = await sp_resolve([s for s in hits if lookups or s.get("videoId")], lookups)
    return (mine + [x for x in extra if x["videoId"] not in have])[:n]


async def api_suggest2(req):
    q = req.query.get("q", "").strip()[:100]
    if not q:
        return web.json_response({"suggestions": [], "library": []})
    sug, lib = await asyncio.gather(off(YT.get_search_suggestions, q), library_with_spotify(q, 3, 0), return_exceptions=True)
    return web.json_response({"suggestions": (sug if isinstance(sug, list) else [])[:7],
                              "library": lib if isinstance(lib, list) else []})


async def api_suggest(req):
    q = req.query.get("q", "").strip()
    if not q:
        return web.json_response([])
    try:
        res = await off(YT.get_search_suggestions, q)
    except Exception:
        res = []
    return web.json_response(res[:8])


HOME = {"ts": 0, "data": []}


async def api_home(req):
    """With KASSETTO_REGION: that country's charts and the local-language parts of its home feed first; then the
    regular feed."""
    if time.time() - HOME["ts"] < 1800 and HOME["data"]:
        return web.json_response(HOME["data"])

    async def get(fn, *a, **k):
        try:
            return await off(fn, *a, **k)
        except Exception as e:
            log("home source failed:", repr(e)[:120]); return None

    nothing = asyncio.sleep(0, None)
    home, home_reg, charts = await asyncio.gather(
        get(YT.get_home, limit=8),
        get(YT_REGION.get_home, limit=8) if YT_REGION and region.LANGUAGE else nothing,
        get(YT_REGION.get_charts, country=region.CODE) if YT_REGION else nothing)
    out = []
    if charts:
        top = clean(item({**x, "resultType": "playlist"}) for x in charts.get("videos") or [])
        top += clean(item({**x, "resultType": "artist"}) for x in (charts.get("artists") or [])[:20])
        if top:
            out.append({"title": f"Top in {region.NAME}", "items": top, "regional": True})
    for sec in home_reg or []:
        items = clean(item(x) for x in sec.get("contents") or [])
        if items and sum(local_language(i.get("title")) or local_language(i.get("artist") or i.get("sub")) for i in items) >= 0.4 * len(items):
            out.append({"title": f"{sec.get('title')} · {region.NAME}", "items": items[:20], "regional": True})
    for sec in home or []:
        items = clean(item(x) for x in sec.get("contents") or [])
        if items:
            out.append({"title": sec.get("title"), "items": items[:20]})
    HOME.update(ts=time.time(), data=out)
    return web.json_response(out)


async def radio(vid, limit=50):
    hit = RADIO.get(vid)
    if hit and time.time() - hit[0] < 3600:
        return hit[1]
    r = await off(YT.get_watch_playlist, videoId=vid, radio=True, limit=limit)
    songs = clean(song(t) for t in r.get("tracks") or [])
    RADIO[vid] = (time.time(), songs)
    await off(rec.track_meta_put, songs)
    if len(RADIO) > 300:
        for k in sorted(RADIO, key=lambda k: RADIO[k][0])[:100]:
            RADIO.pop(k, None)
    return songs


async def api_radio(req):
    return web.json_response(await radio(req.query["videoId"]))


IMG_HOSTS = ("lh3.googleusercontent.com", "i.ytimg.com", "yt3.ggpht.com", "yt3.googleusercontent.com", "i9.ytimg.com")
IMG = {}


async def img(req):
    """Same-origin copy of a cover (Google hosts only) so the page can read its colours (canvas)."""
    u = req.query.get("u", "")
    host = urllib.parse.urlparse(u).hostname or ""
    if not u.startswith("https://") or host not in IMG_HOSTS:
        raise web.HTTPBadRequest(text="host not allowed")
    if u not in IMG:
        async with req.app["http"].get(u) as r:
            if r.status != 200 or not r.headers.get("Content-Type", "").startswith("image/"):
                raise web.HTTPBadGateway()
            body = await r.read()
        if len(body) > 2 << 20:
            raise web.HTTPBadGateway()
        IMG[u] = (r.headers["Content-Type"], body)
        while len(IMG) > 200:
            IMG.pop(next(iter(IMG)))
    ct, body = IMG[u]
    return web.Response(body=body, content_type=ct, headers={"Cache-Control": "private, max-age=604800"})


async def api_album(req):
    a = await off(YT.get_album, req.query["id"])
    cover = thumb(a, 544)
    return web.json_response({"title": a.get("title"), "sub": " · ".join(v for v in (artists(a), str(a.get("year") or "")) if v),
                              "thumb": cover, "tracks": clean(song(t, a.get("title"), thumb(a, 226)) for t in a.get("tracks") or [])})


async def api_playlist(req):
    p = await off(YT.get_playlist, req.query["id"], limit=300)
    au = p.get("author")
    return web.json_response({"title": p.get("title"), "sub": au.get("name") if isinstance(au, dict) else (au or ""),
                              "thumb": thumb(p, 544), "tracks": clean(song(t) for t in p.get("tracks") or [])})


async def api_artist(req):
    a = await off(YT.get_artist, req.query["id"])
    songs = (a.get("songs") or {}).get("results") or []
    tracks = clean(song(t) for t in songs)
    sb = (a.get("songs") or {}).get("browseId")
    if sb:                                                      # the artist's full "Songs" playlist
        try:
            p = await off(YT.get_playlist, sb, limit=100)
            tracks = clean(song(t) for t in p.get("tracks") or []) or tracks
        except Exception:
            pass
    albums = clean(item({**x, "resultType": "album"}) for x in (a.get("albums") or {}).get("results") or [])
    singles = clean(item({**x, "resultType": "album"}) for x in (a.get("singles") or {}).get("results") or [])
    return web.json_response({"title": a.get("name"), "sub": "Artist", "thumb": thumb(a, 544),
                              "tracks": tracks, "albums": albums + singles})
