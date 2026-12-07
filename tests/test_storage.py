import json
import sqlite3

import pytest

from learnloop.core.storage import (
    get_attempt,
    get_quiz,
    initialize_database,
    list_attempts,
    list_quizzes,
    save_attempt,
    save_quiz,
)


@pytest.fixture
def db_path(tmp_path):
    return tmp_path / "data" / "test_learnloop.db"


@pytest.fixture
def sample_quiz():
    return {
        "schema_version": "1.1",
        "title": "Основы SQL",
        "source_document": "SQL_full.md",
        "settings": {
            "question_count": 3,
            "difficulty_distribution": {"easy": 1, "medium": 1, "hard": 1},
        },
        "topics": [{"topic_id": "topic_sql", "name": "SQL"}],
        "questions": [
            {
                "id": f"q{i}",
                "topic_id": "topic_sql",
                "difficulty": "medium",
                "type": "single_choice",
                "question": f"Question {i}",
                "options": ["A", "B", "C", "D"],
                "correct_answer": 0,
                "explanation": "Because",
                "source_excerpt": "Source",
            }
            for i in range(3)
        ],
    }


def test_initialize_creates_database_and_tables(db_path):
    initialize_database(db_path)
    assert db_path.exists()
    with sqlite3.connect(db_path) as connection:
        tables = {
            row[0]
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            )
        }
    assert {"quizzes", "attempts"} <= tables


def test_initialize_is_idempotent(db_path):
    initialize_database(db_path)
    initialize_database(db_path)
    initialize_database(db_path)


def test_save_and_get_quiz(db_path, sample_quiz):
    quiz_id = save_quiz(sample_quiz, db_path)
    assert quiz_id.startswith("quiz_")
    assert get_quiz(quiz_id, db_path) == sample_quiz


def test_save_quiz_uses_explicit_id(db_path, sample_quiz):
    quiz_id = save_quiz(sample_quiz, db_path, quiz_id="sql-basics")
    assert quiz_id == "sql-basics"


def test_save_quiz_updates_existing_record(db_path, sample_quiz):
    quiz_id = save_quiz(sample_quiz, db_path, quiz_id="quiz-1")
    updated = {**sample_quiz, "title": "Обновлённый тест"}
    save_quiz(updated, db_path, quiz_id=quiz_id)
    assert get_quiz(quiz_id, db_path)["title"] == "Обновлённый тест"
    assert len(list_quizzes(db_path)) == 1


def test_list_quizzes_returns_metadata(db_path, sample_quiz):
    quiz_id = save_quiz(sample_quiz, db_path)
    rows = list_quizzes(db_path)
    assert len(rows) == 1
    assert rows[0]["quiz_id"] == quiz_id
    assert rows[0]["title"] == "Основы SQL"
    assert "quiz_json" not in rows[0]


def test_get_unknown_quiz_returns_none(db_path):
    assert get_quiz("missing", db_path) is None


def test_save_and_get_attempt(db_path, sample_quiz):
    quiz_id = save_quiz(sample_quiz, db_path)
    answers = {"q0": 0, "q1": 2, "q2": 1}
    attempt_id = save_attempt(quiz_id, answers, 66.67, 3, 2, db_path)
    attempt = get_attempt(attempt_id, db_path)
    assert attempt["quiz_id"] == quiz_id
    assert attempt["answers"] == answers
    assert attempt["score"] == pytest.approx(66.67)
    assert attempt["total_questions"] == 3
    assert attempt["correct_answers"] == 2
    assert attempt["completed_at"]


def test_list_attempts_for_quiz(db_path, sample_quiz):
    quiz_id = save_quiz(sample_quiz, db_path)
    save_attempt(quiz_id, {"q0": 0}, 100, 1, 1, db_path)
    save_attempt(quiz_id, {"q0": 1}, 0, 1, 0, db_path)
    assert len(list_attempts(quiz_id, db_path)) == 2


def test_attempt_requires_existing_quiz(db_path):
    with pytest.raises(ValueError, match="quiz not found"):
        save_attempt("missing", {}, 0, 1, 0, db_path)


@pytest.mark.parametrize(
    "score,total,correct",
    [
        (-1, 3, 1),
        (101, 3, 1),
        (50, 0, 0),
        (50, 3, -1),
        (50, 3, 4),
    ],
)
def test_attempt_rejects_invalid_result_values(db_path, sample_quiz, score, total, correct):
    quiz_id = save_quiz(sample_quiz, db_path)
    with pytest.raises(ValueError):
        save_attempt(quiz_id, {}, score, total, correct, db_path)


def test_save_quiz_rejects_missing_questions(db_path):
    with pytest.raises(ValueError, match="questions"):
        save_quiz({"title": "Empty"}, db_path)


def test_save_quiz_rejects_non_json_data(db_path, sample_quiz):
    sample_quiz["unexpected"] = object()
    with pytest.raises(ValueError, match="JSON"):
        save_quiz(sample_quiz, db_path)


def test_attempt_rejects_non_dict_answers(db_path, sample_quiz):
    quiz_id = save_quiz(sample_quiz, db_path)
    with pytest.raises(TypeError, match="answers"):
        save_attempt(quiz_id, ["not", "a", "dict"], 0, 1, 0, db_path)
