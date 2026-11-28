"""Memory: how many yt-dlp extractions may run at once (the gate), from the container's memory limit.

Every extraction runs yt-dlp's JS challenge solver in a deno process, ~300 MB resident at its peak
(measured 2026-11-28, yt-dlp 2026.11.23; a V8 heap cap below that makes solving fail, so there is none). Up to
4 at once (3 download workers + the resolver) got a 512 MB container OOM-killed during a burst of cold plays
(issue #1). So extractions pass a gate: as many at once as the container's memory limit allows
(KASSETTO_EXTRACTIONS to set it), the lowest priority number first, the resolver last. Downloading itself is
light and stays outside the gate.
"""
import contextlib
import heapq
import itertools
import threading

APP_MB, EXTRACT_MB, MEM_MIN_MB, MEM_RECOMMENDED_MB = 250, 300, 768, 1024


def memory_limit_mb():
    """The container's memory limit (cgroup v2, else v1) in MB; None when there is none."""
    for f in ("/sys/fs/cgroup/memory.max", "/sys/fs/cgroup/memory/memory.limit_in_bytes"):
        try:
            v = open(f).read().strip()
        except OSError:
            continue
        if v.isdigit() and int(v) < 1 << 50:                   # cgroup v1 says "no limit" with a huge number
            return int(v) >> 20
        return None
    return None


def extraction_slots(limit_mb, setting=""):
    if setting.strip().isdigit() and int(setting) > 0:
        return int(setting)
    if limit_mb is None:
        return 3
    return max(1, min(3, (limit_mb - APP_MB) // EXTRACT_MB))


class Gate:
    """At most `n` holders at once; waiting ones go in by priority (lower first), then first come."""
    def __init__(self, n):
        self.n, self.busy, self.waiting = n, 0, []
        self.cond, self.seq = threading.Condition(), itertools.count()

    @contextlib.contextmanager
    def slot(self, prio):
        me = (prio, next(self.seq))
        with self.cond:
            heapq.heappush(self.waiting, me)
            while self.busy >= self.n or self.waiting[0] != me:
                self.cond.wait()
            heapq.heappop(self.waiting)
            self.busy += 1
            self.cond.notify_all()                              # the next in line may fit too
        try:
            yield
        finally:
            with self.cond:
                self.busy -= 1
                self.cond.notify_all()
