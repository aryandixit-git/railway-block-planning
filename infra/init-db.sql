-- ==========================================================================
-- Runs once on first DB init (mounted into docker-entrypoint-initdb.d).
-- 1) enables PostGIS   2) creates a LEAST-PRIVILEGE app role.
-- The backend connects as app_user, NEVER as the postgres superuser.
-- Master Plan §11 (Database hardening).
-- ==========================================================================

-- 1. PostGIS extension (must exist before geometry columns are created)
CREATE EXTENSION IF NOT EXISTS postgis;

-- 2. Least-privilege application role.
--    Password comes from the APP_DB_PASSWORD env passed to the db container.
DO $$
BEGIN
   IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = current_setting('custom.app_user', true)) THEN
      NULL; -- placeholder; role created below with literal from env at runtime
   END IF;
END$$;

-- Create the role and grant only what the backend needs.
-- (APP_DB_USER / APP_DB_PASSWORD are substituted by the shell wrapper if used;
--  for the default compose values below they are app_user / change_me_app_pw.)
CREATE ROLE app_user LOGIN PASSWORD 'change_me_app_pw';

GRANT CONNECT ON DATABASE blockplanning TO app_user;
GRANT USAGE ON SCHEMA public TO app_user;

-- Alembic (run as superuser at deploy) creates the tables; grant DML afterwards.
ALTER DEFAULT PRIVILEGES IN SCHEMA public
    GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO app_user;
ALTER DEFAULT PRIVILEGES IN SCHEMA public
    GRANT USAGE, SELECT ON SEQUENCES TO app_user;

-- NOTE: keep the app_user password in .env in sync with the value above.
--       In a real pilot, use a secret manager, not a literal in this file.
