"""Alembic environment (async).

Migrations run as the schema OWNER role (MIGRATIONS_DATABASE_URL). The application
runs as the restricted forge_app role (DATABASE_URL) and cannot change the schema.
"""

import asyncio
import os

from alembic import context
from sqlalchemy.ext.asyncio import create_async_engine

import forge.models  # noqa: F401  (registers models on Base.metadata)
from forge.db.base import Base
from forge.db.session import to_async_url

target_metadata = Base.metadata


def _database_url() -> str:
    url = context.config.attributes.get("database_url") or os.environ.get("MIGRATIONS_DATABASE_URL")
    if not url:
        raise SystemExit("MIGRATIONS_DATABASE_URL is not set (schema-owner connection string).")
    return to_async_url(str(url))


def run_migrations_offline() -> None:
    context.configure(url=_database_url(), target_metadata=target_metadata, literal_binds=True)
    with context.begin_transaction():
        context.run_migrations()


def _run_sync(connection: object) -> None:
    context.configure(
        connection=connection,  # type: ignore[arg-type]
        target_metadata=target_metadata,
        compare_type=True,
        transaction_per_migration=True,
    )
    with context.begin_transaction():
        context.run_migrations()


async def run_migrations_online() -> None:
    engine = create_async_engine(_database_url())
    async with engine.connect() as connection:
        await connection.run_sync(_run_sync)
        await connection.commit()
    await engine.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    asyncio.run(run_migrations_online())
