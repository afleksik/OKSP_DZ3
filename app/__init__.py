"""Сборка Flask-приложения."""
from __future__ import annotations

import time
from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo

from flask import Flask, g, render_template, request
from werkzeug.exceptions import HTTPException

from . import db
from .auth import role_name
from .config import settings

MOSCOW = ZoneInfo("Europe/Moscow")


def create_app() -> Flask:
    app = Flask(__name__)
    app.config.update(
        SECRET_KEY=settings.SECRET_KEY,
        SESSION_COOKIE_NAME="lancet_session",
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        PERMANENT_SESSION_LIFETIME=8 * 3600,
        JSON_AS_ASCII=False,
    )
    db.init_pool()

    from .views import analytics, auth, visits

    app.register_blueprint(auth.bp)
    app.register_blueprint(visits.bp)
    app.register_blueprint(analytics.bp)

    @app.before_request
    def mark_start():
        g.started = time.perf_counter()

    @app.after_request
    def mark_finish(response):
        started = getattr(g, "started", None)
        if started is not None:
            response.headers["X-Response-Time-ms"] = (
                f"{(time.perf_counter() - started) * 1000:.1f}"
            )
        return response

    @app.teardown_appcontext
    def release_connection(exc):
        db.release(exc)

    @app.template_filter("moscow")
    def moscow(value, fmt="%d.%m.%Y %H:%M"):
        if value is None:
            return "-"
        if not isinstance(value, datetime):
            return value
        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value.astimezone(MOSCOW).strftime(fmt)

    @app.template_filter("rub")
    def rub(value):
        if value is None:
            return "-"
        return f"{value:,.0f}".replace(",", " ") + " ₽"

    @app.context_processor
    def inject_layout():
        account = g.get("account")
        return {
            "current_account": account,
            "role_title": role_name(account["role"]) if account else "",
            "clinic": {
                "name": "Ланцет",
                "descriptor": "центр амбулаторной помощи",
                "year": 2026,
            },
            "today": date.today(),
        }

    @app.errorhandler(HTTPException)
    def http_error(error):
        code = error.code or 500
        titles = {
            400: "Запрос не разобран",
            401: "Нужен вход",
            404: "Страница не найдена",
            409: "Действие отклонено",
            422: "Параметры не приняты",
        }
        return render_template(
            "errors/status.html",
            code=code,
            title=titles.get(code, "Ошибка"),
            message=error.description or "Повторите действие.",
        ), code

    @app.errorhandler(Exception)
    def unexpected(error):
        app.logger.exception("Необработанная ошибка", exc_info=error)
        return render_template(
            "errors/status.html",
            code=500,
            title="Внутренняя ошибка",
            message="Операция не выполнена. Попробуйте ещё раз.",
        ), 500

    return app


app = create_app()
