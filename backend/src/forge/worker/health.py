"""Worker container healthcheck: healthy while the heartbeat file is fresh (< 60 s old).

Usage: ``python -m forge.worker.health`` (exit 0 healthy, 1 unhealthy).
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

from forge.core.config import get_settings

MAX_AGE_S = 60.0


def is_healthy(path: Path, now: float | None = None, max_age_s: float = MAX_AGE_S) -> bool:
    try:
        age = (now if now is not None else time.time()) - path.stat().st_mtime
    except OSError:
        return False
    return age < max_age_s


def main() -> None:  # pragma: no cover - runs as the container healthcheck
    sys.exit(0 if is_healthy(Path(get_settings().worker_heartbeat_file)) else 1)


if __name__ == "__main__":  # pragma: no cover
    main()
