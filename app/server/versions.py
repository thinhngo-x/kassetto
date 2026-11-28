"""Versions of a song (live, acoustic, remix, cover…: /api/versions), the audio track behind a music video
(audio_version), and the title helpers lyrics use too (song_title, first_artist)."""
import re
import time

import recommend as rec
from aiohttp import web

from .common import YT, log, off, song


VIDEO_TAGS = re.compile(r"\s*[\(\[【][^\)\]】]*(official|clip|video|vidéo|lyric|audio|mv|m/v|hd|4k|visualizer|visualiser|"
                        r"karaoke|vietsub|engsub|live session|performance)[^\)\]】]*[\)\]】]", re.I)


def _sim(a, b):
    import difflib
    return difflib.SequenceMatcher(None, rec.norm(a), rec.norm(b)).ratio()


def song_title(title, artist):
    """'Clou - Comme au cinéma [clip officiel]' + 'Clou' -> 'Comme au cinéma' (video titles -> the song title)."""
    t = VIDEO_TAGS.sub("", title or "").strip()
    t = re.sub(r"\s*[\(\[](feat|ft)\.?[^\)\]]*[\)\]]", "", t, flags=re.I).strip()
    arts0 = [rec.norm(a) for a in re.split(r",| & | x | feat\.? | ft\.? ", artist or "") if a.strip()]
    if " | " in t or " ｜ " in t:                              # "Artist | Song | Official MV"
        parts = [x.strip() for x in re.split(r" [|｜] ", t)]
        keep = [x for x in parts if x and not re.search(r"official|music video|lyric|audio|\bmv\b|vietsub|clip", x, re.I)
                and not any(a and (a == rec.norm(x) or a in rec.norm(x) and len(rec.norm(x)) - len(a) < 4) for a in arts0)]
        if keep:
            t = keep[0]
    if " - " in t:
        left, right = [x.strip() for x in t.split(" - ", 1)]
        arts = [rec.norm(a) for a in re.split(r",| & | x | feat\.? | ft\.? ", artist or "") if a.strip()]
        if any(a and (a in rec.norm(left) or rec.norm(left) in a) for a in arts):
            t = right                                          # "Artist - Song"
        elif any(a and a in rec.norm(right) for a in arts):
            t = left                                           # "Song - Artist"
        elif re.search(r"remaster|version|mix|edit|live|acoustic", right, re.I):
            t = left                                           # "Song - Remastered 2011"
    return t.strip(" -|") or title


def first_artist(artist):
    return re.split(r",| & | feat\.? | ft\.? ", artist or "")[0].strip()


# Version words: a music video is only exchanged for an audio track of the SAME version (a live / acoustic /
# remix video stays itself unless YouTube Music has that same version as an audio track).
VERSION_WORDS = {"live": "live", "en vivo": "live", "en directo": "live", "en concert": "live", "concert": "live", "in concert": "live", "trực tiếp": "live",
                 "acoustic": "acoustic", "acústico": "acoustic", "acoustique": "acoustic", "unplugged": "acoustic", "mộc": "acoustic",
                 "remix": "remix", "rmx": "remix", "mix": "mix", "edit": "edit", "cover": "cover", "piano": "piano",
                 "instrumental": "instrumental", "beat": "instrumental", "karaoke": "karaoke", "orchestral": "orchestral",
                 "symphonic": "orchestral", "acapella": "acapella", "a cappella": "acapella", "demo": "demo",
                 "session": "session", "sped up": "sped", "slowed": "slowed", "reverb": "slowed", "nightcore": "sped",
                 "8d": "8d", "lofi": "lofi", "lo-fi": "lofi", "mashup": "mashup", "version": "version", "ver.": "version"}


_VW = re.compile(r"(?<![\w])(" + "|".join(sorted(map(re.escape, VERSION_WORDS), key=len, reverse=True)) + r")(?![\w])", re.I)


def version_tags(title):
    t = re.sub(r"official (music )?video|official audio|video oficial|clip officiel|official mv", " ", (title or "").lower())
    return {VERSION_WORDS[m.lower()] for m in _VW.findall(t)}


AUDIO_OF = {}                     # videoId -> the audio-track id of the same song + version (or itself)


def audio_version(vid):
    """For radio seeds picked by Kassetto (autoplay, Your mix): YouTube Music's radio follows the seed's type (a music
    video seed -> ~all music videos, with intros / skits / video mixes; an audio-track seed -> 48/50 audio tracks,
    measured 2026-11-24). So a music-video seed is swapped for its audio track when one clearly matches: same
    title, artist, duration +-15 s and the same version words. What the user chose to play is never swapped."""
    if vid in AUDIO_OF:
        return AUDIO_OF[vid]
    out = vid
    try:
        w = (YT.get_watch_playlist(videoId=vid, limit=1).get("tracks") or [{}])[0]
        if w.get("videoType") not in (None, "MUSIC_VIDEO_TYPE_ATV") and song(w):
            s0 = song(w)
            t, a, tags = song_title(s0["title"], s0["artist"]), first_artist(s0["artist"]), version_tags(s0["title"])
            for x in YT.search(f"{a} {t}", filter="songs", limit=5)[:5]:
                c = song(x)
                if (c and _sim(song_title(c["title"], c["artist"]), t) >= 0.75
                        and any(_sim(a, p) >= 0.7 for p in re.split(r",| & ", c["artist"]))
                        and (not s0.get("duration") or not c.get("duration")          # videos add intros/outros/skits
                             or -90 <= c["duration"] - s0["duration"] <= 15)
                        and version_tags(c["title"]) == tags):
                    out = c["videoId"]
                    log(f"radio seed {vid} ({s0['title'][:40]}) -> audio track {out}")
                    break
    except Exception as e:
        log("audio_version", vid, str(e)[:100])
    AUDIO_OF[vid] = out
    if len(AUDIO_OF) > 2000:
        AUDIO_OF.clear()
    return out


VERSION_LABEL = {"live": "Live", "acoustic": "Acoustic", "remix": "Remix", "mix": "Mix", "edit": "Edit", "cover": "Cover",
                 "piano": "Piano", "instrumental": "Instrumental", "karaoke": "Karaoke", "orchestral": "Orchestral",
                 "acapella": "A cappella", "demo": "Demo", "session": "Session", "sped": "Sped up", "slowed": "Slowed",
                 "8d": "8D", "lofi": "Lo-fi", "mashup": "Mashup", "version": "Version"}


VERSIONS = {}                     # videoId -> (time, response)


def base_title(title, artist):
    """'In the End (Live In Texas)' -> 'In the End': the song itself, without any version / edition part."""
    return re.sub(r"\s*[\(\[【].*?[\)\]】]|\s+[-–]\s+.*$", "", song_title(title, artist)).strip() or title


def _versions(vid):
    """Every version YouTube Music has of a song: audio tracks + videos of the same base title by the same
    artist (labelled Original / Live / Acoustic / Remix / … / Music video), plus covers by other artists."""
    from concurrent.futures import ThreadPoolExecutor
    w = (YT.get_watch_playlist(videoId=vid, limit=1).get("tracks") or [{}])[0]
    s0 = song(w)
    if not s0:
        return {"title": "Other versions", "sub": "", "tracks": []}
    t, a = base_title(s0["title"], s0["artist"]), first_artist(s0["artist"])
    queries = [(f"{a} {t}", "songs"), (f"{a} {t}", "videos"), (f"{a} {t} live", "songs"),
               (f"{a} {t} acoustic", "songs"), (f"{t} cover", "songs"), (f"{a} {t} live", "videos")]
    with ThreadPoolExecutor(6) as ex:
        results = list(ex.map(lambda q: [(x, q[1]) for x in (YT.search(q[0], filter=q[1], limit=20) or [])], queries))
    seen, rows = {vid}, []
    for x, kind in (r for res in results for r in res):
        c = song(x)
        if not c or c["videoId"] in seen or _sim(base_title(c["title"], c["artist"]), t) < 0.8:
            continue
        seen.add(c["videoId"])
        same_artist = any(_sim(a, p) >= 0.7 for p in re.split(r",| & | x | feat\.? ", c["artist"]))
        tags = version_tags(c["title"] + " " + (c.get("album") or "")) - {"version"}
        upload = False
        if not same_artist:
            if "karaoke" in tags:
                continue
            if "cover" not in tags and rec.norm(a) and rec.norm(a) in rec.norm(c["title"]):
                upload = True                                   # "Song - Artist | Live" posted by someone else
            else:
                tags.add("cover")
        extra = [b.strip() for b in re.findall(r"[\(\[]([^\)\]]+)[\)\]]", c["title"])
                 if not re.match(r"(feat|ft|with)\b", b.strip(), re.I) and not VIDEO_TAGS.search(f"({b})")]
        label = (" · ".join(VERSION_LABEL[x] for x in sorted(tags)) if tags else
                 extra[0][:30] if extra and same_artist else "Music video" if kind == "videos" else "Original")
        if "cover" in tags:
            label = f"Cover by {first_artist(c['artist'])}" + (" · " + " · ".join(VERSION_LABEL[x] for x in sorted(tags - {"cover"})) if tags - {"cover"} else "")
        if upload:
            label = " · ".join([VERSION_LABEL[x] for x in sorted(tags)] + [f"uploaded by {first_artist(c['artist'])}"])
        rank = 0 if label == "Original" else 3 if label == "Music video" else 5 if "cover" in tags else 4 if upload else 1
        rows.append((rank, label, c))
    out, dup, extra_n = [], set(), {4: 0, 5: 0}                # ≤ 6 fan uploads, ≤ 6 covers
    for rank, label, c in sorted(rows, key=lambda r: r[0]):    # stable: search relevance within each group
        k = (label, rec.norm(c["artist"]), round((c.get("duration") or 0) / 4))      # same audio on several albums
        if k in dup or (rank >= 4 and extra_n[rank] >= 6):
            continue
        dup.add(k)
        if rank >= 4:
            extra_n[rank] += 1
        alb = c.get("album") or ""
        show_alb = alb and label != "Music video" and _sim(base_title(alb, c["artist"]), t) < 0.8 and rec.norm(alb) not in rec.norm(label)
        out.append({**c, "album": label + (f" · {alb}" if show_alb else "")})
    return {"title": t, "sub": f"Other versions · {s0['artist']}", "thumb": s0.get("thumb"),
            "tracks": out[:40]}


async def api_versions(req):
    vid = req.query.get("id", "")
    if not re.fullmatch(r"[\w-]{11}", vid):
        raise web.HTTPBadRequest()
    hit = VERSIONS.get(vid)
    if not hit or time.time() - hit[0] > 6 * 3600:
        hit = VERSIONS[vid] = (time.time(), await off(_versions, vid))
        if len(VERSIONS) > 200:
            VERSIONS.pop(next(iter(VERSIONS)))
    return web.json_response(hit[1])
