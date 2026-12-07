from __future__ import annotations

import sqlite3

import pytest

from learnloop.core.analytics import (
    get_average_score,
    get_learning_analytics,
    get_retake_progress,
    get_score_history,
    get_topic_performance,
)
from learnloop.core.storage import initialize_database, save_attempt, save_quiz


@pytest.fixture
def db_path(tmp_path):
    path = tmp_path / "analytics.db"
    initialize_database(path)
    return path


def make_quiz(quiz_id="quiz-a", title="SQL basics"):
    return {
        "quiz_id": quiz_id,
        "title": title,
        "schema_version": "1.1",
        "questions": [
            {"id": "q1", "topic_id": "select", "correct_answer": 0},
            {"id": "q2", "topic_id": "select", "correct_answer": 1},
            {"id": "q3", "topic_id": "joins", "correct_answer": 2},
        ],
    }


def add_attempt(db_path, quiz_id, attempt_id, answers, score, correct):
    return save_attempt(
        quiz_id, answers, score, 3, correct, db_path, attempt_id=attempt_id
    )


def test_empty_database_returns_empty_analytics(db_path):
    assert get_average_score(db_path) == 0.0
    assert get_score_history(db_path) == []
    assert get_topic_performance(db_path) == []
    assert get_retake_progress(db_path) == []
    result = get_learning_analytics(db_path)
    assert result["attempts_count"] == 0
    assert result["weakest_topics"] == []
    assert result["strongest_topics"] == []


def test_average_score_across_quizzes(db_path):
    save_quiz(make_quiz(), db_path, quiz_id="quiz-a")
    save_quiz(make_quiz("quiz-b", "SQL advanced"), db_path, quiz_id="quiz-b")
    add_attempt(db_path, "quiz-a", "a1", {"q1": 0}, 33.33, 1)
    add_attempt(db_path, "quiz-b", "b1", {"q1": 0, "q2": 1}, 66.67, 2)
    assert get_average_score(db_path) == 50.0


def test_average_score_can_be_filtered_by_quiz(db_path):
    save_quiz(make_quiz(), db_path, quiz_id="quiz-a")
    save_quiz(make_quiz("quiz-b"), db_path, quiz_id="quiz-b")
    add_attempt(db_path, "quiz-a", "a1", {}, 0, 0)
    add_attempt(db_path, "quiz-b", "b1", {}, 100, 3)
    assert get_average_score(db_path, quiz_id="quiz-a") == 0.0


def test_history_is_chronological_and_has_quiz_title(db_path):
    save_quiz(make_quiz(), db_path, quiz_id="quiz-a")
    add_attempt(db_path, "quiz-a", "later", {}, 0, 0)
    add_attempt(db_path, "quiz-a", "earlier", {}, 0, 0)
    # Give deterministic chronology independent of insertion timing.
    with sqlite3.connect(db_path) as connection:
        connection.execute(
            "UPDATE attempts SET completed_at = ? WHERE attempt_id = ?",
            ("2025-01-02T00:00:00+00:00", "later"),
        )
        connection.execute(
            "UPDATE attempts SET completed_at = ? WHERE attempt_id = ?",
            ("2025-01-01T00:00:00+00:00", "earlier"),
        )
    history = get_score_history(db_path)
    assert [item["attempt_id"] for item in history] == ["earlier", "later"]
    assert history[0]["quiz_title"] == "SQL basics"


def test_topic_performance_aggregates_answers_using_scoring(db_path):
    save_quiz(make_quiz(), db_path, quiz_id="quiz-a")
    add_attempt(db_path, "quiz-a", "a1", {"q1": 0, "q2": 0, "q3": 2}, 66.67, 2)
    topics = {item["topic_id"]: item for item in get_topic_performance(db_path)}
    assert topics["select"]["total_questions"] == 2
    assert topics["select"]["correct_answers"] == 1
    assert topics["select"]["incorrect_answers"] == 1
    assert topics["select"]["score"] == 50.0
    assert topics["joins"]["score"] == 100.0


def test_unanswered_questions_count_as_incorrect_for_topic_accuracy(db_path):
    save_quiz(make_quiz(), db_path, quiz_id="quiz-a")
    add_attempt(db_path, "quiz-a", "a1", {}, 0, 0)
    topics = get_topic_performance(db_path)
    assert all(item["score"] == 0.0 for item in topics)
    assert sum(item["incorrect_answers"] for item in topics) == 3


def test_unassigned_topic_is_preserved(db_path):
    quiz = {"questions": [{"id": "q1", "correct_answer": 0}]}
    save_quiz(quiz, db_path, quiz_id="quiz-a")
    add_attempt(db_path, "quiz-a", "a1", {"q1": 0}, 100, 1)
    assert get_topic_performance(db_path)[0]["topic_id"] == "unassigned"


def test_retake_progress_compares_first_latest_and_best(db_path):
    save_quiz(make_quiz(), db_path, quiz_id="quiz-a")
    for attempt_id, score, date in [
        ("a1", 30, "2025-01-01T00:00:00+00:00"),
        ("a2", 80, "2025-01-02T00:00:00+00:00"),
        ("a3", 60, "2025-01-03T00:00:00+00:00"),
    ]:
        add_attempt(db_path, "quiz-a", attempt_id, {}, score, 1)
        with sqlite3.connect(db_path) as connection:
            connection.execute(
                "UPDATE attempts SET completed_at = ? WHERE attempt_id = ?",
                (date, attempt_id),
            )
    item = get_retake_progress(db_path)[0]
    assert item["attempts_count"] == 3
    assert item["first_score"] == 30
    assert item["latest_score"] == 60
    assert item["best_score"] == 80
    assert item["score_change"] == 30


def test_quiz_filter_does_not_mix_other_quizzes(db_path):
    save_quiz(make_quiz(), db_path, quiz_id="quiz-a")
    save_quiz(make_quiz("quiz-b", "Other"), db_path, quiz_id="quiz-b")
    add_attempt(db_path, "quiz-a", "a1", {"q1": 0}, 33.33, 1)
    add_attempt(db_path, "quiz-b", "b1", {"q1": 0}, 33.33, 1)
    assert len(get_score_history(db_path, quiz_id="quiz-a")) == 1
    assert len(get_topic_performance(db_path, quiz_id="quiz-a")) == 2
    assert len(get_retake_progress(db_path, quiz_id="quiz-a")) == 1


def test_corrupt_answer_payload_is_reported(db_path):
    save_quiz(make_quiz(), db_path, quiz_id="quiz-a")
    add_attempt(db_path, "quiz-a", "a1", {"q1": 0}, 33.33, 1)
    with sqlite3.connect(db_path) as connection:
        connection.execute(
            "UPDATE attempts SET answers_json = ? WHERE attempt_id = ?",
            ("not-json", "a1"),
        )
    with pytest.raises(ValueError):
        get_topic_performance(db_path)


def test_invalid_stored_answers_are_rejected_by_scoring(db_path):
    save_quiz(make_quiz(), db_path, quiz_id="quiz-a")
    add_attempt(db_path, "quiz-a", "a1", {"q1": 9}, 0, 0)
    with pytest.raises(ValueError):
        get_topic_performance(db_path)


def test_summary_contains_all_five_analytics_outputs(db_path):
    save_quiz(make_quiz(), db_path, quiz_id="quiz-a")
    add_attempt(db_path, "quiz-a", "a1", {"q1": 0}, 33.33, 1)
    result = get_learning_analytics(db_path)
    assert set(result) == {
        "average_score", "attempts_count", "score_history",
        "topic_performance", "weakest_topics", "strongest_topics",
        "retake_progress",
    }
    assert result["average_score"] == 33.33