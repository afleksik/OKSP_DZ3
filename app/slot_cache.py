"""Bounded per-process slot cache, validated against a transactional DB revision.

No HTML or account/session is cached. Booking always runs the original checks.
"""
from __future__ import annotations

from collections import OrderedDict
from copy import deepcopy
from dataclasses import dataclass
from datetime import datetime
import os
from threading import RLock
import time


@dataclass
class Entry:
    revision: int
    expires: float
    value: object
    first_start: datetime | None


class SlotCache:
    def __init__(self, ttl=10.0, max_entries=128, clock=time.monotonic):
        if ttl <= 0 or max_entries < 1:
            raise ValueError('positive ttl and max_entries required')
        self.ttl = ttl
        self.max_entries = max_entries
        self.clock = clock
        self.lock = RLock()
        self.entries = OrderedDict()
        self.hits = self.misses = self.revision_races = 0

    def clear(self):
        with self.lock:
            self.entries.clear()
            self.hits = self.misses = self.revision_races = 0

    def get_or_load(self, key, read_revision, loader):
        # A lock prevents the same process from duplicating an expensive miss.
        # Separate Gunicorn processes share invalidation through PostgreSQL.
        with self.lock:
            revision, db_now = read_revision()
            item = self.entries.get(key)
            if item is not None:
                if (item.revision == revision and self.clock() < item.expires
                        and (item.first_start is None or item.first_start > db_now)):
                    self.entries.move_to_end(key)
                    self.hits += 1
                    return deepcopy(item.value)
                del self.entries[key]
            self.misses += 1
            value = loader()
            after_revision, after_now = read_revision()
            if after_revision != revision:
                # The result is a normal concurrent read, but must not become a
                # cached result labelled with a later database revision.
                self.revision_races += 1
                return value
            starts = [row['starts_at'] for row in value[1]]
            first_start = min(starts) if starts else None
            if first_start is not None and first_start <= after_now:
                return value
            self.entries[key] = Entry(
                revision, self.clock() + self.ttl, deepcopy(value), first_start)
            self.entries.move_to_end(key)
            while len(self.entries) > self.max_entries:
                self.entries.popitem(last=False)
            return value


cache = SlotCache(
    ttl=float(os.getenv('SLOT_CACHE_TTL_SECONDS', '10')),
    max_entries=int(os.getenv('SLOT_CACHE_MAX_ENTRIES', '128')),
)


def enabled():
    return os.getenv('SLOT_CACHE_ENABLED', '0') == '1'


def revision(conn):
    row = conn.execute(
        'SELECT revision, clock_timestamp() AS db_now FROM slot_cache_revision '
        'WHERE singleton = true'
    ).fetchone()
    if row is None:
        raise RuntimeError('slot cache migration has not been applied')
    return row['revision'], row['db_now']


def available(conn, procedure_id, date_from, date_to, loader):
    if not enabled():
        return loader()
    return cache.get_or_load(
        (procedure_id, date_from, date_to), lambda: revision(conn), loader)
