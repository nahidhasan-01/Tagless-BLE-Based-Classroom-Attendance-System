"""Run with .venv\\Scripts\\python.exe main.py or Start Backend.cmd."""
import os
import re
from pathlib import Path

import uvicorn
from dotenv import load_dotenv

from app import create_app

load_dotenv(Path(__file__).resolve().parent / ".env")
app = create_app()

if __name__ == "__main__":
    raw_port = os.getenv("PORT", "3000")
    if not re.fullmatch(r"[1-9][0-9]{0,4}", raw_port) or int(raw_port) > 65535:
        raise SystemExit("PORT must be an integer between 1 and 65535.")
    uvicorn.run(app, host=os.getenv("HOST", "127.0.0.1"), port=int(raw_port))
