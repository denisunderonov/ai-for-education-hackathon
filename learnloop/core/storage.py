"""SQLite persistence layer for LearnLoop AI.

This module stores quiz documents and completed quiz attempts. It deliberately
does not generate quizzes, grade answers, or call an LLM.
"""

from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")

def _connect(db_path: str | Path) -> sqlite3.Connection:
    path = Path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def initialize_database(db_path: str | Path = "data/learnloop.db") -> None:
    """Create the database and tables if they do not already exist."""
    with _connect(db_path) as connection:
        connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS quizzes (
                quiz_id TEXT PRIMARY KEY,
                title TEXT NOT NULL,
                source_document TEXT,
                schema_version TEXT,
                quiz_json TEXT NOT NULL,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS attempts (
                attempt_id TEXT PRIMARY KEY,
                quiz_id TEXT NOT NULL,
                answers_json TEXT NOT NULL,
                score REAL NOT NULL,
                total_questions INTEGER NOT NULL,
                correct_answers INTEGER NOT NULL,
                completed_at TEXT NOT NULL,
                FOREIGN KEY (quiz_id) REFERENCES quizzes (quiz_id)
                    ON DELETE CASCADE,
                CHECK (total_questions > 0),
                CHECK (correct_answers >= 0),
                CHECK (correct_answers <= total_questions),
                CHECK (score >= 0 AND score <= 100)
            );

            CREATE INDEX IF NOT EXISTS idx_attempts_quiz_id
                ON attempts (quiz_id);
            CREATE INDEX IF NOT EXISTS idx_attempts_completed_at
                ON attempts (completed_at);
            """
        )


def save_quiz(
    quiz: dict[str, Any],
    db_path: str | Path = "data/learnloop.db",
    *,
    quiz_id: str | None = None,
) -> str:
    """Save or replace a quiz and return its persistent ID.

    The original quiz dictionary is stored as JSON without changing its shape.
    A caller-supplied ID takes precedence; otherwise an ID is generated.
    """
    if not isinstance(quiz, dict):
        raise TypeError("quiz must be a dictionary")

    questions = quiz.get("questions")
    if not isinstance(questions, list) or not questions:
        raise ValueError("quiz must contain a non-empty 'questions' list")

    persistent_id = quiz_id or quiz.get("quiz_id") or f"quiz_{uuid.uuid4().hex}"
    title = quiz.get("title") or quiz.get("name") or "Без названия"
    source_document = quiz.get("source_document")
    schema_version = quiz.get("schema_version")

    try:
        quiz_json = json.dumps(quiz, ensure_ascii=False)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"quiz cannot be serialized to JSON: {exc}") from exc

    initialize_database(db_path)
    with _connect(db_path) as connection:
        connection.execute(
            """
            INSERT INTO quizzes
                (quiz_id, title, source_document, schema_version, quiz_json, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(quiz_id) DO UPDATE SET
                title = excluded.title,
                source_document = excluded.source_document,
                schema_version = excluded.schema_version,
                quiz_json = excluded.quiz_json
            """,
            (
                persistent_id,
                str(title),
                source_document,
                schema_version,
                quiz_json,
                _utc_now(),
            ),
        )
    return persistent_id


def get_quiz(
    quiz_id: str,
    db_path: str | Path = "data/learnloop.db",
) -> dict[str, Any] | None:
    """Return the original quiz JSON, or None when the ID is unknown."""
    initialize_database(db_path)
    with _connect(db_path) as connection:
        row = connection.execute(
            "SELECT quiz_json FROM quizzes WHERE quiz_id = ?", (quiz_id,)
        ).fetchone()
    return json.loads(row["quiz_json"]) if row else None


def list_quizzes(db_path: str | Path = "data/learnloop.db") -> list[dict[str, Any]]:
    """Return quiz metadata, newest first (without the full quiz payload)."""
    initialize_database(db_path)
    with _connect(db_path) as connection:
        rows = connection.execute(
            """
            SELECT quiz_id, title, source_document, schema_version, created_at
            FROM quizzes
            ORDER BY created_at DESC, quiz_id
            """
        ).fetchall()
    return [dict(row) for row in rows]


def save_attempt(
    quiz_id: str,
    answers: dict[str, Any],
    score: float,
    total_questions: int,
    correct_answers: int,
    db_path: str | Path = "data/learnloop.db",
    *,
    attempt_id: str | None = None,
) -> str:
    """Persist one completed attempt and return its ID.

    `score` is a percentage from 0 to 100. Grading is intentionally performed
    by the application layer, not by this storage module.
    """
    if not isinstance(answers, dict):
        raise TypeError("answers must be a dictionary")
    if not isinstance(total_questions, int) or isinstance(total_questions, bool) or total_questions <= 0:
        raise ValueError("total_questions must be a positive integer")
    if not isinstance(correct_answers, int) or isinstance(correct_answers, bool):
        raise ValueError("correct_answers must be an integer")
    if not 0 <= correct_answers <= total_questions:
        raise ValueError("correct_answers must be between 0 and total_questions")
    if isinstance(score, bool) or not isinstance(score, (int, float)) or not 0 <= score <= 100:
        raise ValueError("score must be a number between 0 and 100")

    try:
        answers_json = json.dumps(answers, ensure_ascii=False)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"answers cannot be serialized to JSON: {exc}") from exc

    persistent_id = attempt_id or f"attempt_{uuid.uuid4().hex}"
    initialize_database(db_path)
    with _connect(db_path) as connection:
        quiz_exists = connection.execute(
            "SELECT 1 FROM quizzes WHERE quiz_id = ?", (quiz_id,)
        ).fetchone()
        if quiz_exists is None:
            raise ValueError(f"quiz not found: {quiz_id}")
        connection.execute(
            """
            INSERT INTO attempts
                (attempt_id, quiz_id, answers_json, score, total_questions,
                 correct_answers, completed_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                persistent_id,
                quiz_id,
                answers_json,
                float(score),
                total_questions,
                correct_answers,
                _utc_now(),
            ),
        )
    return persistent_id


def get_attempt(
    attempt_id: str,
    db_path: str | Path = "data/learnloop.db",
) -> dict[str, Any] | None:
    """Return a completed attempt, decoding its answers JSON."""
    initialize_database(db_path)
    with _connect(db_path) as connection:
        row = connection.execute(
            """
            SELECT attempt_id, quiz_id, answers_json, score, total_questions,
                   correct_answers, completed_at
            FROM attempts WHERE attempt_id = ?
            """,
            (attempt_id,),
        ).fetchone()
    if row is None:
        return None
    result = dict(row)
    result["answers"] = json.loads(result.pop("answers_json"))
    return result


def list_attempts(
    quiz_id: str,
    db_path: str | Path = "data/learnloop.db",
) -> list[dict[str, Any]]:
    """Return completed attempts for a quiz, newest first."""
    initialize_database(db_path)
    with _connect(db_path) as connection:
        rows = connection.execute(
            """
            SELECT attempt_id, quiz_id, score, total_questions,
                   correct_answers, completed_at
            FROM attempts
            WHERE quiz_id = ?
            ORDER BY completed_at DESC, attempt_id
            """,
            (quiz_id,),
        ).fetchall()
    return [dict(row) for row in rows]
