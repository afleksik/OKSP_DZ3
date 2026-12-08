-- Схема сервиса «Ланцет»: запись на приём к специалисту.
-- Первое домашнее задание: индексы сверх первичных и внешних ключей
-- намеренно не создаются. Это исходное состояние для последующей оптимизации.

CREATE SCHEMA IF NOT EXISTS aleksandr_romanenkov;
SET search_path TO aleksandr_romanenkov;

CREATE EXTENSION IF NOT EXISTS pg_stat_statements SCHEMA public;

CREATE TABLE IF NOT EXISTS accounts (
    id        serial PRIMARY KEY,
    login     text NOT NULL,
    pass_hash text NOT NULL,
    role      text NOT NULL CHECK (role IN ('registrar', 'doctor', 'admin')),
    title     text NOT NULL
);

CREATE TABLE IF NOT EXISTS medics (
    id        serial PRIMARY KEY,
    full_name text NOT NULL,
    field     text NOT NULL,
    office    text NOT NULL,
    active    boolean NOT NULL DEFAULT true
);

CREATE TABLE IF NOT EXISTS procedures (
    id        serial PRIMARY KEY,
    title     text NOT NULL,
    field     text NOT NULL,
    minutes   integer NOT NULL CHECK (minutes > 0),
    price_rub numeric(10, 2) NOT NULL CHECK (price_rub >= 0)
);

CREATE TABLE IF NOT EXISTS medic_procedures (
    medic_id     integer NOT NULL REFERENCES medics (id),
    procedure_id integer NOT NULL REFERENCES procedures (id),
    PRIMARY KEY (medic_id, procedure_id)
);

CREATE TABLE IF NOT EXISTS time_slots (
    id       serial PRIMARY KEY,
    medic_id integer NOT NULL REFERENCES medics (id),
    starts_at timestamptz NOT NULL,
    minutes  integer NOT NULL CHECK (minutes > 0)
);

CREATE TABLE IF NOT EXISTS visits (
    id           serial PRIMARY KEY,
    slot_id      integer NOT NULL REFERENCES time_slots (id),
    medic_id     integer NOT NULL REFERENCES medics (id),
    procedure_id integer NOT NULL REFERENCES procedures (id),
    patient      text NOT NULL,
    state        text NOT NULL CHECK (state IN ('booked', 'cancelled')),
    booked_at    timestamptz NOT NULL DEFAULT now(),
    revoked_at   timestamptz
);
