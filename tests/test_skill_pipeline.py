"""Exercise the file handoff between an agent and the application service."""
import json
import subprocess
import sys

from learnloop import service
from learnloop.skill_pipeline import validate_analysis


def run_command(*args):
    return subprocess.run(
        [sys.executable, "-m", "learnloop.skill_pipeline", *map(str, args)],
        capture_output=True, text=True, check=False,
    )


def sample_analysis():
    return {
        "schema_version": "1.1", "document_title": "Water", "subject": "Science",
        "summary": "Water freezes and boils at characteristic temperatures.",
        "topics": [{"topic_id": "topic_water", "name": "Water", "description": "States",
                    "importance": "high", "source_units": ["document_1"]}],
        "key_concepts": ["freezing"], "learning_objectives": ["Describe freezing"],
        "warnings": [],
    }


def sample_quiz():
    return {
        "schema_version": "1.1", "quiz_id": "quiz_water", "title": "Water",
        "description": "States of water", "source_document": "water.txt",
        "settings": {"question_count": 5,
                     "difficulty_distribution": {"easy": 2, "medium": 2, "hard": 1}},
        "topics": [{"topic_id": "topic_water", "name": "Water"}],
        "questions": [
            {"id": f"q{i}", "topic_id": "topic_water", "difficulty": difficulty,
             "type": "single_choice", "question": f"Question number {i}?",
             "options": ["A", "B", "C", "D"], "correct_answer": 0,
             "explanation": "An explanation", "source_excerpt": "Water freezes."}
            for i, difficulty in enumerate(["easy", "easy", "medium", "medium", "hard"])
        ],
    }


def test_file_handoff_validates_and_imports(tmp_path):
    document = tmp_path / "water.txt"
    document.write_text("Water freezes.", encoding="utf-8")
    extracted = tmp_path / "extracted.json"
    service.process_material(document, extracted)
    assert json.loads(extracted.read_text())["sections"][0]["section_id"] == "document_1"
    analysis = tmp_path / "analysis.json"
    analysis.write_text(json.dumps(sample_analysis()), encoding="utf-8")
    result = run_command("validate-analysis", "--input", analysis)
    assert result.returncode == 0, result.stderr
    quiz = tmp_path / "quiz.json"
    quiz.write_text(json.dumps(sample_quiz()), encoding="utf-8")
    db = tmp_path / "data" / "test.db"
    result = run_command("import-quiz", "--input", quiz, "--db", db)
    assert result.returncode == 0, result.stderr
    assert service.get_quiz("quiz_water", db) == sample_quiz()
    assert "semantic review" in result.stdout.lower()


def test_invalid_quiz_is_not_imported(tmp_path):
    quiz = sample_quiz()
    quiz["questions"][0]["correct_answer"] = 7
    path = tmp_path / "invalid.json"
    path.write_text(json.dumps(quiz), encoding="utf-8")
    db = tmp_path / "test.db"
    result = run_command("import-quiz", "--input", path, "--db", db)
    assert result.returncode != 0
    assert "correct_answer" in result.stderr
    assert not db.exists()


def test_analysis_errors_reported(tmp_path):
    path = tmp_path / "analysis.json"
    analysis = sample_analysis()
    analysis["topics"].append(analysis["topics"][0].copy())
    path.write_text(json.dumps(analysis), encoding="utf-8")
    assert "duplicate topic_id" in " ".join(validate_analysis(path))
    path.write_text('{"schema_version": "1.1"}', encoding="utf-8")
    result = run_command("validate-analysis", "--input", path)
    assert result.returncode != 0
    assert "required property" in result.stderr
    assert run_command("validate-analysis", "--input", tmp_path / "missing.json").returncode != 0
