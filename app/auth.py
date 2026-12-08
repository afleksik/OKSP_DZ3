"""Сессия и проверка служебных учётных записей."""
from __future__ import annotations

from functools import wraps

from flask import g, redirect, session, url_for

from . import queries
from .db import connection
from .security import password_matches

ROLE_NAMES = {
    "registrar": "Регистратор",
    "doctor": "Врач",
    "admin": "Администратор",
}


def authenticate(login: str, password: str):
    row = queries.account_by_login(connection(), login)
    if row is None:
        return None
    if not password_matches(login, password, row["pass_hash"]):
        return None
    return row


def load_account():
    if "account" in g:
        return g.account
    login = session.get("account")
    if not login:
        g.account = None
        return None
    row = queries.account_by_login(connection(), login)
    if row is None:
        session.clear()
    g.account = row
    return row


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        account = load_account()
        if account is None:
            return redirect(url_for("auth.sign_in"))
        return view(*args, **kwargs)

    return wrapped


def role_name(role: str) -> str:
    return ROLE_NAMES.get(role, role)
