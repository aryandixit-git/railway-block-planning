"""
Alembic environment. Pulls the DB URL from app settings (not alembic.ini),
imports the model metadata so `--autogenerate` sees all 15 tables.

Uses settings.migration_url (DDL-capable) rather than DATABASE_URL, because the
runtime app_user role has no CREATE privilege on schema public by design
(Master Plan §11 — database hardening).
"""
from logging.config import fileConfig

from alembic import context
from sqlalchemy import engine_from_config, pool

# Imported so geoalchemy2's Geometry type is resolvable inside generated scripts.
import geoalchemy2  # noqa: F401

from app.config import settings
from app.database import Base

# Import models so they register on Base.metadata before autogenerate runs.
import app.models  # noqa: F401

config = context.config
config.set_main_option("sqlalchemy.url", settings.migration_url)

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


def _include_object(obj, name, type_, reflected, compare_to):
    """Keep PostGIS internals out of our migrations.

    PostGIS ships a `spatial_ref_sys` table, and geoalchemy2 creates/drops the
    spatial index for a geometry column itself; autogenerate would otherwise
    emit spurious drops for both.
    """
    if type_ == "table" and name == "spatial_ref_sys":
        return False
    if type_ == "index" and name and name.startswith("idx_") and name.endswith("_geometry"):
        return False
    return True


def run_migrations_offline() -> None:
    context.configure(
        url=settings.migration_url,
        target_metadata=target_metadata,
        literal_binds=True,
        include_object=_include_object,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            include_object=_include_object,
        )
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
