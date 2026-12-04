"""Print the OpenAPI schema as JSON, for generating the frontend API client.

Usage: uv run python -m forge.export_openapi > ../frontend/openapi.json
Needs no database: the schema is built without running the app.
"""

import json
import sys

from forge.core.config import Settings
from forge.main import create_app


def main() -> None:
    settings = Settings.model_validate(
        {"database_url": "postgresql://export:export@localhost/export", "app_env": "test"}
    )
    app = create_app(settings)
    json.dump(app.openapi(), sys.stdout, indent=2, sort_keys=True)
    sys.stdout.write("\n")


if __name__ == "__main__":
    main()
