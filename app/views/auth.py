"""Вход и выход из служебного портала."""
from __future__ import annotations

from flask import (Blueprint, flash, redirect, render_template, request,
                   session, url_for)

from ..auth import authenticate, load_account

bp = Blueprint("auth", __name__)


@bp.get("/login")
def sign_in():
    if load_account() is not None:
        return redirect(url_for("visits.journal"))
    return render_template("login.html")


@bp.post("/login")
def sign_in_submit():
    login = (request.form.get("login") or "").strip()
    password = request.form.get("password") or ""
    account = authenticate(login, password) if login and password else None
    if account is None:
        return render_template(
            "login.html",
            error="Логин или пароль не подошли. Проверьте раскладку.",
            login_value=login,
        ), 401
    session.clear()
    session["account"] = account["login"]
    session.permanent = True
    flash(f"Смена открыта: {account['title']}", "ok")
    return redirect(url_for("visits.journal"), code=302)


@bp.post("/logout")
def sign_out():
    session.clear()
    return redirect(url_for("auth.sign_in"), code=302)
