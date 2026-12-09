"""HTTP contract and persistence tests for the local API."""
import pytest

from learnloop import service
from learnloop.web.app import create_app


@pytest.fixture
def setup_api(tmp_path):
    db = tmp_path / "api.db"
    quiz = {
        "schema_version": "1.1", "quiz_id": "quiz_api", "title": "Test",
        "description": "API sample", "source_document": "source.txt",
        "settings": {"question_count": 3, "difficulty_distribution": {"easy": 1, "medium": 1, "hard": 1}},
        "topics": [{"topic_id": "topic_one", "name": "Topic"}],
        "questions": [
            {"id": f"q{i}", "topic_id": "topic_one", "difficulty": level,
             "type": "single_choice", "question": f"Question {i}?", "options": ["A", "B", "C", "D"],
             "correct_answer": 1, "explanation": "Secret explanation", "source_excerpt": "Secret excerpt"}
            for i, level in enumerate(("easy", "medium", "hard"))
        ],
    }
    service.save_quiz(quiz, db)
    return create_app({"TESTING": True, "DATABASE": str(db)}).test_client(), db


def test_quiz_list_and_safe_projection(setup_api):
    client, _ = setup_api
    result = client.get("/api/quizzes")
    assert result.status_code == 200
    assert result.json["quizzes"][0]["quiz_id"] == "quiz_api"
    assert "correct_answer" not in result.get_data(as_text=True)
    result = client.get("/api/quizzes/quiz_api")
    assert result.status_code == 200
    assert len(result.json["questions"]) == 3
    for question in result.json["questions"]:
        assert not {"correct_answer", "source_excerpt", "explanation"} & question.keys()


def test_submit_retrieve_and_analytics(setup_api):
    client, db = setup_api
    response = client.post("/api/quizzes/quiz_api/attempts", json={"answers": {"q0": 1, "q1": 0}})
    assert response.status_code == 201
    assert response.json["result"]["score"] == 33.33
    assert response.json["result"]["correct_answers"] == 1
    attempt_id = response.json["attempt_id"]
    assert response.headers["Location"] == f"/api/attempts/{attempt_id}"
    persisted = client.get(response.headers["Location"])
    assert persisted.status_code == 200
    assert persisted.json["answers"] == {"q0": 1, "q1": 0}
    assert persisted.json["score"] == 33.33
    assert service.get_attempt(attempt_id, db)["score"] == 33.33
    for url in ("/api/analytics", "/api/analytics?quiz_id=quiz_api"):
        analytics = client.get(url)
        assert analytics.status_code == 200
        assert analytics.json["attempts_count"] == 1
        assert analytics.json["topic_performance"][0]["score"] == 33.33


@pytest.mark.parametrize("answers", [{"unknown": 1}, {"q0": 4}, {"q0": -1}, {"q0": True}, {"q0": "1"}, {"q0": 1.5}])
def test_rejects_invalid_answers(setup_api, answers):
    client, _ = setup_api
    response = client.post("/api/quizzes/quiz_api/attempts", json={"answers": answers})
    assert response.status_code == 400
    assert response.json["error"]["code"] == "invalid_request"
    assert client.get("/api/analytics").json["attempts_count"] == 0


@pytest.mark.parametrize("body", [[], {}, {"answers": []}, {"answers": {}, "score": 100}])
def test_rejects_invalid_payload_shape(setup_api, body):
    response = setup_api[0].post("/api/quizzes/quiz_api/attempts", json=body)
    assert response.status_code == 400
    assert "error" in response.json


def test_json_content_type_and_syntax(setup_api):
    client, _ = setup_api
    assert client.post("/api/quizzes/quiz_api/attempts", data="{}").status_code == 400
    assert client.post("/api/quizzes/quiz_api/attempts", data="{", content_type="application/json").status_code == 400
    response = client.post("/api/quizzes")
    assert response.status_code == 405
    assert "GET" in response.headers["Allow"]
    assert response.is_json


def test_missing_resources_and_invalid_analytics_filter(setup_api):
    client, _ = setup_api
    for url in ("/api/quizzes/missing", "/api/attempts/missing", "/api/analytics?quiz_id=missing"):
        response = client.get(url)
        assert response.status_code == 404
        assert response.json["error"]["code"] == "not_found"
    assert client.post("/api/quizzes/missing/attempts", json={"answers": {}}).status_code == 404
    for url in ("/api/analytics?quiz_id=", "/api/analytics?quiz_id=a&quiz_id=b"):
        assert client.get(url).status_code == 400


def test_storage_failure_is_json_without_internal_details(setup_api, monkeypatch):
    client, _ = setup_api
    def fail(_db):
        raise service.QuizRetrievalError("database details")
    monkeypatch.setattr(service, "list_quizzes", fail)
    response = client.get("/api/quizzes")
    assert response.status_code == 500
    assert response.json["error"]["code"] == "internal_error"
    assert "database details" not in response.get_data(as_text=True)
