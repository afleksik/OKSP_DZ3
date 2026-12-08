"""Воспроизводимое наполнение базы «Ланцет».

    python db/seed.py --volume small
    python db/seed.py --volume large

Объёмы зафиксированы методичкой: малое наполнение - 10 специалистов,
500 слотов и 300 записей; рабочее - 200 специалистов, 200 000 слотов и
80 000 записей. Повторный запуск с тем же объёмом даёт те же строки и ту же
контрольную сумму: генератор псевдослучайных чисел и опорная дата постоянны.
"""
from __future__ import annotations

import argparse
import hashlib
import os
import random
import sys
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.security import password_digest  # noqa: E402

SCHEMA = "aleksandr_romanenkov"
MOSCOW = ZoneInfo("Europe/Moscow")

# Опорная дата постоянна: от неё строится всё расписание. Менять её нельзя,
# иначе повторное наполнение перестанет совпадать с предыдущим.
ANCHOR = date(2026, 11, 10)
PAST_DAYS = 300
FUTURE_DAYS = 180
START_TIMES = ((8, 30), (10, 0), (11, 30), (14, 0), (15, 30))

SPECIALTIES = (
    "Аллергология и иммунология",
    "Гастроэнтерология",
    "Пульмонология",
    "Нефрология",
    "Ревматология",
    "Гематология",
    "Проктология",
    "Флебология",
    "Маммология",
    "Геронтология",
)

# Две услуги на специальность. Длительность только 30 или 60 минут:
# слоты тоже бывают на полчаса и на час, поэтому правило «услуга не длиннее
# слота» проверяется на реальных данных.
PROCEDURES = (
    ("Аллергологическая консультация", 0, 30, 2900),
    ("Аллергопробы, панель № 4", 0, 60, 5400),
    ("Приём гастроэнтеролога", 1, 30, 3100),
    ("Гастроскопия диагностическая", 1, 60, 6200),
    ("Пульмонологический приём", 2, 30, 3000),
    ("Спирометрия с бронхолитиком", 2, 60, 4100),
    ("Нефрологическая консультация", 3, 30, 3200),
    ("УЗИ почек и надпочечников", 3, 60, 4800),
    ("Ревматологический осмотр", 4, 30, 3300),
    ("Внутрисуставная блокада", 4, 60, 5900),
    ("Консультация гематолога", 5, 30, 3400),
    ("Трепанобиопсия", 5, 60, 7800),
    ("Проктологический осмотр", 6, 30, 3000),
    ("Аноскопия", 6, 60, 4600),
    ("Флебологическая консультация", 7, 30, 3200),
    ("Дуплексное сканирование вен", 7, 60, 5200),
    ("Маммологический приём", 8, 30, 3500),
    ("Маммография цифровая", 8, 60, 4300),
    ("Геронтологическая оценка", 9, 30, 2800),
    ("Комплексная гериатрическая программа", 9, 60, 6100),
)

MEDIC_SURNAMES = (
    "Аверин",
    "Бекетов",
    "Верещагин",
    "Гордеев",
    "Дементьев",
    "Елисеев",
    "Жуковский",
    "Зотов",
    "Ильин",
    "Корнилов",
    "Левин",
    "Матвеев",
    "Нестеров",
    "Осокин",
    "Пирогов",
    "Румянцев",
    "Смолин",
    "Троицкий",
    "Ушаков",
    "Филимонов",
)
MEDIC_MALE = (
    "Арсений",
    "Борис",
    "Викентий",
    "Григорий",
    "Денис",
    "Евгений",
    "Игорь",
    "Лев",
    "Марк",
    "Пётр",
)
MEDIC_FEMALE = (
    "Алла",
    "Валентина",
    "Вера",
    "Елена",
    "Инга",
    "Кира",
    "Людмила",
    "Надежда",
    "Ольга",
    "Софья",
)

PATIENT_SURNAMES = (
    "Абросимов",
    "Балакин",
    "Веретенников",
    "Гладышев",
    "Дорофеев",
    "Ерохин",
    "Жарков",
    "Зыков",
    "Игнатов",
    "Кабанов",
    "Лапшин",
    "Медведев",
    "Назаров",
    "Овчинников",
    "Панкратов",
    "Родин",
    "Савин",
    "Тихомиров",
    "Уваров",
    "Фомин",
    "Хохлов",
    "Цветков",
    "Ширяев",
    "Щукин",
    "Юдин",
    "Ярцев",
    "Бельский",
    "Воронцов",
    "Гречко",
    "Черных",
)
PATIENT_MALE = (
    "Аркадий",
    "Богдан",
    "Валерий",
    "Глеб",
    "Данила",
    "Ефим",
    "Захар",
    "Илья",
    "Константин",
    "Леонид",
    "Мирон",
    "Никита",
    "Олег",
    "Прохор",
    "Ростислав",
    "Савелий",
    "Тимур",
    "Фёдор",
    "Эдуард",
    "Ярослав",
)
PATIENT_FEMALE = (
    "Алина",
    "Вероника",
    "Галина",
    "Дарья",
    "Ева",
    "Жанна",
    "Зоя",
    "Инна",
    "Ксения",
    "Лидия",
    "Маргарита",
    "Нелли",
    "Оксана",
    "Полина",
    "Раиса",
    "Светлана",
    "Тамара",
    "Ульяна",
    "Эльвира",
    "Яна",
)
PATRONYMIC_MALE = (
    "Андреевич",
    "Борисович",
    "Викторович",
    "Геннадьевич",
    "Дмитриевич",
    "Евгеньевич",
    "Иванович",
    "Константинович",
    "Леонидович",
    "Михайлович",
)
PATRONYMIC_FEMALE = (
    "Андреевна",
    "Борисовна",
    "Викторовна",
    "Геннадьевна",
    "Дмитриевна",
    "Евгеньевна",
    "Ивановна",
    "Константиновна",
    "Леонидовна",
    "Михайловна",
)


def feminine(surname: str) -> str:
    if surname.endswith(("их", "ко", "ий")):
        return surname[:-2] + "ая" if surname.endswith("ий") else surname
    return surname + "а"


def patient_name(rng: random.Random) -> str:
    surname = rng.choice(PATIENT_SURNAMES)
    if rng.random() < 0.52:
        given = rng.choice(PATIENT_FEMALE)
        patronymic = rng.choice(PATRONYMIC_FEMALE)
        surname = feminine(surname)
    else:
        given = rng.choice(PATIENT_MALE)
        patronymic = rng.choice(PATRONYMIC_MALE)
    return f"{surname} {given} {patronymic}"


def medic_name(index: int) -> str:
    surname = MEDIC_SURNAMES[index % len(MEDIC_SURNAMES)]
    if index % 2:
        return f"{feminine(surname)} {MEDIC_FEMALE[(index // 2) % 10]}"
    return f"{surname} {MEDIC_MALE[(index // 2) % 10]}"


def workdays(medic_index: int) -> set[int]:
    return {
        (medic_index + 1) % 7,
        (medic_index + 3) % 7,
        (medic_index + 5) % 7,
    }


def slot_candidates(medic_index: int) -> list[datetime]:
    """Все возможные моменты приёма специалиста за выбранный горизонт."""
    days = workdays(medic_index)
    result: list[datetime] = []
    for offset in range(-PAST_DAYS, FUTURE_DAYS + 1):
        day = ANCHOR + timedelta(days=offset)
        if day.weekday() not in days:
            continue
        for k, (hour, minute) in enumerate(START_TIMES):
            moment = datetime.combine(
                day, time(hour, minute), tzinfo=MOSCOW
            )
            result.append(moment)
    return result


def select_evenly(candidates: list[datetime], count: int) -> list[datetime]:
    """Ровно count различных моментов, равномерно по горизонту."""
    total = len(candidates)
    if total < count:
        raise RuntimeError(
            f"кандидатов {total}, а нужно {count}: увеличьте горизонт"
        )
    return [candidates[(j * total) // count] for j in range(count)]


def build(volume: str):
    if volume == "small":
        n_medics, n_slots, n_visits = 10, 500, 300
        seed = 310_017
    elif volume == "large":
        n_medics, n_slots, n_visits = 200, 200_000, 80_000
        seed = 840_223
    else:
        raise SystemExit("объём должен быть small или large")

    rng = random.Random(seed)
    accounts = [
        (1, "admin", password_digest("admin", "portal"), "admin",
         "Администратор портала"),
        (2, "registrar", password_digest("registrar", "portal"), "registrar",
         "Регистратор смены"),
        (3, "doctor", password_digest("doctor", "portal"), "doctor",
         "Врач-консультант"),
    ]
    procedures = [
        (i + 1, title, SPECIALTIES[field], minutes, price)
        for i, (title, field, minutes, price) in enumerate(PROCEDURES)
    ]
    medics = []
    for i in range(n_medics):
        field_index = i % len(SPECIALTIES)
        medics.append(
            (
                i + 1,
                medic_name(i),
                SPECIALTIES[field_index],
                f"{201 + (i % 18)}",
                True,
            )
        )

    procedures_by_field: dict[str, list[int]] = {}
    for pid, _title, field, _minutes, _price in procedures:
        procedures_by_field.setdefault(field, []).append(pid)

    medic_procedures = []
    medic_services: dict[int, list[int]] = {}
    for medic_id, _name, field, _office, _active in medics:
        allowed = procedures_by_field[field]
        for pid in allowed:
            medic_procedures.append((medic_id, pid))
        medic_services[medic_id] = allowed

    per_medic = n_slots // n_medics
    slots = []
    slot_id = 1
    for i in range(n_medics):
        picks = select_evenly(slot_candidates(i), per_medic)
        for moment in picks:
            # Часовая длительность у каждого третьего слота; соседние
            # моменты разнесены на 90 минут, поэтому пересечений нет.
            minutes = 60 if (i + moment.day + moment.hour) % 3 == 0 else 30
            slots.append((slot_id, i + 1, moment, minutes))
            slot_id += 1

    past = [slot for slot in slots if slot[2].date() < ANCHOR]
    rng.shuffle(past)
    if len(past) < n_visits:
        raise RuntimeError(
            f"прошедших слотов {len(past)}, записей нужно {n_visits}"
        )

    visits = []
    chosen = past[:n_visits]
    for visit_id, (slot_id, medic_id, starts_at, _minutes) in enumerate(
        chosen, start=1
    ):
        procedure_id = rng.choice(medic_services[medic_id])
        booked_at = starts_at - timedelta(
            days=rng.randint(1, 28), hours=rng.randint(0, 8)
        )
        cancelled = rng.random() < 0.14
        state = "cancelled" if cancelled else "booked"
        revoked_at = (
            booked_at + timedelta(hours=rng.randint(1, 60))
            if cancelled
            else None
        )
        visits.append(
            (
                visit_id,
                slot_id,
                medic_id,
                procedure_id,
                patient_name(rng),
                state,
                booked_at,
                revoked_at,
            )
        )

    return accounts, procedures, medics, medic_procedures, slots, visits


def checksum(rows) -> str:
    digest = hashlib.sha256()
    for row in rows:
        digest.update(repr(row).encode("utf-8"))
        digest.update(b"\n")
    return digest.hexdigest()


def write_database(accounts, procedures, medics, medic_procedures, slots, visits):
    import psycopg

    dsn = os.environ.get(
        "SEED_DSN",
        "postgresql://portal:portal@db:5432/aleksandr_romanenkov_dz3",
    )
    schema_file = Path(__file__).with_name("schema.sql")
    with psycopg.connect(dsn, autocommit=True) as conn:
        conn.execute(schema_file.read_text(encoding="utf-8"))
        cache_file = Path(__file__).with_name("cache_revision.sql")
        if cache_file.exists():
            conn.execute(cache_file.read_text(encoding="utf-8"))
        conn.execute(f"SET search_path TO {SCHEMA}")
        conn.execute(
            "TRUNCATE visits, time_slots, medic_procedures, procedures, "
            "medics, accounts RESTART IDENTITY CASCADE"
        )

        def copy_rows(table: str, columns: str, rows) -> None:
            with conn.cursor() as cur:
                with cur.copy(f"COPY {table} ({columns}) FROM STDIN") as copy:
                    for row in rows:
                        copy.write_row(row)

        copy_rows("accounts", "id, login, pass_hash, role, title", accounts)
        copy_rows(
            "procedures",
            "id, title, field, minutes, price_rub",
            procedures,
        )
        copy_rows(
            "medics", "id, full_name, field, office, active", medics
        )
        copy_rows(
            "medic_procedures", "medic_id, procedure_id", medic_procedures
        )
        copy_rows(
            "time_slots", "id, medic_id, starts_at, minutes", slots
        )
        copy_rows(
            "visits",
            "id, slot_id, medic_id, procedure_id, patient, state, "
            "booked_at, revoked_at",
            visits,
        )
        for table in ("accounts", "procedures", "medics", "time_slots", "visits"):
            conn.execute(
                "SELECT setval(pg_get_serial_sequence(%s, 'id'), "
                "coalesce((SELECT max(id) FROM " + table + "), 1))",
                (f"{SCHEMA}.{table}",),
            )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--volume", choices=("small", "large"), required=True)
    args = parser.parse_args()

    data = build(args.volume)
    accounts, procedures, medics, medic_procedures, slots, visits = data
    print(
        f"наполнение {args.volume}: специалистов {len(medics)}, "
        f"услуг {len(procedures)}, слотов {len(slots)}, "
        f"записей {len(visits)}"
    )
    print("контрольная сумма генератора:", checksum(data)[:32])
    write_database(*data)

    import psycopg

    dsn = os.environ.get(
        "SEED_DSN",
        "postgresql://portal:portal@db:5432/aleksandr_romanenkov_dz3",
    )
    with psycopg.connect(dsn) as conn:
        conn.execute(f"SET search_path TO {SCHEMA}")
        for table in (
            "accounts",
            "medics",
            "procedures",
            "medic_procedures",
            "time_slots",
            "visits",
        ):
            count = conn.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
            print(f"  {table:18s} {count:>7d}")


if __name__ == "__main__":
    main()
