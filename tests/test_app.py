"""Application startup, database initialization and frontend delivery tests."""
from __future__ import annotations

import sqlite3
from pathlib import Path

from learnloop.web.app import STATIC_DIR, create_app


def test_app_factory_initializes_configured_database(tmp_path: Path):
    database = tmp_path / "nested" / "learnloop.db"

    app = create_app({"TESTING": True, "DATABASE": str(database)})

    assert app.config["DATABASE"] == str(database)
    assert database.is_file()
    with sqlite3.connect(database) as connection:
        tables = {
            row[0]
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            )
        }
    assert {"quizzes", "attempts"}.issubset(tables)


def test_app_factory_can_initialize_database_idempotently(tmp_path: Path):
    database = tmp_path / "learnloop.db"

    create_app({"TESTING": True, "DATABASE": str(database)})
    create_app({"TESTING": True, "DATABASE": str(database)})

    with sqlite3.connect(database) as connection:
        tables = {
            row[0]
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            )
        }
    assert {"quizzes", "attempts"}.issubset(tables)


def test_root_serves_frontend_index(tmp_path: Path):
    app = create_app({"TESTING": True, "DATABASE": str(tmp_path / "db.sqlite")})

    response = app.test_client().get("/")

    assert response.status_code == 200
    assert response.mimetype == "text/html"
    assert Path(STATIC_DIR, "index.html").is_file()


def test_frontend_assets_are_served_from_static_directory(tmp_path: Path):
    app = create_app({"TESTING": True, "DATABASE": str(tmp_path / "db.sqlite")})
    client = app.test_client()

    for asset in ("style.css", "app.js"):
        response = client.get(f"/static/{asset}")
        assert response.status_code == 200


def test_api_is_available_after_application_startup(tmp_path: Path):
    app = create_app({"TESTING": True, "DATABASE": str(tmp_path / "db.sqlite")})

    response = app.test_client().get("/api/quizzes")

    assert response.status_code == 200
    assert response.get_json() == {"quizzes": []}
