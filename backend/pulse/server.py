"""The Pulse test server: Breakpoint's full API on 127.0.0.1:8500, plus
GET /pulse. Run from the backend directory:

    uvicorn pulse.server:app --host 127.0.0.1 --port 8500
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from dotenv import load_dotenv

load_dotenv("/opt/stats-workspace/backend/.env")  # keys stay on the box, never printed

from fastapi.responses import JSONResponse

from api import create_app

app = create_app()
PULSE_FILE = BACKEND / "var" / "pulse.json"


@app.get("/pulse")
def pulse():
    """The last good Pulse file, or an honest 503 when there is none yet."""
    try:
        data = json.loads(PULSE_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return JSONResponse({"error": "no pulse file yet; no run has finished"},
                            status_code=503)
    return data
