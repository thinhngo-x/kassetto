"""What clients send, checked at the door (pydantic). A body that doesn't fit is answered 400 with the reason, before
any handler code runs: no 500s from a string where a number belongs, no infinite seek positions, no tabs in titles
that the speaker player splits on. Unknown fields are ignored (older / newer clients).

Used by: POST /api/event (Event), POST /api/device (DeviceReport), POST /api/nest/play (CastPlay)."""
import json
import re
from typing import Annotated, Any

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

class DeviceSong(In):
    videoId: VideoId
    title: Short = ""
    artist: Short = ""
    album: Short | None = None
    thumb: Annotated[str, _clip(500)] | None = None
    duration: Seconds | None = None
    auto: bool = False
    why: Annotated[str, _clip(60)] | None = None
    because: Short | None = None


def _songs(v):
    """The queue: at most 60 songs; entries that aren't songs are left out (as before), not refused."""
    if not isinstance(v, list):
        return v
    return [s for s in v[:60] if isinstance(s, dict) and isinstance(s.get("videoId"), str)]


def _played(v):
    """What already played: valid video ids only, the last 100."""
    if not isinstance(v, list):
        return v
    return [x for x in v[-200:] if isinstance(x, str) and re.fullmatch(VIDEO_ID, x)][-100:]


class DeviceState(In):
    """What a device plays (devices.py stores it as it is here)."""
    queue: Annotated[list[DeviceSong], BeforeValidator(_songs)] = []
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


# ---------- reading a body ----------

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
