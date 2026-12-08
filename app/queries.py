"""SQL-запросы сервиса. Вся работа с базой собрана в одном модуле."""
from __future__ import annotations

from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

MOSCOW = ZoneInfo("Europe/Moscow")
VISIT_FIELDS = """
    v.id, v.patient, v.state, v.booked_at, v.revoked_at,
    ts.starts_at, ts.minutes AS slot_minutes,
    m.id AS medic_id, m.full_name, m.field, m.office,
    p.id AS procedure_id, p.title, p.minutes AS procedure_minutes,
    p.price_rub
"""


def day_start(value: date) -> datetime:
    return datetime.combine(value, time.min, tzinfo=MOSCOW)


def day_after(value: date) -> datetime:
    return day_start(value + timedelta(days=1))


def account_by_login(conn, login: str):
    return conn.execute(
        "SELECT id, login, pass_hash, role, title "
        "FROM accounts WHERE login = %s",
        (login,),
    ).fetchone()


def medics_for_filter(conn):
    return conn.execute(
        "SELECT id, full_name, field FROM medics "
        "WHERE active ORDER BY full_name"
    ).fetchall()


def procedures_catalog(conn):
    return conn.execute(
        "SELECT id, title, field, minutes, price_rub "
        "FROM procedures ORDER BY title"
    ).fetchall()


def procedure_by_id(conn, procedure_id: int):
    return conn.execute(
        "SELECT id, title, field, minutes, price_rub "
        "FROM procedures WHERE id = %s",
        (procedure_id,),
    ).fetchone()


def visit_page(conn, *, status: str = "", medic_id: int = 0,
               date_from: date | None = None, date_to: date | None = None,
               page: int = 1, size: int = 20):
    clauses: list[str] = []
    params: list[object] = []
    if status:
        clauses.append("v.state = %s")
        params.append(status)
    if medic_id:
        clauses.append("v.medic_id = %s")
        params.append(medic_id)
    if date_from is not None:
        clauses.append("ts.starts_at >= %s")
        params.append(day_start(date_from))
    if date_to is not None:
        clauses.append("ts.starts_at < %s")
        params.append(day_after(date_to))
    where = " AND ".join(clauses) if clauses else "TRUE"

    total = conn.execute(
        "SELECT count(*) AS total FROM visits v "
        "JOIN time_slots ts ON ts.id = v.slot_id "
        f"WHERE {where}",
        tuple(params),
    ).fetchone()["total"]

    rows = conn.execute(
        f"SELECT {VISIT_FIELDS} "
        "FROM visits v "
        "JOIN time_slots ts ON ts.id = v.slot_id "
        "JOIN medics m ON m.id = v.medic_id "
        "JOIN procedures p ON p.id = v.procedure_id "
        f"WHERE {where} "
        "ORDER BY ts.starts_at DESC, v.id DESC "
        "LIMIT %s OFFSET %s",
        tuple(params) + (size, (page - 1) * size),
    ).fetchall()
    return rows, total


def visit_by_id(conn, visit_id: int):
    return conn.execute(
        f"SELECT {VISIT_FIELDS} "
        "FROM visits v "
        "JOIN time_slots ts ON ts.id = v.slot_id "
        "JOIN medics m ON m.id = v.medic_id "
        "JOIN procedures p ON p.id = v.procedure_id "
        "WHERE v.id = %s",
        (visit_id,),
    ).fetchone()


def medic_day_visits(conn, medic_id: int, starts_at: datetime, visit_id: int):
    moment = starts_at.astimezone(MOSCOW)
    left = day_start(moment.date())
    right = day_after(moment.date())
    return conn.execute(
        "SELECT v.id, v.patient, v.state, ts.starts_at, p.title "
        "FROM visits v "
        "JOIN time_slots ts ON ts.id = v.slot_id "
        "JOIN procedures p ON p.id = v.procedure_id "
        "WHERE v.medic_id = %s AND v.id <> %s "
        "  AND ts.starts_at >= %s AND ts.starts_at < %s "
        "ORDER BY ts.starts_at, v.id LIMIT 12",
        (medic_id, visit_id, left, right),
    ).fetchall()


def free_slots(conn, *, procedure_id: int, date_from: date, date_to: date,
               limit: int = 48):
    return conn.execute(
        "SELECT ts.id, ts.starts_at, ts.minutes, "
        "       m.id AS medic_id, m.full_name, m.field, m.office "
        "FROM time_slots ts "
        "JOIN medics m ON m.id = ts.medic_id "
        "JOIN medic_procedures mp ON mp.medic_id = ts.medic_id "
        "WHERE mp.procedure_id = %s "
        "  AND m.active "
        "  AND ts.minutes >= (SELECT minutes FROM procedures WHERE id = %s) "
        "  AND ts.starts_at > now() "
        "  AND ts.starts_at >= %s AND ts.starts_at < %s "
        "  AND NOT EXISTS ("
        "      SELECT 1 FROM visits v "
        "      JOIN time_slots busy ON busy.id = v.slot_id "
        "      WHERE v.state = 'booked' AND busy.medic_id = ts.medic_id "
        "        AND busy.starts_at < ts.starts_at "
        "            + make_interval(mins => ts.minutes) "
        "        AND busy.starts_at + make_interval(mins => busy.minutes) "
        "            > ts.starts_at) "
        "ORDER BY ts.starts_at LIMIT %s",
        (procedure_id, procedure_id, day_start(date_from), day_after(date_to),
         limit),
    ).fetchall()


def locked_slot(conn, slot_id: int):
    return conn.execute(
        "SELECT ts.id, ts.medic_id, ts.starts_at, ts.minutes, "
        "       m.active, m.full_name "
        "FROM time_slots ts "
        "JOIN medics m ON m.id = ts.medic_id "
        "WHERE ts.id = %s FOR UPDATE OF ts",
        (slot_id,),
    ).fetchone()


def procedure_allowed(conn, medic_id: int, procedure_id: int) -> bool:
    row = conn.execute(
        "SELECT 1 AS ok FROM medic_procedures "
        "WHERE medic_id = %s AND procedure_id = %s",
        (medic_id, procedure_id),
    ).fetchone()
    return row is not None


def overlapping_visit(conn, medic_id: int, starts_at: datetime,
                      minutes: int):
    return conn.execute(
        "SELECT v.id FROM visits v "
        "JOIN time_slots busy ON busy.id = v.slot_id "
        "WHERE v.state = 'booked' AND v.medic_id = %s "
        "  AND busy.starts_at < %s "
        "  AND busy.starts_at + make_interval(mins => busy.minutes) > %s "
        "LIMIT 1",
        (medic_id, starts_at + timedelta(minutes=minutes), starts_at),
    ).fetchone()


def insert_visit(conn, *, slot_id: int, medic_id: int, procedure_id: int,
                 patient: str) -> int:
    row = conn.execute(
        "INSERT INTO visits (slot_id, medic_id, procedure_id, patient, state) "
        "VALUES (%s, %s, %s, %s, 'booked') RETURNING id",
        (slot_id, medic_id, procedure_id, patient),
    ).fetchone()
    return row["id"]


def lock_visit(conn, visit_id: int):
    return conn.execute(
        "SELECT id, state FROM visits WHERE id = %s FOR UPDATE",
        (visit_id,),
    ).fetchone()


def mark_cancelled(conn, visit_id: int) -> None:
    conn.execute(
        "UPDATE visits SET state = 'cancelled', revoked_at = now() "
        "WHERE id = %s",
        (visit_id,),
    )


def summary_overall(conn, date_from: date, date_to: date):
    return conn.execute(
        "SELECT count(*) AS total, "
        "       count(*) FILTER (WHERE v.state = 'cancelled') AS cancelled "
        "FROM visits v "
        "JOIN time_slots ts ON ts.id = v.slot_id "
        "WHERE ts.starts_at >= %s AND ts.starts_at < %s",
        (day_start(date_from), day_after(date_to)),
    ).fetchone()


def summary_medics(conn, date_from: date, date_to: date, limit: int = 50):
    return conn.execute(
        "SELECT m.id, m.full_name, m.field, "
        "       count(DISTINCT ts.id) AS slots_total, "
        "       count(v.id) FILTER (WHERE v.state = 'booked') AS booked, "
        "       count(v.id) FILTER (WHERE v.state = 'cancelled') AS cancelled "
        "FROM medics m "
        "LEFT JOIN time_slots ts ON ts.medic_id = m.id "
        "  AND ts.starts_at >= %s AND ts.starts_at < %s "
        "LEFT JOIN visits v ON v.slot_id = ts.id "
        "GROUP BY m.id, m.full_name, m.field "
        "ORDER BY booked DESC, m.full_name LIMIT %s",
        (day_start(date_from), day_after(date_to), limit),
    ).fetchall()


def summary_procedures(conn, date_from: date, date_to: date, limit: int = 10):
    return conn.execute(
        "SELECT p.title, count(*) AS appointments "
        "FROM visits v "
        "JOIN procedures p ON p.id = v.procedure_id "
        "JOIN time_slots ts ON ts.id = v.slot_id "
        "WHERE ts.starts_at >= %s AND ts.starts_at < %s "
        "GROUP BY p.title "
        "ORDER BY count(*) DESC, p.title LIMIT %s",
        (day_start(date_from), day_after(date_to), limit),
    ).fetchall()


def ping(conn) -> None:
    conn.execute("SELECT 1")


def lock_medic(conn, medic_id: int) -> None:
    conn.execute("SELECT id FROM medics WHERE id = %s FOR UPDATE",
                 (medic_id,))
