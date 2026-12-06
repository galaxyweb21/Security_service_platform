import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..', 'tools'))
from outbox import MAX_AGE_S, MAX_ITEMS, Outbox  # noqa: E402


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


def body(n):
    return {'camera': 'C', 'kind': 'CROWD', 'n': n}


def test_delivers_in_order_and_empties():
    c, sent = Clock(), []
    box = Outbox(clock=c)
    for i in range(3):
        box.add(body(i))
    assert box.flush(lambda b: (sent.append(b['n']) or (202, {}))) == 3
    assert sent == [0, 1, 2] and len(box) == 0


def test_network_down_keeps_items_and_backs_off():
    c = Clock()
    box = Outbox(clock=c)
    box.add(body(1))
    calls = []
    down = lambda b: (calls.append(1) or (0, {}))   # noqa: E731
    box.flush(down)
    assert len(box) == 1 and len(calls) == 1
    box.flush(down)                                 # inside the back-off window: no new attempt
    assert len(calls) == 1
    c.t += 2.5
    box.flush(down)
    assert len(calls) == 2
    c.t += 1.0                                      # backoff is now 4 s: still waiting
    box.flush(down)
    assert len(calls) == 2
    c.t += 10
    assert box.flush(lambda b: (202, {})) == 1 and len(box) == 0


def test_old_items_are_dropped_not_sent():
    c, sent = Clock(), []
    box = Outbox(clock=c)
    box.add(body(1))
    c.t += MAX_AGE_S + 1
    box.add(body(2))
    box.flush(lambda b: (sent.append(b['n']) or (202, {})))
    assert sent == [2] and box.dropped_old == 1


def test_rejected_items_are_dropped_and_do_not_block_the_rest():
    c = Clock()
    box = Outbox(clock=c)
    box.add(body(1))
    box.add(body(2))
    results = iter([(401, {}), (202, {})])
    assert box.flush(lambda b: next(results)) == 1
    assert box.dropped_rejected == 1 and 'refused' in box.last_error and len(box) == 0


def test_server_busy_is_retried_not_dropped():
    box = Outbox(clock=Clock())
    box.add(body(1))
    box.flush(lambda b: (429, {}))
    assert len(box) == 1 and box.dropped_rejected == 0


def test_queue_is_capped():
    box = Outbox(clock=Clock())
    for i in range(MAX_ITEMS + 25):
        box.add(body(i))
    assert len(box) == MAX_ITEMS and box.dropped_old == 25 and box.items[-1]['body']['n'] == MAX_ITEMS + 24


def test_survives_restart(tmp_path):
    path = str(tmp_path / 'q.jsonl')
    c = Clock()
    Outbox(path, clock=c).add(body(7))
    again = Outbox(path, clock=c)
    assert len(again) == 1 and again.items[0]['body']['n'] == 7
    again.flush(lambda b: (202, {}))
    assert os.path.getsize(path) == 0               # delivered items are removed from the file too
