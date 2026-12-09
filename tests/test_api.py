"""HTTP API contract tests using Flask's in-process test client."""
from __future__ import annotations

from io import BytesIO
from pathlib import Path

import pytest

from learnloop import service
from learnloop.web.app import create_app


@pytest.fixture
def db_path(tmp_path: Path) -> Path:
    return tmp_path / "data" / "api_test.db"


@pytest.fixture
def app(db_path: Path):
    application = create_app({"TESTING": True, "DATABASE": str(db_path)})
    return application


@pytest.fixture
def client(app):
    return app.test_client()


@pytest.fixture
def sample_quiz():
    return {
        "schema_version": "1.1",
        "quiz_id": "quiz_api_test",
        "title": "API test quiz",
        "description": "Quiz used by HTTP API tests",
        "source_document": "api_test.md",
        "settings": {
            "question_count": 3,
            "difficulty_distribution": {"easy": 1, "medium": 1, "hard": 1},
        },
        "topics": [{"topic_id": "topic_api", "name": "API topic"}],
        "questions": [
            {
                "id": f"q{i}",
                "topic_id": "topic_api",
                "difficulty": level,
                "type": "single_choice",
                "question": f"Question {i}?",
                "options": ["A", "B", "C", "D"],
                "correct_answer": 0,
                "explanation": f"Explanation for question {i}",
                "source_excerpt": f"Source excerpt {i}",
            }
            for i, level in enumerate(("easy", "medium", "hard"))
        ],
    }


@pytest.fixture
def saved_quiz(db_path: Path, sample_quiz: dict) -> str:
    return service.save_quiz(sample_quiz, db_path)


def test_get_quizzes_returns_metadata_only(client, db_path, sample_quiz, saved_quiz):
    response = client.get("/api/quizzes")

    assert response.status_code == 200
    payload = response.get_json()
    assert len(payload["quizzes"]) == 1
    item = payload["quizzes"][0]
    assert item["quiz_id"] == saved_quiz
    assert item["title"] == sample_quiz["title"]
    assert item["source_document"] == sample_quiz["source_document"]
    assert item["schema_version"] == "1.1"
    assert "created_at" in item
    assert "questions" not in item
    assert "quiz_json" not in item
    assert "correct_answer" not in item


def test_get_quiz_returns_learner_safe_projection(client, saved_quiz):
    response = client.get(f"/api/quizzes/{saved_quiz}")

    assert response.status_code == 200
    quiz = response.get_json()
    assert quiz["quiz_id"] == saved_quiz
    assert len(quiz["questions"]) == 3
    for question in quiz["questions"]:
        assert "correct_answer" not in question
        assert "explanation" not in question
        assert "source_excerpt" not in question
        assert question["options"] == ["A", "B", "C", "D"]


def test_get_unknown_quiz_returns_404(client):
    response = client.get("/api/quizzes/quiz_missing")

    assert response.status_code == 404
    assert response.get_json()["error"]["code"] == "not_found"


def test_submit_attempt_scores_persists_and_returns_location(
    client, saved_quiz
):
    response = client.post(
        f"/api/quizzes/{saved_quiz}/attempts",
        json={"answers": {"q0": 0, "q1": 2, "q2": None}},
    )

    assert response.status_code == 201
    body = response.get_json()
    assert body["attempt_id"].startswith("attempt_")
    result = body["result"]
    assert result["total_questions"] == 3
    assert result["answered_questions"] == 2
    assert result["correct_answers"] == 1
    assert result["incorrect_answers"] == 1
    assert result["unanswered_questions"] == 1
    assert result["score"] == pytest.approx(33.33)
    assert result["question_results"][0]["correct_answer"] == 0
    assert result["question_results"][0]["explanation"] == "Explanation for question 0"
    assert response.headers["Location"] == f"/api/attempts/{body['attempt_id']}"

    saved = client.get(response.headers["Location"])
    assert saved.status_code == 200
    attempt = saved.get_json()
    assert attempt["attempt_id"] == body["attempt_id"]
    assert attempt["quiz_id"] == saved_quiz
    assert attempt["answers"] == {"q0": 0, "q1": 2, "q2": None}
    assert attempt["score"] == pytest.approx(33.33)


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"answers": []},
        {"answers": {}, "score": 100},
        {"answers": {}, "extra": True},
    ],
)
def test_submit_attempt_rejects_invalid_request_shape(client, saved_quiz, payload):
    response = client.post(
        f"/api/quizzes/{saved_quiz}/attempts", json=payload
    )

    assert response.status_code == 400
    assert response.get_json()["error"]["code"] in {"bad_request", "invalid_request"}


def test_submit_attempt_rejects_missing_or_invalid_json_content_type(
    client, saved_quiz
):
    response = client.post(
        f"/api/quizzes/{saved_quiz}/attempts",
        data='{"answers": {}}',
        content_type="text/plain",
    )

    assert response.status_code == 400
    assert response.get_json()["error"]["code"] == "bad_request"


def test_submit_attempt_rejects_malformed_json(client, saved_quiz):
    response = client.post(
        f"/api/quizzes/{saved_quiz}/attempts",
        data='{"answers": ',
        content_type="application/json",
    )

    assert response.status_code == 400
    assert response.get_json()["error"]["code"] == "bad_request"


@pytest.mark.parametrize(
    "answers",
    [
        {"q0": -1},
        {"q0": 4},
        {"unknown_question": 0},
        {"q0": "0"},
    ],
)
def test_submit_attempt_rejects_invalid_answers(client, saved_quiz, answers):
    response = client.post(
        f"/api/quizzes/{saved_quiz}/attempts", json={"answers": answers}
    )

    assert response.status_code == 400
    assert response.get_json()["error"]["code"] == "invalid_request"


def test_submit_attempt_for_unknown_quiz_returns_404(client):
    response = client.post(
        "/api/quizzes/quiz_missing/attempts", json={"answers": {}}
    )

    assert response.status_code == 404
    assert response.get_json()["error"]["code"] == "not_found"


def test_get_unknown_attempt_returns_404(client):
    response = client.get("/api/attempts/attempt_missing")

    assert response.status_code == 404
    assert response.get_json()["error"]["code"] == "not_found"


def test_analytics_returns_global_and_per_quiz_results(client, saved_quiz):
    submitted = client.post(
        f"/api/quizzes/{saved_quiz}/attempts",
        json={"answers": {"q0": 0, "q1": 1}},
    )
    assert submitted.status_code == 201

    global_response = client.get("/api/analytics")
    quiz_response = client.get(f"/api/analytics?quiz_id={saved_quiz}")

    for response in (global_response, quiz_response):
        assert response.status_code == 200
        analytics = response.get_json()
        assert analytics["attempts_count"] == 1
        assert analytics["average_score"] == pytest.approx(33.33)
        assert len(analytics["score_history"]) == 1
        assert "topic_performance" in analytics
        assert "weakest_topics" in analytics
        assert "strongest_topics" in analytics
        assert "retake_progress" in analytics


def test_analytics_rejects_repeated_or_empty_quiz_id(client, saved_quiz):
    repeated = client.get(
        f"/api/analytics?quiz_id={saved_quiz}&quiz_id={saved_quiz}"
    )
    empty = client.get("/api/analytics?quiz_id=")

    assert repeated.status_code == 400
    assert empty.status_code == 400
    assert repeated.get_json()["error"]["code"] == "bad_request"
    assert empty.get_json()["error"]["code"] == "bad_request"


def test_analytics_for_unknown_quiz_returns_404(client):
    response = client.get("/api/analytics?quiz_id=quiz_missing")

    assert response.status_code == 404
    assert response.get_json()["error"]["code"] == "not_found"


def test_extract_material_returns_parser_payload_and_removes_temp_file(
    client, monkeypatch
):
    original_process = service.process_material
    processed_paths: list[Path] = []

    def track_process(path):
        processed_paths.append(Path(path))
        return original_process(path)

    monkeypatch.setattr(service, "process_material", track_process)
    response = client.post(
        "/api/materials/extract",
        data={"file": (BytesIO(b"# API test\nExtract this text."), "lesson.md")},
        content_type="multipart/form-data",
    )

    assert response.status_code == 200
    extracted = response.get_json()["extracted"]
    assert extracted["source_document"] == "lesson.md"
    assert extracted["source_format"] == "md"
    assert "Extract this text." in extracted["text"]
    assert extracted["metadata"]["section_count"] == 1
    assert len(processed_paths) == 1
    assert not processed_paths[0].exists()


def test_extract_material_rejects_missing_file(client):
    response = client.post("/api/materials/extract", data={})

    assert response.status_code == 400
    assert response.get_json()["error"]["code"] == "bad_request"


@pytest.mark.parametrize(
    ("filename", "expected_name", "document_kind"),
    [
        ("памятка.docx", "памятка.docx", "docx"),
        ("конспект.pdf", "конспект.pdf", "pdf"),
        ("Конспект по теме.PDF", "Конспект по теме.PDF", "pdf"),
        ("../../урок.docx", "урок.docx", "docx"),
        # Multipart quoted strings escape backslashes on the wire.
        (r"C:\\Users\\student\\конспект.pdf", "конспект.pdf", "pdf"),
    ],
)
def test_extract_material_accepts_unicode_filename_and_removes_path(
    client, filename, expected_name, document_kind, monkeypatch
):
    original_process = service.process_material
    processed_paths = []

    def track_process(path):
        processed_paths.append(Path(path))
        return original_process(path)

    monkeypatch.setattr(service, "process_material", track_process)
    if document_kind == "docx":
        from docx import Document

        document = Document()
        document.add_paragraph("Учебный текст")
        source = BytesIO()
        document.save(source)
        content = source.getvalue()
    else:
        from reportlab.pdfgen import canvas

        source = BytesIO()
        pdf = canvas.Canvas(source)
        pdf.drawString(72, 740, "Learning material")
        pdf.save()
        content = source.getvalue()

    response = client.post(
        "/api/materials/extract",
        data={"file": (BytesIO(content), filename)},
        content_type="multipart/form-data",
    )

    assert response.status_code == 200
    extracted = response.get_json()["extracted"]
    assert extracted["source_document"] == expected_name
    assert extracted["source_format"] == document_kind
    expected_text = "Учебный текст" if document_kind == "docx" else "Learning material"
    assert expected_text in extracted["text"]
    assert len(processed_paths) == 1
    assert processed_paths[0].name.isascii()
    assert processed_paths[0].suffix.lower() == f".{document_kind}"
    assert processed_paths[0].parent.name.startswith("learnloop-upload-")
    assert not processed_paths[0].exists()


def test_extract_material_rejects_empty_filename(client):
    response = client.post(
        "/api/materials/extract",
        data={"file": (BytesIO(b"text"), "")},
        content_type="multipart/form-data",
    )

    assert response.status_code == 400
    assert response.get_json()["error"]["code"] == "bad_request"


def test_extract_material_returns_400_for_unsupported_file(client):
    response = client.post(
        "/api/materials/extract",
        data={"file": (BytesIO(b"content"), "lesson.exe")},
        content_type="multipart/form-data",
    )

    assert response.status_code == 400
    assert response.get_json()["error"]["code"] == "invalid_request"


def test_extract_material_returns_413_when_request_limit_is_exceeded(client):
    # Exceed the configured 20 MiB + multipart-overhead request limit.
    oversized = b"x" * (20 * 1024 * 1024 + 64 * 1024 + 1)
    response = client.post(
        "/api/materials/extract",
        data={"file": (BytesIO(oversized), "large.txt")},
        content_type="multipart/form-data",
    )

    assert response.status_code == 413
    assert response.get_json()["error"]["code"] == "request_entity_too_large"


def test_unexpected_service_error_is_sanitized(client, monkeypatch):
    def fail_listing(_db_path):
        raise service.QuizRetrievalError("sensitive database path /private/db.sqlite")

    monkeypatch.setattr(service, "list_quizzes", fail_listing)
    response = client.get("/api/quizzes")

    assert response.status_code == 500
    body = response.get_json()
    assert body["error"]["code"] == "internal_error"
    assert "private" not in body["error"]["message"]

def test_material_processing_error_does_not_expose_local_path(
    client, monkeypatch
):
    private_path = "/Users/private/project/secret/material.txt"

    def raise_processing_error(_file_path):
        raise service.MaterialProcessingError(
            f"Could not process file: {private_path}"
        )

    monkeypatch.setattr(
        service,
        "process_material",
        raise_processing_error,
    )

    response = client.post(
        "/api/materials/extract",
        data={
            "file": (
                BytesIO(b"sample text"),
                "material.txt",
            )
        },
        content_type="multipart/form-data",
    )

    assert response.status_code == 400

    payload = response.get_json()
    assert payload["error"]["code"] == "invalid_request"
    assert private_path not in payload["error"]["message"]