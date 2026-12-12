#!/usr/bin/env python3
"""Run the complete ported application locally, using synthetic data only."""
from pathlib import Path
import os
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "fizikal-server"), str(ROOT)]
os.environ.setdefault("DATA_DIR", str(ROOT / ".local/parity-data"))
os.environ.setdefault("FIZIKAL_MODE", "demo")

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("app.main:app", host="127.0.0.1", port=int(os.environ.get("PORT", "8188")),
                access_log=False)
