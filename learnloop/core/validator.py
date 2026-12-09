"""Structural and semantic validation for LearnLoop AI quiz files (contract v1.1)."""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator
from jsonschema.exceptions import SchemaError

DEFAULT_SCHEMA_PATH = Path(__file__).resolve().parents[2] / "schemas" / "quiz.schema.json"
VALID_DIFFICULTIES = ("easy", "medium", "hard")


def _format_path(path: Any) -> str:
    """Convert a jsonschema path into a readable JSON-style location."""
    parts = list(path)
    result = "$"
    for part in parts:
        result += f"[{part}]" if isinstance(part, int) else f".{part}"
    return result


def validate_quiz(
    quiz: dict[str, Any],
    schema_path: str | Path | None = None,
) -> list[str]:
    """Return a list of validation errors; an empty list means the quiz is valid.

    Checks JSON Schema constraints plus cross-field rules that JSON Schema
    cannot conveniently enforce (IDs, topic references, counts and difficulty
    distribution).
    """
    errors: list[str] = []
    schema_file = Path(schema_path) if schema_path else DEFAULT_SCHEMA_PATH

    if not isinstance(quiz, dict):
        return ["$: quiz root must be a JSON object"]

    if not schema_file.is_file():
        return [f"Schema file not found: {schema_file}"]

    try:
        schema = json.loads(schema_file.read_text(encoding="utf-8"))
        Draft202012Validator.check_schema(schema)
        schema_validator = Draft202012Validator(schema)
        for error in sorted(schema_validator.iter_errors(quiz), key=lambda e: list(map(str, e.path))):
            errors.append(f"{_format_path(error.absolute_path)}: {error.message}")
    except (OSError, json.JSONDecodeError, SchemaError) as exc:
        return [f"Could not load or validate schema: {exc}"]

    # Cross-field checks are only safe when the relevant values have the
    # expected container types. Schema errors above will still be reported.
    settings = quiz.get("settings")
    topics = quiz.get("topics")
    questions = quiz.get("questions")

    if isinstance(settings, dict) and isinstance(questions, list):
        question_count = settings.get("question_count")
        if isinstance(question_count, int) and not isinstance(question_count, bool):
            if len(questions) != question_count:
                errors.append(
                    f"$.questions: contains {len(questions)} questions, "
                    f"but settings.question_count is {question_count}"
                )

        distribution = settings.get("difficulty_distribution")
        if isinstance(distribution, dict):
            if set(distribution) != set(VALID_DIFFICULTIES):
                errors.append(
                    "$.settings.difficulty_distribution: must contain exactly "
                    "easy, medium and hard"
                )
            else:
                values_are_integers = all(
                    isinstance(distribution[level], int)
                    and not isinstance(distribution[level], bool)
                    for level in VALID_DIFFICULTIES
                )
                if values_are_integers:
                    expected_total = sum(distribution.values())
                    if isinstance(question_count, int) and not isinstance(question_count, bool):
                        if expected_total != question_count:
                            errors.append(
                                "$.settings.difficulty_distribution: values sum to "
                                f"{expected_total}, but question_count is {question_count}"
                            )

                    actual = Counter(
                        q.get("difficulty")
                        for q in questions
                        if isinstance(q, dict) and q.get("difficulty") in VALID_DIFFICULTIES
                    )
                    for level in VALID_DIFFICULTIES:
                        expected = distribution[level]
                        found = actual[level]
                        if found != expected:
                            errors.append(
                                f"$.questions: expected {expected} {level} question(s), "
                                f"found {found}"
                            )

    if isinstance(topics, list):
        topic_ids = [
            topic.get("topic_id")
            for topic in topics
            if isinstance(topic, dict) and isinstance(topic.get("topic_id"), str)
        ]
        duplicates = sorted(value for value, count in Counter(topic_ids).items() if count > 1)
        for duplicate in duplicates:
            errors.append(f"$.topics: duplicate topic_id {duplicate!r}")
        known_topic_ids = set(topic_ids)
    else:
        known_topic_ids = set()

    if isinstance(questions, list):
        question_ids = [
            question.get("id")
            for question in questions
            if isinstance(question, dict) and isinstance(question.get("id"), str)
        ]
        duplicates = sorted(value for value, count in Counter(question_ids).items() if count > 1)
        for duplicate in duplicates:
            errors.append(f"$.questions: duplicate question id {duplicate!r}")

        if isinstance(topics, list):
            for index, question in enumerate(questions):
                if not isinstance(question, dict):
                    continue
                topic_id = question.get("topic_id")
                if isinstance(topic_id, str) and topic_id not in known_topic_ids:
                    errors.append(
                        f"$.questions[{index}].topic_id: {topic_id!r} "
                        "does not reference an existing topic"
                    )

    return errors


def validate_quiz_file(
    input_path: str | Path,
    schema_path: str | Path | None = None,
) -> list[str]:
    """Load a quiz JSON file and return validation errors."""
    path = Path(input_path)
    try:
        quiz = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return [f"Input file not found: {path}"]
    except json.JSONDecodeError as exc:
        return [f"Invalid JSON at line {exc.lineno}, column {exc.colno}: {exc.msg}"]
    except UnicodeDecodeError as exc:
        return [f"Input file is not valid UTF-8: {exc}"]
    except OSError as exc:
        return [f"Could not read input file: {exc}"]

    return validate_quiz(quiz, schema_path)


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate a LearnLoop AI quiz (contract v1.1).")
    parser.add_argument("--input", required=True, help="Path to quiz JSON file")
    parser.add_argument(
        "--schema",
        default=str(DEFAULT_SCHEMA_PATH),
        help="Path to quiz.schema.json (defaults to the project schemas directory)",
    )
    args = parser.parse_args()

    print("LEARNLOOP QUIZ VALIDATION")
    errors = validate_quiz_file(args.input, args.schema)
    if errors:
        for error in errors:
            print(f"[ERROR] {error}")
        print(f"STATUS: INVALID ({len(errors)} error(s))")
        return 1

    print("[OK] JSON syntax")
    print("[OK] JSON Schema")
    print("[OK] Question count and difficulty distribution")
    print("[OK] Unique topic and question IDs")
    print("[OK] Topic references")
    print("STATUS: VALID")
    return 0


if __name__ == "__main__":
    sys.exit(main())
