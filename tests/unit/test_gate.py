"""The extraction gate (server/memory.py): how many yt-dlp extractions run at once, and in which order."""
import threading
import time

import pytest

from server import memory


@pytest.mark.parametrize("limit, slots", [(None, 3), (512, 1), (768, 1), (1024, 2), (1536, 3), (8192, 3)])
def test_slots_follow_the_memory_limit(limit, slots):
    assert memory.extraction_slots(limit) == slots


def test_the_setting_wins():
    assert memory.extraction_slots(512, "2") == 2
    assert memory.extraction_slots(512, "0") == 1          # 0 / garbage: back to the automatic value
    assert memory.extraction_slots(None, "x") == 3


def test_never_more_than_n_at_once():
    gate, now, peak, lock = memory.Gate(2), [0], [0], threading.Lock()

    def job():
        with gate.slot(2):
            with lock:
                now[0] += 1; peak[0] = max(peak[0], now[0])
            time.sleep(0.02)
            with lock:
                now[0] -= 1

    ts = [threading.Thread(target=job) for _ in range(8)]
    for t in ts:
        t.start()
    for t in ts:
        t.join(5)
    assert peak[0] == 2


def test_waiting_ones_go_in_by_priority():
    gate, order, hold = memory.Gate(1), [], threading.Event()

    def holder():
        with gate.slot(2):
            hold.wait(5)

    def job(prio, name):
        with gate.slot(prio):
            order.append(name)

    h = threading.Thread(target=holder); h.start()
    time.sleep(0.05)
    ts = []
    for prio, name in ((3, "resolver"), (2, "speculative"), (0, "playing now"), (1, "next in queue")):
        ts.append(threading.Thread(target=job, args=(prio, name))); ts[-1].start()
        time.sleep(0.02)
    hold.set()
    for t in [h, *ts]:
        t.join(5)
    assert order == ["playing now", "next in queue", "speculative", "resolver"]


def test_a_failure_frees_the_slot():
    gate = memory.Gate(1)
    with pytest.raises(RuntimeError):
        with gate.slot(0):
            raise RuntimeError("extraction failed")
    assert gate.busy == 0 and gate.waiting == []
