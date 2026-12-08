"""Integration tests for the LearnLoop application service."""
import json

import pytest

from learnloop import service


@pytest.fixture
def db_path(tmp_path):
    return tmp_path / "data" / "service_test.db"


@pytest.fixture
def sample_quiz():
    
    return {
        "schema_version": "1.1",
        "title": "Основы SQL",
        "description": "Проверка базовых понятий SQL",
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
                "difficulty": level,
                "type": "single_choice",
                "question": f"Question {i}",
                "options": ["A", "B", "C", "D"],
                "correct_answer": 0,
                "explanation": "Internal explanation",
                "source_excerpt": "Internal source excerpt",
            }
            for i, level in enumerate(("easy", "medium", "hard"))
        ],
    }


def test_process_material_returns_extracted_payload(tmp_path):
    source = tmp_path / "lesson.md"
    source.write_text("# SQL\nSELECT * FROM users;", encoding="utf-8")
    output = tmp_path / "extracted.json"

    extracted = service.process_material(source, output)

    assert extracted["source_document"] == "lesson.md"
    assert "SELECT * FROM users" in extracted["text"]
    assert json.loads(output.read_text(encoding="utf-8")) == extracted


def test_process_material_wraps_parser_error(tmp_path):
    with pytest.raises(service.MaterialProcessingError):
        service.process_material(tmp_path / "missing.md")


def test_validate_quiz_accepts_valid_quiz(sample_quiz):
    sample_quiz["quiz_id"] = "quiz_service_test"
    assert service.validate_quiz(sample_quiz) is None


def test_save_quiz_generates_id_before_validation_and_does_not_mutate_input(db_path, sample_quiz):
    original = dict(sample_quiz)
    quiz_id = service.save_quiz(sample_quiz, db_path)

    assert quiz_id.startswith("quiz_")
    assert "quiz_id" not in sample_quiz
    assert service.get_quiz(quiz_id, db_path)["quiz_id"] == quiz_id
    assert sample_quiz == original


def test_save_quiz_accepts_json_path(db_path, sample_quiz, tmp_path):
    sample_quiz["quiz_id"] = "quiz_from_file"
    source = tmp_path / "quiz.json"
    source.write_text(json.dumps(sample_quiz), encoding="utf-8")
    assert service.save_quiz(source, db_path) == "quiz_from_file"


def test_save_quiz_rejects_invalid_quiz_without_persisting(db_path, sample_quiz):
    sample_quiz["quiz_id"] = "quiz_invalid"
    sample_quiz["questions"].pop()
    with pytest.raises(service.QuizValidationError) as error:
        service.save_quiz(sample_quiz, db_path)
    with pytest.raises(service.QuizNotFoundError):
        service.get_quiz("quiz_invalid", db_path)
    assert error.value.errors

def test_save_quiz_rejects_invalid_json_root(tmp_path, db_path):
    source = tmp_path / "quiz.json"
    source.write_text("[]", encoding="utf-8")
    with pytest.raises(service.QuizInputError):
        service.save_quiz(source, db_path)


def test_get_quiz_for_learning_hides_answer_and_hints(db_path, sample_quiz):
    quiz_id = service.save_quiz(sample_quiz, db_path)
    safe_quiz = service.get_quiz_for_learning(quiz_id, db_path)
    for question in safe_quiz["questions"]:
        assert "correct_answer" not in question
        assert "explanation" not in question
        assert "source_excerpt" not in question
    assert "correct_answer" in service.get_quiz(quiz_id, db_path)["questions"][0]


def test_get_quiz_raises_not_found(db_path):
    with pytest.raises(service.QuizNotFoundError):
        service.get_quiz("quiz_missing", db_path)


def test_submit_attempt_scores_on_server_and_persists(db_path, sample_quiz):
    quiz_id = service.save_quiz(sample_quiz, db_path)
    submitted = service.submit_attempt(quiz_id, {"q0": 0, "q1": 2}, db_path)

    assert submitted["result"]["total_questions"] == 3
    assert submitted["result"]["correct_answers"] == 1
    assert submitted["result"]["score"] == pytest.approx(33.33)
    attempt = service.get_attempt(submitted["attempt_id"], db_path)
    assert attempt["answers"] == {"q0": 0, "q1": 2}
    assert attempt["score"] == pytest.approx(33.33)

def test_multiple_attempts_for_same_quiz_are_persisted(db_path, sample_quiz):
    quiz_id = service.save_quiz(sample_quiz, db_path)

    first = service.submit_attempt(
        quiz_id, {"q0": 0, "q1": 2}, db_path
    )
    second = service.submit_attempt(
        quiz_id, {"q0": 1, "q1": 2}, db_path
    )

    assert first["attempt_id"] != second["attempt_id"]

    first_saved = service.get_attempt(first["attempt_id"], db_path)
    second_saved = service.get_attempt(second["attempt_id"], db_path)

    assert first_saved["answers"] == {"q0": 0, "q1": 2}
    assert second_saved["answers"] == {"q0": 1, "q1": 2}

    analytics = service.get_learning_analytics(db_path)
    assert analytics["attempts_count"] == 2

def test_quiz_analytics_after_multiple_attempts(db_path, sample_quiz):
    quiz_id = service.save_quiz(sample_quiz, db_path)

    first = service.submit_attempt(
        quiz_id, {"q0": 0, "q1": 2}, db_path
    )
    second = service.submit_attempt(
        quiz_id, {"q0": 1, "q1": 2}, db_path
    )

    first_score = first["result"]["score"]
    second_score = second["result"]["score"]

    analytics = service.get_quiz_analytics(quiz_id, db_path)

    assert analytics["attempts_count"] == 2
    expected_average = round((first_score + second_score) / 2, 2)
    assert analytics["average_score"] == pytest.approx(expected_average)

    assert len(analytics["retake_progress"]) == 1

    progress = analytics["retake_progress"][0]
    assert progress["attempts_count"] == 2
    assert progress["first_score"] == pytest.approx(first_score)
    assert progress["latest_score"] == pytest.approx(second_score)
    assert progress["best_score"] == pytest.approx(
        max(first_score, second_score)
    )
    assert progress["score_change"] == pytest.approx(
        second_score - first_score
    )


def test_submit_attempt_rejects_unknown_question(db_path, sample_quiz):
    quiz_id = service.save_quiz(sample_quiz, db_path)
    with pytest.raises(service.AnswerValidationError):
        service.submit_attempt(quiz_id, {"not-a-question": 0}, db_path)

    analytics = service.get_learning_analytics(db_path)
    assert analytics["attempts_count"] == 0


def test_get_attempt_raises_not_found(db_path):
    with pytest.raises(service.AttemptNotFoundError):
        service.get_attempt("attempt_missing", db_path)


def test_quiz_and_global_analytics(db_path, sample_quiz):
    quiz_id = service.save_quiz(sample_quiz, db_path)
    service.submit_attempt(quiz_id, {"q0": 0}, db_path)

    per_quiz = service.get_quiz_analytics(quiz_id, db_path)
    global_result = service.get_learning_analytics(db_path)

    assert per_quiz["attempts_count"] == 1
    assert global_result["attempts_count"] == 1
    assert per_quiz["average_score"] == pytest.approx(33.33)

def test_analytics_across_multiple_quizzes(db_path, sample_quiz):
    first_quiz = dict(sample_quiz)
    first_quiz["quiz_id"] = "quiz_first"
    first_quiz["title"] = "First quiz"

    second_quiz = dict(sample_quiz)
    second_quiz["quiz_id"] = "quiz_second"
    second_quiz["title"] = "Second quiz"

    first_quiz_id = service.save_quiz(first_quiz, db_path)
    second_quiz_id = service.save_quiz(second_quiz, db_path)

    first_attempt = service.submit_attempt(
        first_quiz_id, {"q0": 0}, db_path
    )
    second_attempt = service.submit_attempt(
        second_quiz_id, {"q0": 1}, db_path
    )

    first_analytics = service.get_quiz_analytics(first_quiz_id, db_path)
    second_analytics = service.get_quiz_analytics(second_quiz_id, db_path)
    global_analytics = service.get_learning_analytics(db_path)

    assert first_analytics["attempts_count"] == 1
    assert second_analytics["attempts_count"] == 1

    assert first_analytics["average_score"] == pytest.approx(
        first_attempt["result"]["score"]
    )
    assert second_analytics["average_score"] == pytest.approx(
        second_attempt["result"]["score"]
    )

    assert global_analytics["attempts_count"] == 2

    expected_global_average = round(
        (
            first_attempt["result"]["score"]
            + second_attempt["result"]["score"]
        ) / 2,
        2,
    )
    assert global_analytics["average_score"] == pytest.approx(
        expected_global_average
    )

def test_quiz_analytics_checks_quiz_exists(db_path):
    with pytest.raises(service.QuizNotFoundError):
        service.get_quiz_analytics("quiz_missing", db_path)

def test_full_learning_lifecycle_through_service(tmp_path, db_path, sample_quiz):
    source = tmp_path / "SQL_full.md"
    source.write_text(
        "# SQL\nSELECT * FROM users;",
        encoding="utf-8",
    )
    extracted_output = tmp_path / "extracted.json"

    extracted = service.process_material(source, extracted_output)

    assert "SELECT * FROM users" in extracted["text"]
    assert extracted_output.exists()

    quiz_id = service.save_quiz(sample_quiz, db_path)

    learner_quiz = service.get_quiz_for_learning(quiz_id, db_path)

    assert len(learner_quiz["questions"]) == 3

    for question in learner_quiz["questions"]:
        assert "correct_answer" not in question
        assert "explanation" not in question
        assert "source_excerpt" not in question

    submitted = service.submit_attempt(
        quiz_id,
        {"q0": 0, "q1": 1, "q2": 0},
        db_path,
    )

    assert submitted["result"]["total_questions"] == 3
    assert submitted["result"]["correct_answers"] == 2
    assert submitted["result"]["score"] == pytest.approx(66.67)

    attempt = service.get_attempt(submitted["attempt_id"], db_path)

    assert attempt["answers"] == {"q0": 0, "q1": 1, "q2": 0}
    assert attempt["score"] == pytest.approx(66.67)

    analytics = service.get_quiz_analytics(quiz_id, db_path)

    assert analytics["attempts_count"] == 1
    assert analytics["average_score"] == pytest.approx(66.67)

def test_list_quizzes_returns_metadata_without_full_payload(db_path, sample_quiz):
    quiz = dict(sample_quiz)
    quiz["quiz_id"] = "quiz_listed"
    quiz["title"] = "Listed quiz"
    quiz_id = service.save_quiz(quiz, db_path)

    listed = service.list_quizzes(db_path)

    assert len(listed) == 1
    assert listed[0]["quiz_id"] == quiz_id
    assert listed[0]["title"] == "Listed quiz"
    assert set(listed[0]) == {
        "quiz_id", "title", "source_document", "schema_version", "created_at"
    }
    assert "questions" not in listed[0]
