"""File-based handoff between AI Skills and the LearnLoop service.

The AI agent performs semantic analysis and review. These commands only check
machine-readable contracts and never claim to establish semantic correctness.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from jsonschema import Draft202012Validator
from jsonschema.exceptions import SchemaError

from learnloop import service

ANALYSIS_SCHEMA = Path(__file__).resolve().parents[1] / "schemas" / "analysis.schema.json"


def validate_analysis(path: str | Path) -> list[str]:
    """Return schema and duplicate topic errors for an analysis JSON file."""
    try:
        analysis = json.loads(Path(path).read_text(encoding="utf-8"))
        schema = json.loads(ANALYSIS_SCHEMA.read_text(encoding="utf-8"))
        Draft202012Validator.check_schema(schema)
    except (OSError, UnicodeError, json.JSONDecodeError, SchemaError) as exc:
        return [f"Could not read analysis or schema: {exc}"]
    errors = [
        f"{'/'.join(map(str, error.absolute_path)) or '$'}: {error.message}"
        for error in sorted(Draft202012Validator(schema).iter_errors(analysis),
                            key=lambda error: tuple(map(str, error.absolute_path)))
    ]
    if isinstance(analysis, dict) and isinstance(analysis.get("topics"), list):
        ids = [topic.get("topic_id") for topic in analysis["topics"] if isinstance(topic, dict)]
        seen = set()
        for topic_id in ids:
            if isinstance(topic_id, str):
                if topic_id in seen:
                    errors.append(f"topics: duplicate topic_id {topic_id!r}")
                seen.add(topic_id)
    return errors


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    analysis = commands.add_parser("validate-analysis", help="Check an analysis JSON against its schema")
    analysis.add_argument("--input", required=True)
    quiz = commands.add_parser("import-quiz", help="Validate and store a reviewed quiz")
    quiz.add_argument("--input", required=True)
    quiz.add_argument("--db", default=str(service.DEFAULT_DB_PATH))
    args = parser.parse_args(argv)
    if args.command == "validate-analysis":
        errors = validate_analysis(args.input)
        if errors:
            for error in errors:
                print(f"[ERROR] {error}", file=sys.stderr)
            return 1
        print("Analysis contract valid; semantic review is separate.")
        return 0
    try:
        quiz_id = service.save_quiz(args.input, args.db)
    except service.ServiceError as exc:
        if isinstance(exc, service.QuizValidationError):
            for error in exc.errors:
                print(f"[ERROR] {error}", file=sys.stderr)
        else:
            print(f"[ERROR] {exc}", file=sys.stderr)
        return 1
    print(f"Quiz saved: {quiz_id}. Semantic review must be performed separately.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
