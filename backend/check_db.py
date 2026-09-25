"""Check the existing database without modifying it."""
import json
from pathlib import Path

from dotenv import load_dotenv
from db import open_database, rows, validate_schema

def main():
    load_dotenv(Path(__file__).resolve().parent / ".env")
    with open_database() as connection:
        validate_schema(connection)
        integrity = rows(connection.execute("PRAGMA integrity_check"))
        violations = rows(connection.execute("PRAGMA foreign_key_check"))
        tables = rows(connection.execute("SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%' ORDER BY name"))
        views = rows(connection.execute("SELECT name FROM sqlite_master WHERE type = 'view' ORDER BY name"))
        count = connection.execute("SELECT COUNT(*) FROM users WHERE role = 'STUDENT'").fetchone()[0]
    print(json.dumps({"integrity": integrity, "foreign_key_violations": violations,
                      "tables": tables, "views": views, "student_count": count}, indent=2))
    return 0 if integrity == [{"integrity_check": "ok"}] and not violations else 1

if __name__ == "__main__":
    raise SystemExit(main())

