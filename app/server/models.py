"""What clients send, checked at the door (pydantic). A body that doesn't fit is answered 400 with the reason, before
any handler code runs: no 500s from a string where a number belongs, no infinite seek positions, no tabs in titles
that the speaker player splits on. Unknown fields are ignored (older / newer clients).

Where the old hand-written checks clamped a value (a volume, a blend), the models clamp too; where they dropped bad
entries quietly (a playlist song without a YouTube id), the models drop them too. Rules that depend on stored data
(circle members must be known people, a quiz answer must be among the songs shown) stay in the handlers."""
import json
import re
import math
from typing import Annotated, Any, Literal

from aiohttp import web
from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, StringConstraints, ValidationError, field_validator, \
    model_validator

import recommend as rec

VIDEO_ID = r"^[\w-]{11}$"


def _clip(n):
    """Text cut to n characters (titles from YouTube can be long; never a reason to refuse a request)."""
    return BeforeValidator(lambda v: v if v is None else str(v)[:n])


def _flat(n):
    """Text on one line, cut to n characters (the speaker player gets tab-separated arguments)."""
    return BeforeValidator(lambda v: v if v is None else " ".join(str(v).split())[:n])


def _clamp(lo, hi):
    """A number brought into lo..hi (as the old checks did); not a number / infinite: refused."""
    def f(v):
        if v is None or isinstance(v, bool):
            return v
        x = float(v)
        if not math.isfinite(x):
            raise ValueError("must be a finite number")
        return min(hi, max(lo, x))
    return BeforeValidator(f)


VideoId = Annotated[str, StringConstraints(pattern=VIDEO_ID)]
Seconds = Annotated[float, Field(ge=0, lt=86400, allow_inf_nan=False)]
Short = Annotated[str, _clip(300)]
Line = Annotated[str, _flat(300)]


class In(BaseModel):
    model_config = ConfigDict(extra="ignore")


# ---------- POST /api/event ----------

EVENTS = {"complete", "partial", "skip", "like", "unlike", "hide", "unhide", "dislike", "search_artist"}


class Event(In):
    """A play's outcome or a signal (recsys.events.record)."""
    event: str
    videoId: VideoId | None = None
    title: Short | None = None
    artist: Short | None = None
    album: Short | None = None
    duration: Seconds | None = None
    played: Seconds | None = None
    why: Annotated[str, _clip(60)] | None = None
    auto: bool = False
    q: Annotated[str, _clip(200)] | None = None

    @field_validator("event")
    @classmethod
    def known(cls, v):
        if v not in EVENTS | rec.SIGNALS:
            raise ValueError("unknown event")
        return v

    @model_validator(mode="after")
    def about_something(self):
        if self.event == "search_artist" and not self.q:
            raise ValueError("search_artist needs q")
        if self.event != "search_artist" and not self.videoId:
            raise ValueError("videoId required")
        return self


# ---------- POST /api/device ----------

class SongIn(In):
    """A song as clients send it (queues, playlists)."""
    videoId: VideoId
    title: Short = ""
    artist: Short = ""
    album: Short | None = None
    thumb: Annotated[str, _clip(500)] | None = None
    duration: Seconds | None = None
    auto: bool = False
    why: Annotated[str, _clip(60)] | None = None
    because: Short | None = None


def _only_songs(n):
    """At most n songs; entries without a YouTube id (a Spotify-history song, junk) are left out, not refused."""
    def f(v):
        if not isinstance(v, list):
            return v
        return [s for s in v if isinstance(s, dict) and isinstance(s.get("videoId"), str)
                and re.fullmatch(VIDEO_ID, s["videoId"])][:n]
    return BeforeValidator(f)


def _played(v):
    """What already played: valid video ids only, the last 100."""
    if not isinstance(v, list):
        return v
    return [x for x in v[-200:] if isinstance(x, str) and re.fullmatch(VIDEO_ID, x)][-100:]


class DeviceState(In):
    """What a device plays (devices.py stores it as it is here)."""
    queue: Annotated[list[SongIn], _only_songs(60)] = []
    idx: int = 0
    pos: Seconds = 0
    dur: Seconds = 0
    playing: bool = False
    cast: Annotated[str, _clip(60)] | None = None
    played: Annotated[list[str], BeforeValidator(_played)] = []
    autoplay: bool | None = None                             # None: an older player that doesn't say

    @model_validator(mode="after")
    def idx_in_queue(self):
        self.idx = max(0, min(self.idx, max(0, len(self.queue) - 1)))
        return self


class DeviceReport(In):
    id: Annotated[str, StringConstraints(pattern=r"^[\w-]{8,64}$")]
    name: Annotated[str, _clip(60)] = ""
    state: DeviceState


# ---------- POST /api/nest/play ----------

class CastTrack(In):
    videoId: VideoId
    title: Line = ""
    artist: Line = ""
    thumb: Annotated[str, _flat(500)] = ""


class CastPlay(In):
    tracks: Annotated[list[CastTrack], Field(min_length=1, max_length=100)]
    start: Seconds = 0                                       # cast mid-song: the first track from this second


# ---------- the speaker ----------

class NestSeek(In):
    t: Seconds = 0


class NestVolume(In):
    v: Annotated[float, _clamp(0, 1)] = 0.3


class NestSleep(In):
    minutes: Annotated[float, _clamp(0, 24 * 60)] = 0
    end_of_track: bool = False


class SpeakerChoice(In):
    """The owner picks the speaker (host from discovery; none = the KASSETTO_SPEAKER default / no speaker)."""
    host: Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_.:%-]{1,253}$")] | None = None   # an address / hostname
    name: Annotated[str, _clip(60)] | None = None


class SpeakerTune(In):
    """The speaker circle's tuning (fields left out stay as they are)."""
    on: bool | None = None
    bass: Annotated[float, _clamp(-6, 6)] | None = None
    treble: Annotated[float, _clamp(-6, 6)] | None = None


class RoutinePlay(In):
    """From the routines service (audio port): what to play for an alarm, how loud, fading in how long."""
    class Source(In):
        kind: Literal["mix", "liked", "playlist"] = "mix"
        id: Annotated[str, _clip(64)] | None = None

    source: Source = Source()
    by: Annotated[str, _clip(64)] | None = None
    volume: Annotated[float, _clamp(0.05, 0.8)] = 0.25
    fade: Annotated[float, _clamp(0, 600)] = 60
    minutes: Annotated[float, _clamp(5, 180)] = 30

    @model_validator(mode="after")
    def playlist_has_id(self):
        if self.source.kind == "playlist" and not self.source.id:
            raise ValueError("a playlist source needs its id")
        return self


# ---------- playlists ----------

PlaylistId = Annotated[str, StringConstraints(pattern=r"^[\w-]{1,64}$")]


class NewPlaylist(In):
    name: Annotated[str, _clip(100)] = "New playlist"
    circle: Annotated[str, _clip(30)] | None = None
    songs: Annotated[list[SongIn], _only_songs(500)] = []


class PlaylistEdit(In):
    """POST /api/myplaylist/<action>: which fields an action needs is checked by edit_for()."""
    id: PlaylistId
    songs: Annotated[list[SongIn], _only_songs(500)] = []
    videoId: VideoId | None = None
    to: Annotated[int, Field(ge=0, le=100_000)] = 0
    name: Annotated[str, _clip(100)] | None = None
    circle: Annotated[str, _clip(30)] | None = None


# ---------- people, listening, quiz ----------

class CircleIn(In):
    name: Annotated[str, _clip(40)] | None = None
    members: list[Annotated[str, _clip(64)]] = []
    blend: Annotated[float, _clamp(0, 1)] = 0
    speaker: bool = False
    concerts: bool = False


class PersonIn(In):
    name: Annotated[str, _clip(40)] | None = None
    scrobble_as: Annotated[str, _clip(64)] | None = None


class PeopleConfig(In):
    """PUT /api/people (the owner): circles and people's names (who exists is people.json's business)."""
    circles: dict[Annotated[str, _clip(64)], CircleIn] = {}
    people: dict[Annotated[str, _clip(64)], PersonIn] = {}


class SpotifySetting(In):
    prior: bool = True


class AutoplayMix(In):
    """How much of Autoplay is songs you know (recsys.ranking.MIX)."""
    mix: Literal["familiar", "balanced", "discover"]


class Listen(In):
    """A ListenBrainz scrobble or "playing now" from the player (no artist / title: not sent, as before)."""
    type: Literal["playing_now", "single"] = "single"
    videoId: VideoId | None = None
    title: Short | None = None
    artist: Short | None = None
    album: Short | None = None
    duration: Seconds | None = None
    listened_at: Annotated[int, Field(gt=0, lt=2**40)] | None = None


class QuizAnswer(In):
    shown: Annotated[list[VideoId], Field(max_length=10)] = []
    liked: Annotated[list[VideoId], Field(max_length=10)] = []


# ---------- reading a body ----------

class AnyObject(In):
    """A JSON object passed on as it is (to a service that checks it itself: the routines settings)."""
    model_config = ConfigDict(extra="allow")


async def body[M: BaseModel](req: web.Request, model: type[M]) -> M:
    """The request's JSON as `model`, or 400 with what's wrong (no handler code runs on a bad body)."""
    return parse(model, await req.read())


def parse[M: BaseModel](model: type[M], raw: bytes) -> M:
    """Raw JSON bytes as `model`, or HTTPBadRequest with the reason (at most three problems)."""
    try:
        data: Any = json.loads(raw) if raw.strip() else {}
    except (json.JSONDecodeError, UnicodeDecodeError):
        raise web.HTTPBadRequest(text="the body isn't JSON")
    try:
        return model.model_validate(data)
    except ValidationError as e:
        why = "; ".join(f"{'.'.join(map(str, x['loc'])) or 'body'}: {x['msg']}" for x in e.errors()[:3])
        raise web.HTTPBadRequest(text=why[:300])
