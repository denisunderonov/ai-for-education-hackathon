"""Answer checking and result calculation for LearnLoop AI.

This module is deterministic: it does not call an LLM or access the database.
Persistence is handled separately by learnloop.core.storage.
"""

from __future__ import annotations

from typing import Any


def score_quiz(quiz: dict[str, Any], answers: dict[str, Any]) -> dict[str, Any]:
    """Evaluate user answers and return a detailed result.

    Args:
        quiz: A quiz dictionary containing a non-empty ``questions`` list.
              Each question must have ``id``, ``correct_answer`` and may have
              ``topic_id``, ``explanation`` and ``options``.
        answers: Mapping of question ID to selected option index (0..3).
                 Missing keys and explicit None mean unanswered.

    Returns:
        A JSON-serializable result with overall, per-question and per-topic
        statistics. The overall score uses all quiz questions as denominator.

    Raises:
        TypeError: if quiz, answers or question structures have wrong types.
        ValueError: if required fields are missing, IDs are duplicated, an
                    answer refers to an unknown question, or an option index
                    is invalid.
    """
    if not isinstance(quiz, dict):
        raise TypeError("quiz must be a dictionary")
    if not isinstance(answers, dict):
        raise TypeError("answers must be a dictionary")

    questions = quiz.get("questions")
    if not isinstance(questions, list) or not questions:
        raise ValueError("quiz must contain a non-empty 'questions' list")

    question_by_id: dict[str, dict[str, Any]] = {}
    for position, question in enumerate(questions, start=1):
        if not isinstance(question, dict):
            raise TypeError(f"question at position {position} must be a dictionary")
        question_id = question.get("id")
        if not isinstance(question_id, str) or not question_id:
            raise ValueError(f"question at position {position} has no valid id")
        if question_id in question_by_id:
            raise ValueError(f"duplicate question id: {question_id}")
        correct = question.get("correct_answer")
        if not isinstance(correct, int) or isinstance(correct, bool) or not 0 <= correct <= 3:
            raise ValueError(f"question {question_id}: correct_answer must be an integer from 0 to 3")
        question_by_id[question_id] = question

    unknown_ids = set(answers) - set(question_by_id)
    if unknown_ids:
        unknown = ", ".join(sorted(str(item) for item in unknown_ids))
        raise ValueError(f"answers contain unknown question IDs: {unknown}")

    question_results: list[dict[str, Any]] = []
    topic_stats: dict[str, dict[str, Any]] = {}
    correct_count = 0
    answered_count = 0

    for question in questions:
        question_id = question["id"]
        selected = answers.get(question_id)
        if selected is not None:
            if not isinstance(selected, int) or isinstance(selected, bool) or not 0 <= selected <= 3:
                raise ValueError(
                    f"answer for question {question_id} must be None or an integer from 0 to 3"
                )
            answered_count += 1

        is_correct = selected is not None and selected == question["correct_answer"]
        if is_correct:
            correct_count += 1

        topic_id = question.get("topic_id") or "unassigned"
        if topic_id not in topic_stats:
            topic_stats[topic_id] = {
                "topic_id": topic_id,
                "total_questions": 0,
                "correct_answers": 0,
            }
        topic_stats[topic_id]["total_questions"] += 1
        if is_correct:
            topic_stats[topic_id]["correct_answers"] += 1

        question_results.append({
            "question_id": question_id,
            "topic_id": topic_id,
            "selected_answer": selected,
            "correct_answer": question["correct_answer"],
            "is_correct": is_correct,
            "is_answered": selected is not None,
            "explanation": question.get("explanation", ""),
        })

    total = len(questions)
    incorrect_count = answered_count - correct_count
    unanswered_count = total - answered_count
    score = round(correct_count / total * 100, 2)

    topic_results = []
    for stats in topic_stats.values():
        topic_total = stats["total_questions"]
        topic_correct = stats["correct_answers"]
        topic_results.append({
            **stats,
            "incorrect_answers": topic_total - topic_correct,
            "score": round(topic_correct / topic_total * 100, 2),
        })

    return {
        "total_questions": total,
        "answered_questions": answered_count,
        "correct_answers": correct_count,
        "incorrect_answers": incorrect_count,
        "unanswered_questions": unanswered_count,
        "score": score,
        "question_results": question_results,
        "topic_results": topic_results,
    }

# Descriptive alias for callers that prefer a verb phrase.
calculate_results = score_quiz



