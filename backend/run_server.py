from __future__ import annotations

import argparse
import os
import sys
import threading
from pathlib import Path

# Ensure backend directory is on sys.path when invoked from any cwd.
BACKEND_DIR = Path(__file__).resolve().parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import uvicorn  # noqa: E402

import app.models  # noqa: E402, F401  -- ensure all ORM models are registered on Base.metadata
from app.config import get_settings  # noqa: E402
from app.database import Base, engine  # noqa: E402
from app.main import app  # noqa: E402


def _init_database() -> None:
    settings = get_settings()
    settings.resolved_storage_dir.mkdir(parents=True, exist_ok=True)
    settings.uploads_dir.mkdir(parents=True, exist_ok=True)
    Base.metadata.create_all(bind=engine)


def _start_stdin_watchdog() -> None:
    """Exit cleanly when parent Tauri process closes our stdin pipe."""

    def _watch() -> None:
        try:
            while True:
                chunk = sys.stdin.buffer.read(1)
                if not chunk:
                    break
        except Exception:
            pass
        os._exit(0)

    thread = threading.Thread(target=_watch, name="stdin-watchdog", daemon=True)
    thread.start()


def main() -> None:
    parser = argparse.ArgumentParser(description="iLearner local FastAPI sidecar server")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=int(os.environ.get("ILEARNER_PORT", "8000")))
    parser.add_argument("--watch-stdin", action="store_true")
    args = parser.parse_args()

    _init_database()

    if args.watch_stdin and sys.stdin is not None:
        _start_stdin_watchdog()

    uvicorn.run(
        app,
        host=args.host,
        port=args.port,
        log_level="info",
        access_log=False,
    )


if __name__ == "__main__":
    main()
