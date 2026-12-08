"""Бизнес-правила варианта 3.

Правила собраны отдельно от HTTP-представлений: их можно вызывать из тестов
напрямую, не поднимая сервер.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from . import queries

MOSCOW = ZoneInfo("Europe/Moscow")


class RuleViolation(Exception):
    """Нарушение правила или отсутствие объекта."""

    def __init__(self, message: str, status: int = 409):
        super().__init__(message)
        self.message = message
        self.status = status


def clean_patient(value: str | None) -> str:
    patient = (value or "").strip()
    if len(patient) < 2:
        raise RuleViolation("Укажите фамилию и имя пациента", 422)
    if len(patient) > 120:
        raise RuleViolation("Имя пациента длиннее 120 символов", 422)
    return patient


def available_slots(conn, procedure_id: int, date_from: date, date_to: date):
    from .slot_cache import available

    def uncached():
        procedure = queries.procedure_by_id(conn, procedure_id)
        if procedure is None:
            raise RuleViolation("Услуга не найдена", 404)
        rows = queries.free_slots(
            conn,
            procedure_id=procedure_id,
            date_from=date_from,
            date_to=date_to,
        )
        return procedure, rows

    return available(conn, procedure_id, date_from, date_to, uncached)


def reserve(conn, *, slot_id: int, procedure_id: int,
            patient: str | None) -> int:
    patient = clean_patient(patient)
    slot = queries.locked_slot(conn, slot_id)
    if slot is None:
        raise RuleViolation("Слот не найден", 404)
    procedure = queries.procedure_by_id(conn, procedure_id)
    if procedure is None:
        raise RuleViolation("Услуга не найдена", 404)

    if not slot["active"]:
        raise RuleViolation("Специалист сейчас не ведёт приём", 409)
    if slot["starts_at"] <= datetime.now(MOSCOW):
        raise RuleViolation("Этот слот уже прошёл", 409)
    if slot["minutes"] < procedure["minutes"]:
        raise RuleViolation(
            "Услуга длиннее свободного окна: выберите другой слот", 409
        )
    if not queries.procedure_allowed(
        conn, slot["medic_id"], procedure_id
    ):
        raise RuleViolation(
            "Специалист не оказывает выбранную услугу", 409
        )

    # Блокировка специалиста сериализует бронирования одного врача:
    # проверка пересечения и вставка видны следующей транзакции целиком.
    queries.lock_medic(conn, slot["medic_id"])
    if queries.overlapping_visit(
        conn, slot["medic_id"], slot["starts_at"], slot["minutes"]
    ):
        raise RuleViolation(
            "У специалиста уже есть запись на пересекающееся время", 409
        )

    visit_id = queries.insert_visit(
        conn,
        slot_id=slot_id,
        medic_id=slot["medic_id"],
        procedure_id=procedure_id,
        patient=patient,
    )
    conn.commit()
    return visit_id


def revoke(conn, visit_id: int) -> None:
    visit = queries.lock_visit(conn, visit_id)
    if visit is None:
        raise RuleViolation("Запись не найдена", 404)
    if visit["state"] != "booked":
        raise RuleViolation("Запись уже аннулирована", 409)
    queries.mark_cancelled(conn, visit_id)
    conn.commit()


def load_summary(conn, date_from: date, date_to: date):
    if date_from > date_to:
        raise RuleViolation("Начало периода позже его конца", 422)
    overall = queries.summary_overall(conn, date_from, date_to)
    total = overall["total"] or 0
    cancelled = overall["cancelled"] or 0
    share = round(cancelled * 100.0 / total, 1) if total else 0.0
    return {
        "total": total,
        "cancelled": cancelled,
        "booked": total - cancelled,
        "share": share,
        "medics": queries.summary_medics(conn, date_from, date_to),
        "procedures": queries.summary_procedures(conn, date_from, date_to),
    }


def default_period(today: date) -> tuple[date, date]:
    return today - timedelta(days=29), today
