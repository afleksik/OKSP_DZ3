-- Preparatory DZ3 only. Run after seeding the private DZ3 database.
-- Cache invalidation is part of the SAME transaction as every relevant write.
-- This does not add or claim any query optimization/index.
SET search_path TO aleksandr_romanenkov;
CREATE TABLE IF NOT EXISTS slot_cache_revision (
    singleton boolean PRIMARY KEY CHECK (singleton),
    revision bigint NOT NULL DEFAULT 0
);
INSERT INTO slot_cache_revision (singleton, revision) VALUES (true, 0)
ON CONFLICT (singleton) DO NOTHING;

CREATE OR REPLACE FUNCTION bump_slot_cache_revision() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    UPDATE aleksandr_romanenkov.slot_cache_revision
    SET revision = revision + 1 WHERE singleton = true;
    RETURN NULL;
END;
$$;

DO $$
DECLARE target text;
BEGIN
    FOREACH target IN ARRAY ARRAY[
        'visits', 'time_slots', 'medics', 'procedures', 'medic_procedures'
    ] LOOP
        EXECUTE format('DROP TRIGGER IF EXISTS invalidate_slot_cache ON %I', target);
        EXECUTE format(
          'CREATE TRIGGER invalidate_slot_cache '
          'AFTER INSERT OR UPDATE OR DELETE OR TRUNCATE ON %I '
          'FOR EACH STATEMENT EXECUTE FUNCTION bump_slot_cache_revision()', target);
    END LOOP;
END;
$$;
