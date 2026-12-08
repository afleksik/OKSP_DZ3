"""Integration tests for cached HTML and transactional invalidation."""
from datetime import date, timedelta
import psycopg
from app import db, rules, queries
from app.config import settings
from app.slot_cache import cache, revision
from tests.factories import new_case, new_slot, moment, drop_case


def test_cached_and_uncached_html_are_identical(logged, conn, monkeypatch):
    case = new_case(conn, 'cache-html')
    slot = new_slot(conn, case['medic_id'], moment(days=7))
    path = f"/appointments/new?service_id={case['procedure_id']}"
    try:
        # The first page after login contains a one-shot flash, not cache data.
        logged.get('/appointments')
        monkeypatch.setenv('SLOT_CACHE_ENABLED', '0')
        uncached = logged.get(path)
        monkeypatch.setenv('SLOT_CACHE_ENABLED', '1'); cache.clear()
        cold = logged.get(path); warm = logged.get(path)
        assert uncached.status_code == cold.status_code == warm.status_code == 200
        assert uncached.data == cold.data == warm.data
        assert f'value="{slot}"'.encode() in warm.data
        assert cache.hits == 1 and cache.misses == 1
    finally:
        cache.clear(); drop_case(conn, case)


def test_booking_cancellation_and_double_booking_keep_contract(logged, conn, monkeypatch):
    monkeypatch.setenv('SLOT_CACHE_ENABLED', '1'); cache.clear()
    case = new_case(conn, 'cache-write')
    slot = new_slot(conn, case['medic_id'], moment(days=8))
    path = f"/appointments/new?service_id={case['procedure_id']}"
    needle = f'value="{slot}"'.encode()
    try:
        assert needle in logged.get(path).data
        logged.get(path)
        before = revision(conn)[0]
        created = logged.post('/appointments', data={
            'slot_id': slot, 'service_id': case['procedure_id'],
            'patient_name': 'Проверка кеша'})
        assert created.status_code == 302
        assert revision(conn)[0] > before
        assert needle not in logged.get(path).data
        duplicate = logged.post('/appointments', data={
            'slot_id': slot, 'service_id': case['procedure_id'],
            'patient_name': 'Другая запись'})
        assert duplicate.status_code == 409
        visit_id = int(created.headers['Location'].rsplit('/', 1)[-1])
        assert logged.post(f'/appointments/{visit_id}/cancel').status_code == 302
        assert needle in logged.get(path).data
        assert logged.post(f'/appointments/{visit_id}/cancel').status_code == 409
    finally:
        cache.clear(); drop_case(conn, case)


def test_other_connection_commit_invalidates_and_rollback_does_not(conn, monkeypatch):
    monkeypatch.setenv('SLOT_CACHE_ENABLED', '1'); cache.clear()
    case = new_case(conn, 'cache-external')
    start = moment(days=9)
    slot = new_slot(conn, case['medic_id'], start)
    today = date.today()
    try:
        rules.available_slots(conn, case['procedure_id'], today, today+timedelta(days=120))
        before = revision(conn)[0]
        with psycopg.connect(settings.DATABASE_URL) as external:
            external.execute(f'SET search_path TO {settings.DB_SCHEMA}')
            external.execute('UPDATE time_slots SET minutes=60 WHERE id=%s', (slot,))
            # The in-flight write has not committed. PostgreSQL revision is old.
            assert revision(conn)[0] == before
            external.rollback()
        assert revision(conn)[0] == before
        with psycopg.connect(settings.DATABASE_URL) as external:
            external.execute(f'SET search_path TO {settings.DB_SCHEMA}')
            external.execute('UPDATE medics SET active=false WHERE id=%s', (case['medic_id'],))
        assert revision(conn)[0] > before
        _, slots = rules.available_slots(conn, case['procedure_id'], today, today+timedelta(days=120))
        assert slot not in {row['id'] for row in slots}
    finally:
        cache.clear(); drop_case(conn, case)


def test_warm_cache_skips_expensive_sql(conn, monkeypatch):
    monkeypatch.setenv('SLOT_CACHE_ENABLED', '1'); cache.clear()
    case = new_case(conn, 'cache-query-count')
    new_slot(conn, case['medic_id'], moment(days=10))
    calls = []
    original = queries.free_slots
    def counted(*args, **kwargs):
        calls.append(1)
        return original(*args, **kwargs)
    monkeypatch.setattr(queries, 'free_slots', counted)
    try:
        today = date.today()
        for _ in range(5):
            rules.available_slots(conn, case['procedure_id'], today, today+timedelta(days=120))
        assert len(calls) == 1
        assert cache.hits == 4
    finally:
        cache.clear(); drop_case(conn, case)
