import pytest

from learnloop.core.scoring import calculate_results, score_quiz


@pytest.fixture
def quiz():
    return {
        "questions": [
            {"id": "q1", "topic_id": "topic_sql", "correct_answer": 1,
             "explanation": "JOIN combines rows."},
            {"id": "q2", "topic_id": "topic_sql", "correct_answer": 0,
             "explanation": "WHERE filters rows."},
            {"id": "q3", "topic_id": "topic_python", "correct_answer": 2,
             "explanation": "A list is ordered."},
            {"id": "q4", "topic_id": "topic_python", "correct_answer": 3},
        ]
    }


def test_all_answers_correct(quiz):
    result = score_quiz(quiz, {"q1": 1, "q2": 0, "q3": 2, "q4": 3})
    assert result["score"] == 100
    assert result["correct_answers"] == 4
    assert result["incorrect_answers"] == 0
    assert result["unanswered_questions"] == 0


def test_all_answers_wrong(quiz):
    result = score_quiz(quiz, {"q1": 0, "q2": 1, "q3": 0, "q4": 0})
    assert result["score"] == 0
    assert result["correct_answers"] == 0
    assert result["incorrect_answers"] == 4


def test_partial_answers_count_unanswered_in_denominator(quiz):
    result = score_quiz(quiz, {"q1": 1, "q2": 0})
    assert result["score"] == 50
    assert result["answered_questions"] == 2
    assert result["unanswered_questions"] == 2


def test_missing_and_none_answers_are_unanswered(quiz):
    result = score_quiz(quiz, {"q1": None})
    assert result["answered_questions"] == 0
    assert result["unanswered_questions"] == 4


def test_question_level_result_contains_explanation(quiz):
    result = score_quiz(quiz, {"q1": 1})
    first = result["question_results"][0]
    assert first["question_id"] == "q1"
    assert first["is_correct"] is True
    assert first["explanation"] == "JOIN combines rows."


def test_topic_statistics_are_calculated(quiz):
    result = score_quiz(quiz, {"q1": 1, "q2": 1, "q3": 2})
    by_topic = {item["topic_id"]: item for item in result["topic_results"]}
    assert by_topic["topic_sql"]["total_questions"] == 2
    assert by_topic["topic_sql"]["correct_answers"] == 1
    assert by_topic["topic_sql"]["score"] == 50
    assert by_topic["topic_python"]["score"] == 50


def test_topic_without_topic_id_is_grouped_as_unassigned():
    result = score_quiz({"questions": [{"id": "q1", "correct_answer": 0}]}, {"q1": 0})
    assert result["topic_results"][0]["topic_id"] == "unassigned"


def test_calculate_results_alias(quiz):
    assert calculate_results(quiz, {"q1": 1}) == score_quiz(quiz, {"q1": 1})


def test_unknown_question_id_is_rejected(quiz):
    with pytest.raises(ValueError, match="unknown question IDs"):
        score_quiz(quiz, {"q999": 0})


@pytest.mark.parametrize("answer", [-1, 4, 1.5, True, "1"])
def test_invalid_selected_answer_is_rejected(quiz, answer):
    with pytest.raises(ValueError, match="answer for question"):
        score_quiz(quiz, {"q1": answer})


@pytest.mark.parametrize("correct", [-1, 4, 1.5, True])
def test_invalid_correct_answer_is_rejected(quiz, correct):
    quiz["questions"][0]["correct_answer"] = correct
    with pytest.raises(ValueError, match="correct_answer"):
        score_quiz(quiz, {})


def test_empty_quiz_is_rejected():
    with pytest.raises(ValueError, match="non-empty"):
        score_quiz({"questions": []}, {})


def test_duplicate_question_ids_are_rejected():
    quiz = {"questions": [
        {"id": "same", "correct_answer": 0},
        {"id": "same", "correct_answer": 1},
    ]}
    with pytest.raises(ValueError, match="duplicate question id"):
        score_quiz(quiz, {})


def test_wrong_input_types_are_rejected():
    with pytest.raises(TypeError, match="quiz"):
        score_quiz([], {})
    with pytest.raises(TypeError, match="answers"):
        score_quiz({"questions": [{"id": "q", "correct_answer": 0}]}, [])


def test_non_dictionary_question_is_rejected():
    with pytest.raises(TypeError, match="question at position"):
        score_quiz({"questions": [None]}, {})


def test_invalid_question_id_is_rejected():
    with pytest.raises(ValueError, match="valid id"):
        score_quiz({"questions": [{"id": "", "correct_answer": 0}]}, {})


def test_score_is_rounded_to_two_decimals():
    quiz = {"questions": [
        {"id": "q1", "correct_answer": 0},
        {"id": "q2", "correct_answer": 0},
        {"id": "q3", "correct_answer": 0},
    ]}
    assert score_quiz(quiz, {"q1": 0})["score"] == 33.33
