"""Apply ordered SQL migrations using the Supabase session pooler."""

from __future__ import annotations

import sys
from pathlib import Path

import psycopg
from db import ROOT, build_connection_string, open_connection

MIGRATIONS_DIR = ROOT / "collector" / "migrations"
EXPECTED_TABLES = {
    "stablecoins",
    "pools",
    "collector_runs",
    "asset_snapshots",
    "pool_snapshots",
    "holder_snapshots",
    "alerts",
    "raw_api_logs",
}


def apply_migrations() -> list[str]:
    migrations = sorted(MIGRATIONS_DIR.glob("*.sql"))
    if not migrations:
        raise RuntimeError(f"No SQL migrations found in {MIGRATIONS_DIR}.")

    with open_connection() as connection:
        with connection.cursor() as cursor:
            for migration in migrations:
                sql = migration.read_text(encoding="utf-8")
                if not sql.strip():
                    raise RuntimeError(f"Migration is empty: {migration.name}")
                cursor.execute(sql, prepare=False)

            cursor.execute(
                """
                SELECT table_name
                FROM information_schema.tables
                WHERE table_schema = current_schema()
                  AND table_type = 'BASE TABLE'
                """
            )
            actual_tables = {row[0] for row in cursor.fetchall()}
            missing = sorted(EXPECTED_TABLES - actual_tables)
            if missing:
                raise RuntimeError(
                    "Schema verification failed; expected tables are missing: "
                    + ", ".join(missing)
                )

    return [path.name for path in migrations]


def main() -> int:
    try:
        applied = apply_migrations()
    except Exception as exc:
        if isinstance(exc, RuntimeError):
            detail = str(exc)
        else:
            detail = "Database operation failed; verify connectivity, SSL, and permissions."
        print(f"Migration failed ({type(exc).__name__}): {detail}", file=sys.stderr)
        return 1

    print("Migrations applied in order: " + ", ".join(applied))
    print("Verified tables: " + ", ".join(sorted(EXPECTED_TABLES)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
