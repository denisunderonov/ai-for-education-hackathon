"""HTTP endpoints; business rules and persistence live in the service."""
from flask import Blueprint, current_app, jsonify, request
from werkzeug.exceptions import BadRequest

from learnloop import service

api = Blueprint("api", __name__)


def database():
    return current_app.config["DATABASE"]


@api.get("/quizzes")
def list_quizzes():
    return jsonify({"quizzes": service.list_quizzes(database())})


@api.get("/quizzes/<quiz_id>")
def get_quiz(quiz_id):
    return jsonify(service.get_quiz_for_learning(quiz_id, database()))


@api.post("/quizzes/<quiz_id>/attempts")
def submit_attempt(quiz_id):
    payload = request.get_json()
    if not isinstance(payload, dict) or set(payload) != {"answers"}:
        raise BadRequest("Expected a JSON object containing only 'answers'.")
    if not isinstance(payload["answers"], dict):
        raise BadRequest("'answers' must be an object mapping question IDs to answer indices or null.")
    result = service.submit_attempt(quiz_id, payload["answers"], database())
    return jsonify(result), 201, {"Location": f"/api/attempts/{result['attempt_id']}"}


@api.get("/attempts/<attempt_id>")
def get_attempt(attempt_id):
    return jsonify(service.get_attempt(attempt_id, database()))


@api.get("/analytics")
def analytics():
    quiz_ids = request.args.getlist("quiz_id")
    if len(quiz_ids) > 1 or (quiz_ids and not quiz_ids[0].strip()):
        raise BadRequest("Provide at most one non-empty quiz_id.")
    if quiz_ids:
        return jsonify(service.get_quiz_analytics(quiz_ids[0], database()))
    return jsonify(service.get_learning_analytics(database()))
