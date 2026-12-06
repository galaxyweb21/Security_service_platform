"""
A small outbox so a camera's detections survive a short network outage.

Detections are added with their ORIGINAL detection time and sent oldest first. The platform refuses detections
older than 15 minutes (so stale footage cannot raise a live alarm), so anything that waits longer than MAX_AGE_S
is dropped, and a warning is counted. Standard library only.

    box = Outbox('camera_outbox.jsonl')       # path optional: omit to keep the queue in memory only
    box.add(body)                              # body = the JSON dict you would have POSTed
    box.flush(lambda body: post(...))          # post returns (status, json); call it often, it backs off by itself
"""

import json
import os
import time

MAX_AGE_S = 13 * 60        # stay under the server's 15-minute limit with some margin
MAX_ITEMS = 200
BACKOFF_START_S = 2.0
BACKOFF_MAX_S = 60.0
DONE = (200, 202)          # accepted (200 = deliberately ignored by the server, e.g. below threshold)
DROP = (400, 401, 404, 409, 422)   # will never succeed by retrying: bad data or a wrong key


def _age(item, now):
    return now - item['queued_at']


class Outbox:
    def __init__(self, path=None, clock=time.time):
        self.path = path
        self.clock = clock
        self.items = []
        self.next_try = 0.0
        self.backoff = BACKOFF_START_S
        self.dropped_old = 0
        self.dropped_rejected = 0
        self.last_error = ''
        if path and os.path.exists(path):
            try:
                with open(path, encoding='utf-8') as f:
                    self.items = [json.loads(line) for line in f if line.strip()]
            except (OSError, ValueError):
                self.items = []
            self._expire()

    def __len__(self):
        return len(self.items)

    def _save(self):
        if not self.path:
            return
        tmp = self.path + '.tmp'
        try:
            with open(tmp, 'w', encoding='utf-8') as f:
                for it in self.items:
                    f.write(json.dumps(it) + '\n')
            os.replace(tmp, self.path)
        except OSError:
            pass   # the queue still works in memory

    def _expire(self):
        now = self.clock()
        keep = [it for it in self.items if _age(it, now) <= MAX_AGE_S]
        self.dropped_old += len(self.items) - len(keep)
        self.items = keep

    def add(self, body):
        self.items.append({'queued_at': self.clock(), 'body': body})
        if len(self.items) > MAX_ITEMS:                 # never grow without limit: drop the oldest
            self.dropped_old += len(self.items) - MAX_ITEMS
            self.items = self.items[-MAX_ITEMS:]
        self._save()

    def flush(self, post):
        """
        Try to send everything waiting. `post(body)` returns (http_status, parsed_json); status 0 means no network.
        Returns the number delivered. Stops at the first transient failure and waits (2 s, 4 s ... 60 s) before trying again.
        """
        now = self.clock()
        self._expire()
        if not self.items or now < self.next_try:
            return 0
        delivered = 0
        while self.items:
            status, _ = post(self.items[0]['body'])
            if status in DONE:
                self.items.pop(0)
                delivered += 1
                self.backoff = BACKOFF_START_S
            elif status in DROP:
                self.dropped_rejected += 1
                self.last_error = 'server refused a detection (HTTP %s)' % status
                self.items.pop(0)
            else:                                        # 0, 429, 5xx ...: try later
                self.last_error = 'server unreachable or busy (HTTP %s)' % status
                self.next_try = now + self.backoff
                self.backoff = min(self.backoff * 2, BACKOFF_MAX_S)
                break
        self._save()
        return delivered
