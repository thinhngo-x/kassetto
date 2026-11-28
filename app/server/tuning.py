"""Speaker tuning for the Nest (rendered by the embed service: ffmpeg). The Nest plays files from the audio-only
port, so it gets a version tuned for a small mono speaker: levelled to SPEAKER["lufs"], sub-bass removed, warmth /
less harshness, the circle's bass & treble, gentle compression, proper mono mix (embed.py speaker_version, ~3-5 s
per song). The next song is prepared while one plays; a song not downloaded yet plays as the original (tuned in the
background for next time); a version not ready within 25 s falls back to the original. Setting belongs to the
speaker's circle (like wake-up music)."""
import asyncio
import json
import os
import re
import time

import library as lib
import people
import recommend as rec
from aiohttp import ClientTimeout, web
from config import EMBED_URL

from .cast import _cast_ok, _wake_key
from .common import app_http, log, off
from .streaming import CACHE, cached, start_download, stream


SPEAKER_DEFAULT = {"on": True, "bass": 0, "treble": 0, "lufs": -14}
SPK_JOBS = {}


def speaker_cfg():
    return {**SPEAKER_DEFAULT, **(lib.setting("speaker", {}, user=_wake_key()) or {})}


async def speaker_version(vid, cfg):
    """-> path of the tuned file, or None (then the original plays)."""
    p = {"lufs": float(cfg["lufs"]), "bass": float(cfg["bass"]), "treble": float(cfg["treble"])}
    key = (vid, json.dumps(p, sort_keys=True))
    if key not in SPK_JOBS:
        async def job():
            t0 = time.time()
            if not cached(vid)[0]:
                d = start_download(vid, 0)
                while not cached(vid)[0] and not d.error and time.time() - t0 < 40:
                    await asyncio.sleep(0.2)
            if not cached(vid)[0]:
                return None
            async with app_http().post(f"{EMBED_URL}/speaker", json={"vid": vid, "p": p},
                                       timeout=ClientTimeout(total=120)) as r:
                f = (await r.json()).get("file")
            return os.path.join(CACHE, f) if f else None
        SPK_JOBS[key] = asyncio.ensure_future(job())
        if len(SPK_JOBS) > 300:
            for k in [k for k, v in SPK_JOBS.items() if v.done()][:150]:
                SPK_JOBS.pop(k, None)
    fut = SPK_JOBS[key]
    try:
        f = await asyncio.wait_for(asyncio.shield(fut), 25)
    except Exception as e:
        if fut.done():
            SPK_JOBS.pop(key, None)                               # failed: try again next time
        log("speaker version", vid, "not ready, playing the original:", repr(e)[:80])
        return None
    if not f or not os.path.exists(f):
        SPK_JOBS.pop(key, None)
        return None
    return f


async def nest_stream(req):
    """/stream/<id> on the audio-only port (= the Nest): the speaker-tuned version when switched on."""
    vid = req.match_info["vid"]
    if re.fullmatch(r"[\w-]{11}", vid):
        cfg = await off(speaker_cfg)
        if cfg["on"] and not cached(vid)[0]:                     # cold: play the original now, tune it for next time
            asyncio.ensure_future(speaker_version(vid, cfg))
        elif cfg["on"]:
            f = await speaker_version(vid, cfg)
            if f:
                os.utime(f)
                return web.FileResponse(f, headers={"Content-Type": "audio/webm", "Cache-Control": "private, max-age=86400"})
    return await stream(req)


async def api_speaker(req):
    if req.method == "POST":
        _cast_ok()
        b = await req.json()
        cur = await off(speaker_cfg)
        cur.update({k: b[k] for k in ("on", "bass", "treble") if k in b})
        cur["bass"] = max(-6.0, min(6.0, float(cur["bass"]))); cur["treble"] = max(-6.0, min(6.0, float(cur["treble"])))
        await off(lib.set_setting, "speaker", cur, _wake_key())
    return web.json_response({**await off(speaker_cfg), "allowed": people.can_cast(rec.me())})
