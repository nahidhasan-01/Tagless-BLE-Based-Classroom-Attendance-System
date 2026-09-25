"""Back up the database, then add authentication session storage."""
from datetime import datetime, timezone
from pathlib import Path
import sqlite3

from dotenv import load_dotenv
from auth import initialize_auth
from db import database_path, open_database, validate_schema

def main():
    load_dotenv(Path(__file__).resolve().parent / ".env", encoding="utf-8-sig")
    path = database_path()
    directory = path.parent / "backups"
    directory.mkdir(exist_ok=True)
    backup = directory / ("before-auth-" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ") + ".db")
    with open_database(path) as source:
        destination = sqlite3.connect(backup)
        try:
            source.backup(destination)
        finally:
            destination.close()
    initialize_auth(path)
    with open_database(path) as connection:
        validate_schema(connection)
    print(f"Authentication storage is ready. Backup: {backup}")
    print("Student records and course enrollments were preserved.")

if __name__ == "__main__":
    main()

