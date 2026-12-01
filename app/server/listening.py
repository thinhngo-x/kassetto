"""What you do and what Kassetto knows about you: events (plays, likes, signals -> recsys), ListenBrainz
scrobbles and sync, /api/me, likes, prefs, taste report, Spotify history setting."""
import asyncio
import time

import devices as dev
import library as lib
import people
import recommend as rec
import spotify as sp
from aiohttp import web

from .cast import speaker, speaker_device
from .common import log, off
from .models import AutoplayMix, DeviceReport, Event, Listen, SpotifySetting, body


async def api_spotify(req):
    if req.method == "POST":
        d = await body(req, SpotifySetting)
        await off(lib.set_setting, "spotify_prior", d.prior)
    return web.json_response({"has": await off(sp.has, rec.me()), "prior": await off(lib.setting, "spotify_prior", True)})


async def api_autoplay_mix(req):
    """GET / POST {mix}: your Autoplay's share of songs you know ("familiar", "balanced", "discover")."""
    if req.method == "POST":
        d = await body(req, AutoplayMix)
        await off(lib.set_setting, "autoplay_mix", d.mix)
    return web.json_response({"mix": await off(lib.setting, "autoplay_mix", "balanced")})


async def api_event(req):
    """POST an outcome or signal (models.Event; a search that named an artist has q and no videoId)."""
    ev = await body(req, Event)
    await off(rec.record, ev.model_dump(exclude_none=True))
    return web.json_response({"ok": True})


async def api_device(req):
    """POST {id, name, state}: what this device plays now. -> {"cmd": "pause" | null} (asked by another device)."""
    r = await body(req, DeviceReport)
    cmd = await off(dev.device_put, rec.me(), r.id, r.name, r.state.model_dump(exclude_none=True))
    return web.json_response({"cmd": cmd})


async def api_devices(req):
    """GET ?self=<this device's id>: your other devices, most recent first; first the speaker while something plays
    there (for everyone allowed to use it)."""
    out = await off(dev.devices, rec.me(), req.query.get("self"))
    if people.can_cast(rec.me()) and speaker():
        try:
            spk = await off(speaker_device)
        except Exception as e:
            log("speaker device:", repr(e)[:100]); spk = None
        if spk:
            out.insert(0, spk)
    return web.json_response(out)


async def api_device_pause(req):
    """POST: ask another of your devices to pause (it gets it with its next report, within ~20 s)."""
    ok = await off(dev.device_cmd, rec.me(), req.match_info["dev"], "pause")
    if not ok:
        raise web.HTTPNotFound(text="no such device")
    return web.json_response({"ok": True})


async def api_me(req):
    me = await off(people.public, rec.me())
    spk = await off(speaker)
    me["speaker"] = spk["name"] if spk else None                 # cast only with a speaker set up
    me["can_cast"] = bool(me["can_cast"] and spk)
    return web.json_response(me)


async def api_likes(req):
    return web.json_response(await off(rec.liked_tracks))


async def api_prefs(req):
    return web.json_response(await off(rec.prefs))


async def api_taste(req):
    return web.json_response(await off(rec.stats))


async def api_report(req):
    """The recommender report to share with the project (recsys/share.py): the owner's covers everyone (as
    "person 1", "person 2"), anyone else's only themselves. Nothing is sent from here."""
    from recsys import share
    rep = await off(share.report, None if rec.me() == people.owner() else [rec.me()])
    url, inside = share.issue_url(rep)
    return web.json_response({"report": rep, "text": share.text(rep), "url": url, "prefilled": inside})


async def lb_sync_loop(app):
    while True:
        try:
            n = await off(rec.sync_listenbrainz)
            if n:
                log(f"listenbrainz: +{n} listens")
        except Exception as e:
            log("listenbrainz sync failed:", repr(e))
        await asyncio.sleep(1800)


# ---------- ListenBrainz ----------

async def api_listen(req):
    b = await body(req, Listen)
    _, token, _ = await off(people.lb_account, rec.me())          # own account / the one you scrobble as / none
    if not token or not b.artist or not b.title:
        return web.json_response({"ok": False, "reason": "no token or metadata"})
    info: dict[str, str | int] = {"media_player": "Kassetto", "submission_client": "kassetto",
                                  "music_service": "music.youtube.com",
                                  "origin_url": f"https://music.youtube.com/watch?v={b.videoId or ''}"}
    meta: dict[str, object] = {"artist_name": b.artist, "track_name": b.title, "additional_info": info}
    if b.album:
        meta["release_name"] = b.album
    if b.duration:
        info["duration_ms"] = int(b.duration * 1000)
    lt = b.type
    listen: dict[str, object] = {"track_metadata": meta}
    if lt == "single":
        listen["listened_at"] = b.listened_at or int(time.time())
    async with req.app["http"].post("https://api.listenbrainz.org/1/submit-listens",
                                    json={"listen_type": lt, "payload": [listen]},
                                    headers={"Authorization": f"Token {token}"}) as r:
        ok = r.status == 200
        if not ok:
            log("listenbrainz", r.status, (await r.text())[:200])
    return web.json_response({"ok": ok})
