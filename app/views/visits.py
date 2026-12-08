"""Журнал приёмов, карточка талона, оформление и аннулирование."""
from __future__ import annotations

from datetime import date, timedelta
from urllib.parse import urlencode

from flask import (Blueprint, redirect, render_template, request, url_for)

from .. import queries, rules
from ..auth import load_account, login_required
from ..db import connection
from .params import date_arg, form_int, int_arg, status_arg

bp = Blueprint("visits", __name__)
STATUS_TITLES = {"booked": "Действителен", "cancelled": "Аннулирован"}


@bp.get("/appointments")
@login_required
def journal():
    account = load_account()
    status = status_arg()
    medic_id = int_arg("specialist_id", 0, minimum=0)
    date_from = date_arg("date_from")
    date_to = date_arg("date_to")
    page = int_arg("page", 1, minimum=1)
    size = int_arg("size", 20, minimum=1, maximum=100)
    if date_from and date_to and date_from > date_to:
        return render_template(
            "errors/status.html",
            code=422,
            title="Период задан наоборот",
            message="Дата начала позже даты окончания. Поменяйте границы местами.",
        ), 422

    rows, total = queries.visit_page(
        connection(),
        status=status,
        medic_id=medic_id,
        date_from=date_from,
        date_to=date_to,
        page=page,
        size=size,
    )
    medics = queries.medics_for_filter(connection())
    pages = max((total + size - 1) // size, 1)
    query = {
        key: value
        for key, value in request.args.items()
        if key not in ("page", "size")
    }
    return render_template(
        "visits/journal.html",
        account=account,
        rows=rows,
        total=total,
        medics=medics,
        status=status,
        medic_id=medic_id,
        date_from=date_from.isoformat() if date_from else "",
        date_to=date_to.isoformat() if date_to else "",
        page=page,
        size=size,
        pages=pages,
        shown_from=(page - 1) * size + 1 if total else 0,
        shown_to=min(page * size, total),
        booked_here=sum(1 for row in rows if row["state"] == "booked"),
        cancelled_here=sum(1 for row in rows if row["state"] == "cancelled"),
        filter_query=urlencode(query),
        status_titles=STATUS_TITLES,
    )


@bp.get("/appointments/new")
@login_required
def intake():
    account = load_account()
    procedure_id = int_arg("service_id", 0, minimum=0)
    today = date.today()
    date_from = date_arg("date_from", today)
    date_to = date_arg("date_to", today + timedelta(days=120))
    procedures = queries.procedures_catalog(connection())
    procedure = None
    slots = []
    notice = ""
    if procedure_id:
        try:
            procedure, slots = rules.available_slots(
                connection(), procedure_id, date_from, date_to
            )
        except rules.RuleViolation as exc:
            notice = exc.message
    return render_template(
        "visits/intake.html",
        account=account,
        procedures=procedures,
        procedure=procedure,
        procedure_id=procedure_id,
        slots=slots,
        date_from=date_from.isoformat(),
        date_to=date_to.isoformat(),
        notice=notice,
    )


@bp.post("/appointments")
@login_required
def book():
    account = load_account()
    slot_id = form_int("slot_id")
    procedure_id = form_int("service_id")
    patient = request.form.get("patient_name") or ""
    try:
        visit_id = rules.reserve(
            connection(),
            slot_id=slot_id,
            procedure_id=procedure_id,
            patient=patient,
        )
    except rules.RuleViolation as exc:
        connection().rollback()
        return render_template(
            "visits/booking_error.html",
            account=account,
            code=exc.status,
            message=exc.message,
            procedure_id=procedure_id,
        ), exc.status
    return redirect(url_for("visits.card", visit_id=visit_id), code=302)


@bp.get("/appointments/<int:visit_id>")
@login_required
def card(visit_id: int):
    account = load_account()
    item = queries.visit_by_id(connection(), visit_id)
    if item is None:
        return render_template(
            "visits/missing.html", account=account, visit_id=visit_id
        ), 404
    related = queries.medic_day_visits(
        connection(), item["medic_id"], item["starts_at"], item["id"]
    )
    return render_template(
        "visits/card.html",
        account=account,
        item=item,
        related=related,
        status_titles=STATUS_TITLES,
    )


@bp.post("/appointments/<int:visit_id>/cancel")
@login_required
def cancel(visit_id: int):
    account = load_account()
    try:
        rules.revoke(connection(), visit_id)
    except rules.RuleViolation as exc:
        connection().rollback()
        if exc.status == 404:
            return render_template(
                "visits/missing.html", account=account, visit_id=visit_id
            ), 404
        return render_template(
            "errors/status.html",
            code=exc.status,
            title="Аннулировать нельзя",
            message=exc.message,
        ), exc.status
    return redirect(url_for("visits.card", visit_id=visit_id), code=302)
