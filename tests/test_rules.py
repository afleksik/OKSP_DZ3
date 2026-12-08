"""Правила варианта 3: бронирование, отмена, наложения, сводка."""
from datetime import timedelta

import pytest

from app import rules
from tests.factories import drop_case, moment, new_case, new_procedure, new_slot


def test_free_slot_is_booked(conn):
    case = new_case(conn, "free")
    slot = new_slot(conn, case["medic_id"], moment())
    try:
        visit_id = rules.reserve(
            conn, slot_id=slot, procedure_id=case["procedure_id"],
            patient="Проверочный Пациент",
        )
        state = conn.execute(
            "SELECT state FROM visits WHERE id = %s", (visit_id,)
        ).fetchone()["state"]
        assert state == "booked"
    finally:
        drop_case(conn, case)


def test_same_slot_cannot_be_booked_twice(conn):
    case = new_case(conn, "double")
    slot = new_slot(conn, case["medic_id"], moment())
    try:
        rules.reserve(
            conn, slot_id=slot, procedure_id=case["procedure_id"],
            patient="Первый Пациент",
        )
        with pytest.raises(rules.RuleViolation) as error:
            rules.reserve(
                conn, slot_id=slot, procedure_id=case["procedure_id"],
                patient="Второй Пациент",
            )
        assert error.value.status == 409
    finally:
        drop_case(conn, case)


def test_revoke_returns_slot_to_schedule(conn):
    case = new_case(conn, "revoke")
    slot = new_slot(conn, case["medic_id"], moment())
    try:
        first = rules.reserve(
            conn, slot_id=slot, procedure_id=case["procedure_id"],
            patient="Первый Пациент",
        )
        rules.revoke(conn, first)
        second = rules.reserve(
            conn, slot_id=slot, procedure_id=case["procedure_id"],
            patient="Второй Пациент",
        )
        assert second != first
    finally:
        drop_case(conn, case)


def test_overlapping_visit_is_rejected(conn):
    case = new_case(conn, "overlap")
    first = new_slot(conn, case["medic_id"], moment(hour=10), minutes=60)
    second = new_slot(conn, case["medic_id"], moment(hour=10, minute=30))
    try:
        rules.reserve(
            conn, slot_id=first, procedure_id=case["procedure_id"],
            patient="Первый Пациент",
        )
        with pytest.raises(rules.RuleViolation) as error:
            rules.reserve(
                conn, slot_id=second, procedure_id=case["procedure_id"],
                patient="Второй Пациент",
            )
        assert error.value.status == 409
        assert "пересека" in error.value.message
    finally:
        drop_case(conn, case)


def test_service_outside_specialist_list_is_rejected(conn):
    case = new_case(conn, "foreign")
    slot = new_slot(conn, case["medic_id"], moment())
    try:
        with pytest.raises(rules.RuleViolation) as error:
            rules.reserve(
                conn, slot_id=slot, procedure_id=case["other_id"],
                patient="Проверочный Пациент",
            )
        assert error.value.status == 409
    finally:
        drop_case(conn, case)


def test_service_longer_than_slot_is_rejected(conn):
    case = new_case(conn, "long")
    long_id = new_procedure(conn, "long-90", minutes=90)
    slot = new_slot(conn, case["medic_id"], moment(), minutes=60)
    conn.execute(
        "INSERT INTO medic_procedures (medic_id, procedure_id) VALUES (%s, %s)",
        (case["medic_id"], long_id),
    )
    conn.commit()
    try:
        with pytest.raises(rules.RuleViolation) as error:
            rules.reserve(
                conn, slot_id=slot, procedure_id=long_id,
                patient="Проверочный Пациент",
            )
        assert error.value.status == 409
    finally:
        drop_case(conn, case, long_id)


def test_past_slot_is_rejected(conn):
    case = new_case(conn, "past")
    slot = new_slot(conn, case["medic_id"], moment(days=-2))
    try:
        with pytest.raises(rules.RuleViolation) as error:
            rules.reserve(
                conn, slot_id=slot, procedure_id=case["procedure_id"],
                patient="Проверочный Пациент",
            )
        assert error.value.status == 409
        assert "прошёл" in error.value.message
    finally:
        drop_case(conn, case)


def test_empty_patient_name_is_rejected(conn):
    case = new_case(conn, "empty")
    slot = new_slot(conn, case["medic_id"], moment())
    try:
        with pytest.raises(rules.RuleViolation) as error:
            rules.reserve(
                conn, slot_id=slot, procedure_id=case["procedure_id"],
                patient="   ",
            )
        assert error.value.status == 422
    finally:
        drop_case(conn, case)


def test_missing_visit_cannot_be_revoked(conn):
    with pytest.raises(rules.RuleViolation) as error:
        rules.revoke(conn, 999_999_999)
    assert error.value.status == 404


def test_repeated_revoke_is_rejected(conn):
    case = new_case(conn, "twice")
    slot = new_slot(conn, case["medic_id"], moment())
    try:
        visit_id = rules.reserve(
            conn, slot_id=slot, procedure_id=case["procedure_id"],
            patient="Проверочный Пациент",
        )
        rules.revoke(conn, visit_id)
        with pytest.raises(rules.RuleViolation) as error:
            rules.revoke(conn, visit_id)
        assert error.value.status == 409
    finally:
        drop_case(conn, case)


def test_free_slots_hide_booked_window(conn):
    case = new_case(conn, "hide")
    day = moment(days=2)
    first = new_slot(conn, case["medic_id"], day)
    second = new_slot(conn, case["medic_id"], day + timedelta(hours=2))
    try:
        rules.reserve(
            conn, slot_id=first, procedure_id=case["procedure_id"],
            patient="Проверочный Пациент",
        )
        procedure, rows = rules.available_slots(
            conn, case["procedure_id"], day.date(), day.date()
        )
        assert procedure["id"] == case["procedure_id"]
        assert [row["id"] for row in rows] == [second]
    finally:
        drop_case(conn, case)


def test_summary_counts_share_and_load(conn):
    case = new_case(conn, "summary")
    day = moment(days=30)
    booked_slot = new_slot(conn, case["medic_id"], day.replace(hour=9))
    cancelled_slot = new_slot(conn, case["medic_id"], day.replace(hour=12))
    try:
        rules.reserve(
            conn, slot_id=booked_slot, procedure_id=case["procedure_id"],
            patient="Первый Пациент",
        )
        cancelled = rules.reserve(
            conn, slot_id=cancelled_slot, procedure_id=case["procedure_id"],
            patient="Второй Пациент",
        )
        rules.revoke(conn, cancelled)
        data = rules.load_summary(conn, day.date(), day.date())
        assert data["total"] == 2
        assert data["cancelled"] == 1
        assert data["share"] == 50.0
        row = next(
            item for item in data["medics"]
            if item["id"] == case["medic_id"]
        )
        assert row["booked"] == 1
        assert row["cancelled"] == 1
        assert row["slots_total"] == 2
    finally:
        drop_case(conn, case)
