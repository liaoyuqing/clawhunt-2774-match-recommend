"""Print the tables and indexes present in the configured schema."""

from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from sqlalchemy import inspect  # noqa: E402

from app.config import load_settings  # noqa: E402
from app.db import build_engine  # noqa: E402


def main() -> int:
    settings = load_settings()
    engine = build_engine(settings)
    inspector = inspect(engine)
    tables = sorted(inspector.get_table_names(schema=settings.db_schema))
    print(f"schema={settings.db_schema}")
    print(f"tables={len(tables)}")
    for name in tables:
        names = [str(i["name"]) for i in inspector.get_indexes(name, schema=settings.db_schema) if i["name"]]
        indexes = sorted(names)
        print(f"table {name} indexes={indexes}")
    engine.dispose()
    return 0


if __name__ == "__main__":
    sys.exit(main())
