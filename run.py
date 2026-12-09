"""Run the local LearnLoop web application.

Usage:
    python run.py

Optional environment variables:
    LEARNLOOP_HOST  Bind address (default: 127.0.0.1)
    LEARNLOOP_PORT  TCP port (default: 5000)
    LEARNLOOP_DEBUG Enable Flask debug mode (default: false)
    LEARNLOOP_DATABASE SQLite path (default: data/learnloop.db)
"""
from __future__ import annotations

import os

from learnloop.web.app import create_app


def _env_bool(name: str, default: bool = False) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def main() -> None:
    host = os.getenv("LEARNLOOP_HOST", "127.0.0.1")
    port = int(os.getenv("LEARNLOOP_PORT", "5000"))
    debug = _env_bool("LEARNLOOP_DEBUG", False)
    database = os.getenv("LEARNLOOP_DATABASE")

    config = {"DATABASE": database} if database else None
    app = create_app(config)
    app.run(host=host, port=port, debug=debug)


if __name__ == "__main__":
    main()
