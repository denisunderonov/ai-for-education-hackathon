"""Automated tests for LearnLoop AI quiz validator (contract v1.1)."""

import json
from pathlib import Path

import pytest

from learnloop.core.validator import validate_quiz, validate_quiz_file

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SCHEMA_PATH = PROJECT_ROOT / "schemas" / "quiz.schema.json"


def make_quiz():
    questions = []
    difficulties = ["easy"] * 3 + ["medium"] * 5 + ["hard"] * 2
    for index, difficulty in enumerate(difficulties, start=1):
        questions.append(
            {
                "id": f"q{index:03d}",
                "topic_id": "topic_01",
                "difficulty": difficulty,
                "type": "single_choice",
                "question": f"Sample question number {index}?",
                "options": ["Option A", "Option B", "Option C", "Option D"],
                "correct_answer": 0,
                "explanation": "The first option is correct for this test fixture.",
                "source_excerpt": "Supporting excerpt from the source material.",
            }
        )

    return {
        "schema_version": "1.1",
        "quiz_id": "quiz_test_001",
        "title": "Validator test quiz",
        "description": "Test fixture for LearnLoop validator.",
        "source_document": "sample.pdf",
        "settings": {
            "question_count": 10,
            "difficulty_distribution": {"easy": 3, "medium": 5, "hard": 2},
        },
        "topics": [{"topic_id": "topic_01", "name": "Test topic"}],
        "questions": questions,
    }


def test_valid_quiz_passes():
    errors = validate_quiz(make_quiz(), SCHEMA_PATH)
    assert errors == []


def test_invalid_correct_answer_index_fails_schema():
    quiz = make_quiz()
    quiz["questions"][0]["correct_answer"] = 4

    errors = validate_quiz(quiz, SCHEMA_PATH)

    assert any("correct_answer" in error for error in errors)


def test_wrong_difficulty_distribution_fails():
    quiz = make_quiz()
    quiz["settings"]["difficulty_distribution"] = {
        "easy": 2,
        "medium": 6,
        "hard": 2,
    }

    errors = validate_quiz(quiz, SCHEMA_PATH)

    assert any("expected 2 easy" in error for error in errors)
    assert any("expected 6 medium" in error for error in errors)


def test_question_count_mismatch_fails():
    quiz = make_quiz()
    quiz["settings"]["question_count"] = 9

    errors = validate_quiz(quiz, SCHEMA_PATH)

    assert any("question_count is 9" in error for error in errors)


def test_unknown_topic_reference_fails():
    quiz = make_quiz()
    quiz["questions"][0]["topic_id"] = "topic_missing"

    errors = validate_quiz(quiz, SCHEMA_PATH)

    assert any("does not reference an existing topic" in error for error in errors)


def test_duplicate_question_id_fails():
    quiz = make_quiz()
    quiz["questions"][1]["id"] = quiz["questions"][0]["id"]

    errors = validate_quiz(quiz, SCHEMA_PATH)

    assert any("duplicate question id" in error for error in errors)


def test_duplicate_topic_id_fails():
    quiz = make_quiz()
    quiz["topics"].append({"topic_id": "topic_01", "name": "Duplicate topic"})

    errors = validate_quiz(quiz, SCHEMA_PATH)

    assert any("duplicate topic_id" in error for error in errors)


def test_invalid_json_file_returns_readable_error(tmp_path):
    bad_file = tmp_path / "broken.json"
    bad_file.write_text('{"schema_version": ', encoding="utf-8")

    errors = validate_quiz_file(bad_file, SCHEMA_PATH)

    assert len(errors) == 1
    assert "Invalid JSON" in errors[0]


def test_missing_file_returns_error(tmp_path):
    errors = validate_quiz_file(tmp_path / "missing.json", SCHEMA_PATH)

    assert len(errors) == 1
    assert "Input file not found" in errors[0]


def test_valid_json_file_passes(tmp_path):
    quiz_file = tmp_path / "quiz.json"
    quiz_file.write_text(json.dumps(make_quiz(), ensure_ascii=False), encoding="utf-8")

    errors = validate_quiz_file(quiz_file, SCHEMA_PATH)

    assert errors == []

def test_invalid_utf8_file_returns_readable_error(tmp_path):
    path = tmp_path / "invalid_utf8.json"
    path.write_bytes(b'\xff\xfe\xfa')

    errors = validate_quiz_file(path)

    assert errors
    assert any("UTF-8" in error for error in errors)