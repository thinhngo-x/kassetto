import json, re, time, urllib.error, urllib.parse, urllib.request


import config
import people
from .core import LOCK, db, me, norm, split_artists

# ---------- ListenBrainz ----------

def _lb(path, params=None, token=None):
    url = "https://api.listenbrainz.org" + path + ("?" + urllib.parse.urlencode(params) if params else "")
    req = urllib.request.Request(url, headers={"Authorization": f"Token {token}"} if token else {})
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.load(r) if r.status == 200 else None


def sync_listenbrainz(max_pages=20):
    """Pull new listens of every own ListenBrainz account (people.json) into plays (source 'lb', user = that
    person). Listens Kassetto scrobbled itself are skipped (already in plays). Returns how many were added."""
    added = 0
    for person, lb_user, token in people.lb_accounts():
        added += _sync_lb_account(person, lb_user, token, max_pages)
    return added


def _sync_lb_account(person, lb_user, token, max_pages):
    key = "lb_last" if person == people.owner() else f"lb_last:{lb_user}"   # the owner keeps the original key
    with db() as c:
        row = c.execute("SELECT v FROM kv WHERE k=?", (key,)).fetchone()
    last, newest, added, max_ts = int(row[0]) if row else 0, 0, 0, None
    for _ in range(max_pages):
        params = {"count": 1000, **({"max_ts": max_ts} if max_ts else {})}
        d = _lb(f"/1/user/{urllib.parse.quote(lb_user)}/listens", params, token)
        ls = (d or {}).get("payload", {}).get("listens") or []
        ls = [l for l in ls if l["listened_at"] > last]
        if not ls:
            break
        with LOCK, db() as c:
            for l in ls:
                m = l["track_metadata"]
                if (m.get("additional_info") or {}).get("submission_client") in ("kassetto", "ytm"):   # + before the rename
                    continue                                   # our own scrobbles: already in plays
                cur = c.execute("INSERT OR IGNORE INTO plays(ts,video_id,title,artist,album,duration,played,event,source,user)"
                                " VALUES(?,?,?,?,?,?,?,?, 'lb', ?)", (l["listened_at"], None, m.get("track_name"),
                                m.get("artist_name"), m.get("release_name"), None, None, "complete", person))
                added += cur.rowcount
        newest = max(newest, ls[0]["listened_at"])
        max_ts = ls[-1]["listened_at"]
        if len(ls) < 1000:
            break
    if newest:
        with db() as c:
            c.execute("INSERT OR REPLACE INTO kv VALUES(?, ?)", (key, str(max(newest, last))))
    return added


def cf_recordings(count=25):
    """ListenBrainz collaborative-filtering recommendations -> [(mbid, score)] (empty until enough history)."""
    lb_user, token, _ = people.lb_account(me())                # own account, or the one you scrobble as
    if not lb_user:
        return []
    try:
        d = _lb(f"/1/cf/recommendation/user/{urllib.parse.quote(lb_user)}/recording", {"count": count}, token)
    except Exception:
        return []
    return [(r["recording_mbid"], r.get("score", 0.5)) for r in ((d or {}).get("payload") or {}).get("mbids") or []]


def cf_resolve(mbids, ytm_search):
    """MBIDs -> YouTube Music songs (cached in cf_map)."""
    out = []
    with db() as c:
        known = {m: (v, t, a) for m, v, t, a in c.execute(
            f"SELECT mbid, video_id, title, artist FROM cf_map WHERE mbid IN ({','.join('?' * len(mbids))})", mbids)} if mbids else {}
    todo = [m for m in mbids if m not in known][:8]                    # limit lookups per call
    if todo:
        try:
            meta = _lb("/1/metadata/recording/", {"recording_mbids": ",".join(todo), "inc": "artist"}) or {}
        except Exception:
            meta = {}
        for m in todo:
            r = meta.get(m) or {}
            title = (r.get("recording") or {}).get("name")
            artist = (r.get("artist") or {}).get("name")
            vid = None
            if title and artist:
                try:
                    res = ytm_search(f"{artist} {title}", filter="songs", limit=3)
                    vid = res[0]["videoId"] if res else None
                except Exception:
                    pass
            known[m] = (vid, title, artist)
            with db() as c:
                c.execute("INSERT OR REPLACE INTO cf_map VALUES(?,?,?,?,?)", (m, vid, title, artist, int(time.time())))
    for m in mbids:
        if m in known and known[m][0]:
            out.append(known[m][0])
    return out



# ---------- ListenBrainz similar recordings: "listeners of this also play" (no account needed) ----------
# ListenBrainz Labs computes, from everyone's listening sessions, which recordings are played together. Kassetto
# maps the seed / favourites to MusicBrainz recordings (by artist + title), asks for their similar recordings and
# offers them as candidates (source "together"). On by default (KASSETTO_LB_SIMILAR=0 turns it off); it sends
# those songs' titles and artists to labs.api.listenbrainz.org (docs/privacy.md). Everything is cached (tables yt_mbid, lb_similar).
# Coverage is uneven: strong for music many ListenBrainz users play, thin or empty for some regions; recordings
# with fewer than SIM_MIN similar ones are not used, and the ranker learns the source's keep rate per person.

LABS = "https://labs.api.listenbrainz.org"
LB_SIMILAR = config.env("LB_SIMILAR", "1") != "0"
SIM_ALGORITHM = config.env("LB_SIMILAR_ALGORITHM", "session_based_days_7500_session_300_contribution_5_threshold_15_"
                                                   "limit_50_skip_30_top_n_listeners_1000")
SIM_MIN = 10                                                     # fewer similar recordings: too little data
SIM_TTL = 30 * 86400
NO_MATCH_TTL = 30 * 86400                                        # songs without a match are tried again after this


def _labs(path, params):
    """GET on the labs API; one retry after a dropped connection (it resets some of them)."""
    req = urllib.request.Request(LABS + path + "?" + urllib.parse.urlencode(params),
                                 headers={"User-Agent": config.USER_AGENT})
    for attempt in (0, 1):
        try:
            with urllib.request.urlopen(req, timeout=10) as r:
                return json.load(r) if r.status == 200 else None
        except urllib.error.HTTPError:
            raise
        except OSError:
            if attempt:
                raise
            time.sleep(1)


def _bare(t):
    """A title without "(Remastered 2011)", "[Official Video]", " - Live" …"""
    return norm(re.sub(r"\s*[\(\[].*?[\)\]]|\s+-\s+.*$", "", t or "")) or norm(t)


def similar_recordings(mbid):
    """-> [[mbid, title, artist, score]] most co-listened first (cached; [] when ListenBrainz has none), or None
    when ListenBrainz couldn't be asked (and nothing is cached)."""
    with db() as c:
        r = c.execute("SELECT data, ts FROM lb_similar WHERE mbid=?", (mbid,)).fetchone()
    if r and time.time() - r[1] < SIM_TTL:
        return json.loads(r[0])
    try:
        d = _labs("/similar-recordings/json", {"recording_mbids": mbid, "algorithm": SIM_ALGORITHM})
    except Exception:
        return json.loads(r[0]) if r else None                   # a failure is not "none": don't cache it
    out = [[x["recording_mbid"], x.get("recording_name"), x.get("artist_credit_name"), x.get("score") or 0]
           for x in d or [] if isinstance(x, dict) and x.get("recording_mbid")]
    with LOCK, db() as c:
        c.execute("INSERT OR REPLACE INTO lb_similar VALUES(?,?,?)", (mbid, json.dumps(out), int(time.time())))
    return out


def _forget_failed_lookups():
    """Once: before 0.3.1 a dropped connection could be stored as "no match" for 30 days; ask those again."""
    with db() as c:
        if c.execute("SELECT 1 FROM kv WHERE k='yt_mbid:retried'").fetchone():
            return
    with LOCK, db() as c:
        c.execute("DELETE FROM yt_mbid WHERE mbid=''")
        c.execute("INSERT OR REPLACE INTO kv(k, v) VALUES('yt_mbid:retried', '1')")


def recording_for(vid, title, artist):
    """A YouTube Music song -> the MusicBrainz recording with similarity data, or None (cached). Search by artist +
    title, keep hits whose artist and bare title match, prefer the first one ListenBrainz has similar recordings
    for (the same song on a compilation often has none)."""
    with db() as c:
        r = c.execute("SELECT mbid, ts FROM yt_mbid WHERE video_id=?", (vid,)).fetchone()
    if r and (r[0] or time.time() - r[1] < NO_MATCH_TTL):
        return r[0] or None
    arts = split_artists(artist)
    if not arts or not title:
        return None
    _forget_failed_lookups()
    try:
        hits = _labs("/recording-search/json", {"query": f"{arts[0]} {_bare(title)}"}) or []
    except Exception:
        return None
    bt = _bare(title)
    ok = [h for h in hits[:8] if h.get("recording_mbid") and _bare(h.get("recording_name")).startswith(bt[:20])
          and any(a in norm(h.get("artist_credit_name")) or norm(h.get("artist_credit_name")) in a for a in arts)]
    mbid = ""
    for h in ok[:3]:
        sims = similar_recordings(h["recording_mbid"])
        if sims is None:
            return None                                          # couldn't ask: not a "no match", try again later
        if len(sims) >= SIM_MIN:
            mbid = h["recording_mbid"]; break
    with LOCK, db() as c:
        c.execute("INSERT OR REPLACE INTO yt_mbid VALUES(?,?,?)", (vid, mbid, int(time.time())))
    return mbid or None


def similar_to(vids, n=40):
    """Songs (the seed first, then favourites) -> [{mbid, title, artist, score, origin}]: recordings their
    listeners also play, the seed's weighted most. Empty when off or without data."""
    if not LB_SIMILAR or not vids:
        return []
    with db() as c:
        meta = {v: (t, a) for v, t, a in c.execute(
            f"SELECT video_id, title, artist FROM tracks WHERE video_id IN ({','.join('?' * len(vids))})", list(vids))}
    best = {}
    for i, v in enumerate(vids):
        if v not in meta:
            continue
        m = recording_for(v, *meta[v])
        sims = (similar_recordings(m) or []) if m else []
        if len(sims) < SIM_MIN:
            continue
        top = max(x[3] for x in sims) or 1
        for mb, t, a, sc in sims:
            w = (1.0 if i == 0 else 0.6) * sc / top
            if t and a and w > best.get(mb, {}).get("score", 0):
                best[mb] = {"mbid": mb, "title": t, "artist": a, "score": w, "origin": v}
    return sorted(best.values(), key=lambda x: -x["score"])[:n]


def mbid_videos(mbids):
    """-> {mbid: video id or None} for recordings already looked up on YouTube Music (cf_map)."""
    if not mbids:
        return {}
    with db() as c:
        return dict(c.execute(f"SELECT mbid, video_id FROM cf_map WHERE mbid IN ({','.join('?' * len(mbids))})",
                              list(mbids)).fetchall())


def mbid_video_put(mbid, vid, title, artist):
    with LOCK, db() as c:
        c.execute("INSERT OR REPLACE INTO cf_map VALUES(?,?,?,?,?)", (mbid, vid, title, artist, int(time.time())))


# ---------- ListenBrainz "created for you" playlists (Weekly Exploration, Weekly/Daily Jams …) ----------

def lb_playlists(count=10):
    lb_user, token, _ = people.lb_account(me())
    if not lb_user:
        return []
    try:
        d = _lb(f"/1/user/{urllib.parse.quote(lb_user)}/playlists/createdfor", {"count": count}, token) or {}
    except Exception:
        return []
    out = []
    for p in d.get("playlists") or []:
        p = p.get("playlist") or {}
        mbid = (p.get("identifier") or "").rstrip("/").rsplit("/", 1)[-1]
        if mbid:
            out.append({"id": mbid, "title": p.get("title") or "ListenBrainz playlist", "date": (p.get("date") or "")[:10]})
    return out


def lb_playlist(mbid):
    """-> (title, [(recording_mbid, title, artist)])"""
    d = _lb(f"/1/playlist/{urllib.parse.quote(mbid)}") or {}
    p = d.get("playlist") or {}
    tracks = []
    for t in p.get("track") or []:
        ids = t.get("identifier") or []
        ids = [ids] if isinstance(ids, str) else ids
        rec = next((i.rstrip("/").rsplit("/", 1)[-1] for i in ids if "/recording/" in i), None)
        if t.get("title") and t.get("creator"):
            tracks.append((rec or f"{t['creator']}|{t['title']}", t["title"], t["creator"]))
    return p.get("title") or "ListenBrainz playlist", tracks
