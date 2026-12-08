"""Настройки приложения из переменных окружения."""
from __future__ import annotations

import os


class Settings:
    DATABASE_URL = os.getenv(
        "DATABASE_URL",
        "postgresql://portal:portal@db:5432/aleksandr_romanenkov_dz3",
    )
    DB_SCHEMA = os.getenv("DB_SCHEMA", "aleksandr_romanenkov")
    SECRET_KEY = os.getenv("SECRET_KEY", "lancet-local-secret")
    PORT_API = int(os.getenv("PORT_API", "30003"))
    POOL_MIN = int(os.getenv("POOL_MIN", "1"))
    POOL_MAX = int(os.getenv("POOL_MAX", "8"))
    PAGE_SIZE = 20
    MAX_PAGE_SIZE = 100


settings = Settings()
