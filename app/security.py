"""Пароли служебных учётных записей.

Для учебного стенда достаточно детерминированного PBKDF2: соль выводится из
логина, поэтому наполнение базы воспроизводимо. В боевом контуре так делать
нельзя - там нужен индивидуальный случайный salt и более дорогая функция.
"""
from __future__ import annotations

import hashlib
import hmac

ITERATIONS = 60_000
PEPPER = "lancet-clinic"


def password_digest(login: str, password: str) -> str:
    salt = f"{PEPPER}:{login}".encode("utf-8")
    return hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), salt, ITERATIONS
    ).hex()


def password_matches(login: str, password: str, stored: str) -> bool:
    candidate = password_digest(login, password)
    return hmac.compare_digest(candidate, stored)
