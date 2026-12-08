"""Операции контракта: коды ответов, фильтры, авторизация."""
from datetime import timedelta

from tests.factories import drop_case, moment, new_case, new_slot


def test_guest_is_redirected_to_login(client):
    for path in ("/appointments", "/summary", "/appointments/new",
                 "/appointments/1"):
        response = client.get(path)
        assert response.status_code == 302
        assert response.headers["Location"].endswith("/login")


def test_wrong_password_returns_401(client):
    response = client.post(
        "/login", data={"login": "registrar", "password": "неверный"}
    )
    assert response.status_code == 401
    assert "не подошли" in response.get_data(as_text=True)


def test_login_opens_journal(logged):
    response = logged.get("/appointments")
    assert response.status_code == 200
    page = response.get_data(as_text=True)
    assert "Журнал приёмов" in page
    assert "Найдено по фильтру" in page


def test_logout_returns_to_login(logged):
    response = logged.post("/logout")
    assert response.status_code == 302
    assert response.headers["Location"].endswith("/login")


def test_journal_filters_and_pagination(logged):
    response = logged.get("/appointments?status=booked&page=1&size=5")
    assert response.status_code == 200
    page = response.get_data(as_text=True)
    assert "Страница 1 из" in page
    assert page.count("pill-booked") >= 1
    bad = logged.get("/appointments?page=abc")
    assert bad.status_code == 422
    bad_status = logged.get("/appointments?status=unknown")
    assert bad_status.status_code == 422
    bad_date = logged.get("/appointments?date_from=2026-13-40")
    assert bad_date.status_code == 422


def test_visit_card_and_missing_card(logged, conn):
    visit_id = conn.execute(
        "SELECT id FROM visits ORDER BY id LIMIT 1"
    ).fetchone()["id"]
    response = logged.get(f"/appointments/{visit_id}")
    assert response.status_code == 200
    assert f"Талон #{visit_id:05d}" in response.get_data(as_text=True)
    missing = logged.get("/appointments/99999999")
    assert missing.status_code == 404
    assert "Талон не найден" in missing.get_data(as_text=True)


def test_intake_page_shows_free_windows(logged, conn):
    case = new_case(conn, "api-intake")
    slot = new_slot(conn, case["medic_id"], moment())
    try:
        response = logged.get(
            f"/appointments/new?service_id={case['procedure_id']}"
        )
        assert response.status_code == 200
        page = response.get_data(as_text=True)
        assert "Выбранная услуга" in page
        assert f'value="{slot}"' in page
    finally:
        drop_case(conn, case)


def test_booking_and_cancellation_flow(logged, conn):
    case = new_case(conn, "api-flow")
    slot = new_slot(conn, case["medic_id"], moment(days=3))
    try:
        created = logged.post(
            "/appointments",
            data={
                "slot_id": str(slot),
                "service_id": str(case["procedure_id"]),
                "patient_name": "Контрактный Пациент",
            },
        )
        assert created.status_code == 302
        location = created.headers["Location"]
        assert "/appointments/" in location
        visit_id = int(location.rsplit("/", 1)[-1])
        card = logged.get(location)
        assert card.status_code == 200
        assert "Контрактный Пациент" in card.get_data(as_text=True)

        cancelled = logged.post(f"/appointments/{visit_id}/cancel")
        assert cancelled.status_code == 302
        card = logged.get(location)
        assert "Аннулирован" in card.get_data(as_text=True)
        again = logged.post(f"/appointments/{visit_id}/cancel")
        assert again.status_code == 409
    finally:
        conn.execute(
            "DELETE FROM visits WHERE medic_id = %s", (case["medic_id"],)
        )
        conn.commit()
        drop_case(conn, case)


def test_booking_validation_returns_contract_codes(logged, conn):
    case = new_case(conn, "api-errors")
    slot = new_slot(conn, case["medic_id"], moment(days=4))
    past = new_slot(conn, case["medic_id"], moment(days=-3))
    try:
        empty = logged.post(
            "/appointments",
            data={
                "slot_id": str(slot),
                "service_id": str(case["procedure_id"]),
                "patient_name": " ",
            },
        )
        assert empty.status_code == 422

        missing = logged.post(
            "/appointments",
            data={
                "slot_id": "99999999",
                "service_id": str(case["procedure_id"]),
                "patient_name": "Пациент",
            },
        )
        assert missing.status_code == 404

        foreign = logged.post(
            "/appointments",
            data={
                "slot_id": str(slot),
                "service_id": str(case["other_id"]),
                "patient_name": "Пациент",
            },
        )
        assert foreign.status_code == 409

        old = logged.post(
            "/appointments",
            data={
                "slot_id": str(past),
                "service_id": str(case["procedure_id"]),
                "patient_name": "Пациент",
            },
        )
        assert old.status_code == 409
    finally:
        drop_case(conn, case)


def test_summary_and_health(logged):
    summary = logged.get("/summary")
    assert summary.status_code == 200
    page = summary.get_data(as_text=True)
    assert "Сводка нагрузки" in page
    assert "Загрузка специалистов" in page
    health = logged.get("/healthz")
    assert health.status_code == 200
    assert health.get_data(as_text=True) == "ok"


def test_booking_requires_login(client):
    response = client.post(
        "/appointments",
        data={"slot_id": "1", "service_id": "1", "patient_name": "Пациент"},
    )
    assert response.status_code == 302
    assert response.headers["Location"].endswith("/login")
