"""Run the worker: ``python -m forge.worker``. Stops cleanly on SIGTERM / SIGINT."""

from __future__ import annotations

import asyncio
import signal

from forge.core.config import get_settings
from forge.core.logging import configure_logging
from forge.db.session import create_engine, create_session_factory
from forge.gateway.client import Gateway
from forge.worker.loop import Worker


async def main() -> None:
    settings = get_settings()
    configure_logging(settings.log_level, json_logs=settings.app_env != "local")
    engine = create_engine(settings)
    session_factory = create_session_factory(engine)
    worker = Worker(session_factory, settings, gateway=Gateway(session_factory, settings))
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGTERM, signal.SIGINT):
        loop.add_signal_handler(sig, worker.stop)
    try:
        await worker.run_forever()
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
