"""Register a BLE token for an existing active student."""
import argparse
import re

from dotenv import load_dotenv

from db import PROJECT_ROOT, open_database
from detections import TOKEN_PATTERN, initialize_detection_tokens


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("university_id")
    parser.add_argument("token")
    args = parser.parse_args()
    if not re.fullmatch(TOKEN_PATTERN, args.token):
        parser.error("Token must contain 8–64 letters, digits, hyphens, or underscores.")

    load_dotenv(PROJECT_ROOT / ".env")
    initialize_detection_tokens(None)
    with open_database(write=True) as connection:
        connection.execute("BEGIN IMMEDIATE")
        student = connection.execute(
            """SELECT user_id FROM users
               WHERE university_id=? AND role='STUDENT' AND is_active=1""",
            (args.university_id,),
        ).fetchone()
        if not student:
            parser.error("No active student matches that university ID.")
        current = connection.execute(
            "SELECT student_id FROM student_tokens WHERE token=?", (args.token,)
        ).fetchone()
        if current and current["student_id"] != student["user_id"]:
            parser.error("That token is already assigned to another student.")
        connection.execute(
            """INSERT INTO student_tokens (token, student_id) VALUES (?, ?)
               ON CONFLICT(token) DO UPDATE SET is_active=1""",
            (args.token, student["user_id"]),
        )
    print("BLE token registered.")


if __name__ == "__main__":
    main()
