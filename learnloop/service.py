"""Application service coordinating LearnLoop's core modules.

This module intentionally contains no HTTP code and makes no LLM/API calls.
AI Skills are invoked by an external integration layer; their JSON payloads
can be passed to :func:`save_quiz` after generation.
"""
from __future__ import annotations

import json
import sqlite3
import uuid
from pathlib import Path
from typing import Any

from learnloop.core import analytics, parser, scoring, storage, validator

DEFAULT_DB_PATH = Path("data/learnloop.db")


class ServiceError(Exception):
    """Base class for stable application-level errors."""


class MaterialProcessingError(ServiceError):
    pass


class ConfigurationError(ServiceError):
    pass


class QuizInputError(ServiceError):
    pass


class QuizValidationError(ServiceError):
    def __init__(self, errors: list[str]):
        self.errors = list(errors)
        super().__init__("Quiz validation failed: " + "; ".join(self.errors))


class QuizPersistenceError(ServiceError):
    pass


class QuizNotFoundError(ServiceError):
    pass


class QuizRetrievalError(ServiceError):
    pass


class AnswerValidationError(ServiceError):
    pass


class AttemptPersistenceError(ServiceError):
    pass


class AttemptNotFoundError(ServiceError):
    pass


class AttemptRetrievalError(ServiceError):
    pass


class AnalyticsError(ServiceError):
    pass


def _as_path(value: str | Path) -> Path:
    return Path(value).expanduser()


def process_material(
    file_path: str | Path,
    output_path: str | Path | None = None,
) -> dict[str, Any]:
    """Extract text from a supported source document."""
    try:
        return parser.extract_document(file_path, output_path)
    except parser.DocumentParserError as exc:
        raise MaterialProcessingError(str(exc)) from exc
    except (OSError, ValueError, TypeError) as exc:
        raise MaterialProcessingError("Could not process the source document.") from exc


def validate_quiz(
    quiz: dict[str, Any],
    schema_path: str | Path | None = None,
) -> None:
    """Validate a quiz, raising a structured error if it is invalid."""
    try:
        errors = validator.validate_quiz(quiz, schema_path)
    except (OSError, ValueError, TypeError) as exc:
        raise QuizValidationError([str(exc)]) from exc
    if errors:
        raise QuizValidationError(errors)


def _load_quiz_source(quiz_source: dict[str, Any] | str | Path) -> dict[str, Any]:
    if isinstance(quiz_source, dict):
        # Copy so adding a generated ID does not mutate caller-owned data.
        return dict(quiz_source)
    if isinstance(quiz_source, (str, Path)):
        source_path = _as_path(quiz_source)
        try:
            with source_path.open("r", encoding="utf-8") as file:
                payload = json.load(file)
        except (OSError, json.JSONDecodeError, UnicodeDecodeError) as exc:
            raise QuizInputError(f"Cannot read quiz JSON from {source_path}.") from exc
        if not isinstance(payload, dict):
            raise QuizInputError("Quiz JSON root must be an object.")
        return payload
    raise QuizInputError("quiz_source must be a dictionary or a JSON file path.")


def save_quiz(
    quiz_source: dict[str, Any] | str | Path,
    db_path: str | Path = DEFAULT_DB_PATH,
    schema_path: str | Path | None = None,
) -> str:
    """Load, validate and persist a quiz; return its stable quiz ID."""
    quiz = _load_quiz_source(quiz_source)
    quiz_id = quiz.get("quiz_id")
    if not isinstance(quiz_id, str) or not quiz_id:
        quiz_id = f"quiz_{uuid.uuid4().hex}"
        quiz["quiz_id"] = quiz_id
    validate_quiz(quiz, schema_path)
    try:
        return storage.save_quiz(quiz, db_path, quiz_id=quiz_id)
    except (sqlite3.Error, OSError, TypeError, ValueError) as exc:
        raise QuizPersistenceError("Could not save quiz to the local database.") from exc


def list_quizzes(
    db_path: str | Path = DEFAULT_DB_PATH,
) -> list[dict[str, Any]]:
    """Return quiz metadata, newest first, without full quiz payloads."""
    try:
        return storage.list_quizzes(db_path)
    except (sqlite3.Error, OSError, ValueError, TypeError) as exc:
        raise QuizRetrievalError(
            "Could not list quizzes from the local database."
        ) from exc


def get_quiz(
    quiz_id: str,
    db_path: str | Path = DEFAULT_DB_PATH,
) -> dict[str, Any]:
    """Retrieve the complete internal quiz, including answer keys."""
    try:
        quiz = storage.get_quiz(quiz_id, db_path)
    except (sqlite3.Error, OSError, ValueError, TypeError) as exc:
        raise QuizRetrievalError("Could not retrieve quiz from the local database.") from exc
    if quiz is None:
        raise QuizNotFoundError(f"Quiz not found: {quiz_id}")
    return quiz


def get_quiz_for_learning(
    quiz_id: str,
    db_path: str | Path = DEFAULT_DB_PATH,
) -> dict[str, Any]:
    """Return a student-safe quiz projection without answer-revealing fields."""
    quiz = get_quiz(quiz_id, db_path)
    public_quiz = dict(quiz)
    public_questions = []
    for question in quiz.get("questions", []):
        if not isinstance(question, dict):
            continue
        safe_question = dict(question)
        for private_field in ("correct_answer", "explanation", "source_excerpt"):
            safe_question.pop(private_field, None)
        public_questions.append(safe_question)
    public_quiz["questions"] = public_questions
    return public_quiz


def submit_attempt(
    quiz_id: str,
    answers: dict[str, int | None],
    db_path: str | Path = DEFAULT_DB_PATH,
    *,
    context: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Grade answers server-side and persist the resulting attempt.

    ``context`` is reserved for future actor metadata. It is intentionally
    ignored in the current single-user MVP and never creates a student ID.
    """
    del context
    quiz = get_quiz(quiz_id, db_path)
    try:
        result = scoring.score_quiz(quiz, answers)
    except (ValueError, TypeError) as exc:
        raise AnswerValidationError(str(exc)) from exc
    try:
        attempt_id = storage.save_attempt(
            quiz_id,
            answers,
            result["score"],
            result["total_questions"],
            result["correct_answers"],
            db_path,
        )
    except (sqlite3.Error, OSError, TypeError, ValueError) as exc:
        raise AttemptPersistenceError("Could not save quiz attempt.") from exc
    return {"attempt_id": attempt_id, "result": result}


def get_attempt(
    attempt_id: str,
    db_path: str | Path = DEFAULT_DB_PATH,
) -> dict[str, Any]:
    """Retrieve a persisted attempt."""
    try:
        attempt = storage.get_attempt(attempt_id, db_path)
    except (sqlite3.Error, OSError, ValueError, TypeError) as exc:
        raise AttemptRetrievalError("Could not retrieve attempt from the local database.") from exc
    if attempt is None:
        raise AttemptNotFoundError(f"Attempt not found: {attempt_id}")
    return attempt


def get_quiz_analytics(
    quiz_id: str,
    db_path: str | Path = DEFAULT_DB_PATH,
) -> dict[str, Any]:
    """Return aggregate analytics for all attempts of one quiz."""
    get_quiz(quiz_id, db_path)  # distinguish unknown quiz from an empty history
    try:
        return analytics.get_learning_analytics(db_path, quiz_id=quiz_id)
    except (sqlite3.Error, OSError, ValueError, TypeError) as exc:
        raise AnalyticsError("Could not calculate quiz analytics.") from exc


def get_learning_analytics(
    db_path: str | Path = DEFAULT_DB_PATH,
) -> dict[str, Any]:
    """Return aggregate analytics across the local single-user database."""
    try:
        return analytics.get_learning_analytics(db_path)
    except (sqlite3.Error, OSError, ValueError, TypeError) as exc:
        raise AnalyticsError("Could not calculate learning analytics.") from exc
