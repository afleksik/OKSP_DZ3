"""Подготовка изолированных данных для тестов."""
from __future__ import annotations

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

MOSCOW = ZoneInfo("Europe/Moscow")


def moment(days: int = 2, hour: int = 10, minute: int = 0) -> datetime:
    base = datetime.now(MOSCOW).replace(
        hour=hour, minute=minute, second=0, microsecond=0
    )
    return base + timedelta(days=days)


def new_procedure(conn, tag: str, *, minutes: int = 30,
                  field: str = "Тестовая специальность") -> int:
    row = conn.execute(
        "INSERT INTO procedures (title, field, minutes, price_rub) "
        "VALUES (%s, %s, %s, 1000) RETURNING id",
        (f"Тестовая услуга {tag}", field, minutes),
    ).fetchone()
    conn.commit()
    return row["id"]


def new_case(conn, tag: str):
    medic_id = conn.execute(
        "INSERT INTO medics (full_name, field, office, active) "
        "VALUES (%s, %s, '999', true) RETURNING id",
        (f"Тестовый Специалист {tag}", "Тестовая специальность"),
    ).fetchone()["id"]
    procedure_id = new_procedure(conn, tag + "-основная")
    other_id = new_procedure(conn, tag + "-другая")
    conn.execute(
        "INSERT INTO medic_procedures (medic_id, procedure_id) VALUES (%s, %s)",
        (medic_id, procedure_id),
    )
    conn.commit()
    return {
        "medic_id": medic_id,
        "procedure_id": procedure_id,
        "other_id": other_id,
        "tag": tag,
    }


def new_slot(conn, medic_id: int, starts_at: datetime,
             minutes: int = 30) -> int:
    row = conn.execute(
        "INSERT INTO time_slots (medic_id, starts_at, minutes) "
        "VALUES (%s, %s, %s) RETURNING id",
        (medic_id, starts_at, minutes),
    ).fetchone()
    conn.commit()
    return row["id"]


def drop_case(conn, case: dict, *extra_procedure_ids: int) -> None:
    conn.rollback()
    conn.execute("DELETE FROM visits WHERE medic_id = %s", (case["medic_id"],))
    conn.execute(
        "DELETE FROM time_slots WHERE medic_id = %s", (case["medic_id"],)
    )
    conn.execute(
        "DELETE FROM medic_procedures WHERE medic_id = %s",
        (case["medic_id"],),
    )
    conn.execute("DELETE FROM medics WHERE id = %s", (case["medic_id"],))
    for procedure_id in (case["procedure_id"], case["other_id"],
                         *extra_procedure_ids):
        conn.execute("DELETE FROM procedures WHERE id = %s", (procedure_id,))
    conn.commit()
