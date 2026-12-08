"""Разбор параметров запроса: неверный тип даёт 422, как в контракте."""
from __future__ import annotations

from datetime import date

from flask import abort, request


def int_arg(name: str, default: int, *, minimum: int | None = None,
            maximum: int | None = None) -> int:
    raw = request.args.get(name)
    if raw is None or raw.strip() == "":
        return default
    try:
        value = int(raw)
    except ValueError:
        abort(422, description=f"Параметр «{name}» должен быть целым числом")
    if minimum is not None and value < minimum:
        value = minimum
    if maximum is not None and value > maximum:
        value = maximum
    return value


def form_int(name: str) -> int:
    raw = request.form.get(name)
    try:
        return int(raw)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        abort(422, description=f"Поле «{name}» должно быть целым числом")


def date_arg(name: str, default: date | None = None) -> date | None:
    raw = request.args.get(name)
    if raw is None or raw.strip() == "":
        return default
    try:
        return date.fromisoformat(raw.strip())
    except ValueError:
        abort(422, description=f"Параметр «{name}» должен быть датой ГГГГ-ММ-ДД")


def status_arg() -> str:
    raw = (request.args.get("status") or "").strip()
    if raw and raw not in ("booked", "cancelled"):
        abort(422, description="Статус может быть booked или cancelled")
    return raw
