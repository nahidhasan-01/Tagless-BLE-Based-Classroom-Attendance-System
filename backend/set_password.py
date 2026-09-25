"""Trusted local account setup/reset; passwords never appear in command arguments."""
import argparse
from getpass import getpass
from pathlib import Path

from dotenv import load_dotenv
from auth import set_account_password
from db import database_path

def main():
    load_dotenv(Path(__file__).resolve().parent / ".env", encoding="utf-8-sig")
    parser = argparse.ArgumentParser(description="Set a password for an existing account and revoke its login sessions.")
    parser.add_argument("--id", help="Existing university ID, for example S1003 or P001")
    args = parser.parse_args()
    university_id = (args.id or input("University ID (student ID or professor ID): ")).strip()
    password = getpass("New password (12-128 characters; typing is hidden): ")
    if password != getpass("Confirm password: "):
        raise SystemExit("Passwords do not match. Nothing was changed.")
    try:
        user = set_account_password(database_path(), university_id, password)
    except ValueError as error:
        raise SystemExit(str(error)) from None
    print(f"Password saved securely for {user['full_name']} ({user['university_id']}).")
    print("Previous login sessions were revoked. You can now sign in at http://localhost:3000/docs.")

if __name__ == "__main__":
    main()

