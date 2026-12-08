"""Pure cache tests without Flask startup or a database."""
from datetime import datetime, timedelta, timezone
import importlib.util
from pathlib import Path
import sys

MODULE = Path(__file__).resolve().parents[1] / 'app/slot_cache.py'
spec = importlib.util.spec_from_file_location('isolated_slot_cache', MODULE)
module = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = module
spec.loader.exec_module(module)
SlotCache = module.SlotCache


def state():
    now = datetime(2030, 1, 1, tzinfo=timezone.utc)
    return {'revision': 0, 'now': now, 'clock': 0.0, 'calls': 0}


def run(cache, s, key=('service', 1), *, hook=None):
    def revision():
        return s['revision'], s['now']
    def loader():
        s['calls'] += 1
        if hook:
            hook()
        return ({'id': 1}, [{'id': 5, 'starts_at': s['now'] + timedelta(seconds=60)}])
    return cache.get_or_load(key, revision, loader)


def test_repeated_key_is_hit_and_return_values_are_copied():
    s = state(); c = SlotCache(clock=lambda: s['clock'])
    first = run(c, s)
    first[1][0]['id'] = 999
    assert run(c, s)[1][0]['id'] == 5
    assert (s['calls'], c.hits, c.misses) == (1, 1, 1)


def test_revision_change_in_another_process_invalidates():
    s = state(); a = SlotCache(); b = SlotCache()
    run(a, s); run(b, s)
    s['revision'] += 1
    run(a, s); run(b, s)
    assert s['calls'] == 4


def test_ttl_and_time_boundary_expire():
    s = state(); c = SlotCache(ttl=10, clock=lambda: s['clock'])
    run(c, s); s['clock'] = 10
    run(c, s)
    assert s['calls'] == 2
    s['now'] += timedelta(seconds=60)
    run(c, s)
    assert s['calls'] == 3


def test_cache_key_includes_all_filter_parameters():
    s = state(); c = SlotCache()
    for key in [(1, 'a', 'b'), (2, 'a', 'b'), (1, 'c', 'b'), (1, 'a', 'c')]:
        run(c, s, key)
    assert s['calls'] == 4


def test_concurrent_revision_change_does_not_cache_mislabelled_result():
    s = state(); c = SlotCache()
    run(c, s, hook=lambda: s.update(revision=1))
    assert not c.entries and c.revision_races == 1
    run(c, s)
    assert s['calls'] == 2


def test_failed_loader_is_not_cached():
    s = state(); c = SlotCache()
    def broken():
        raise LookupError('not found')
    try:
        c.get_or_load('bad', lambda: (0, s['now']), broken)
    except LookupError:
        pass
    else:
        assert False
    assert not c.entries


def test_lru_size_is_bounded():
    s = state(); c = SlotCache(max_entries=2)
    run(c, s, 'a'); run(c, s, 'b'); run(c, s, 'c')
    assert list(c.entries) == ['b', 'c']


def test_same_key_threads_load_once():
    from concurrent.futures import ThreadPoolExecutor
    s = state(); c = SlotCache()
    with ThreadPoolExecutor(max_workers=8) as executor:
        values = list(executor.map(lambda _: run(c, s), range(32)))
    assert s['calls'] == 1
    assert len(values) == 32 and c.hits == 31
