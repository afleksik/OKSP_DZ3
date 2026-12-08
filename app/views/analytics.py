"""Сводка нагрузки и служебные адреса."""
from __future__ import annotations

from datetime import date

from flask import Blueprint, Response, redirect, render_template, request, url_for

from .. import rules
from ..auth import load_account, login_required
from ..db import connection
from .params import date_arg

bp = Blueprint("analytics", __name__)


@bp.get("/summary")
@login_required
def summary():
    account = load_account()
    start_default, end_default = rules.default_period(date.today())
    date_from = date_arg("date_from", start_default)
    date_to = date_arg("date_to", end_default)
    try:
        data = rules.load_summary(connection(), date_from, date_to)
    except rules.RuleViolation as exc:
        connection().rollback()
        return render_template(
            "errors/status.html",
            code=exc.status,
            title="Период не принят",
            message=exc.message,
        ), exc.status
    top = max((row["appointments"] for row in data["procedures"]), default=1)
    return render_template(
        "analytics/summary.html",
        account=account,
        data=data,
        date_from=date_from.isoformat(),
        date_to=date_to.isoformat(),
        top=top,
    )


@bp.get("/healthz")
def health():
    try:
        connection().execute("SELECT 1")
    except Exception:
        return Response("db unavailable", status=503, mimetype="text/plain")
    return Response("ok", mimetype="text/plain")


@bp.get("/")
def index():
    if load_account() is None:
        return redirect(url_for("auth.sign_in"))
    return redirect(url_for("visits.journal"))
