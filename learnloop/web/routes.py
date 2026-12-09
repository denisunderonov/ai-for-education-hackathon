"""HTTP endpoints; business rules and persistence live in the service."""
import re
from pathlib import Path
from tempfile import TemporaryDirectory

from flask import Blueprint, current_app, jsonify, request
from werkzeug.exceptions import BadRequest

from learnloop import service

api = Blueprint("api", __name__)


def database():
    return current_app.config["DATABASE"]


@api.get("/quizzes")
def list_quizzes():
    return jsonify({"quizzes": service.list_quizzes(database())})


@api.post("/materials/extract")
def extract_material():
    """Accept one document and return the Parser's extracted.json payload."""
    uploaded = request.files.get("file")
    if uploaded is None:
        raise BadRequest("Expected one uploaded document in the 'file' field.")
    if not uploaded.filename:
        raise BadRequest("The uploaded file must have a filename.")

    # Client-supplied names are metadata only; never use them as a local path.
    original_name = uploaded.filename.replace("\\", "/").rsplit("/", 1)[-1]
    suffix = Path(original_name).suffix
    if (
        not original_name
        or any(ord(char) < 32 or ord(char) == 127 for char in original_name)
        or not re.fullmatch(r"\.[A-Za-z0-9]{1,16}", suffix)
    ):
        raise BadRequest("The uploaded file must have a supported file extension.")

    # The temporary directory is removed after extraction. The source document
    # is not persisted; AI Skills receive the returned JSON in the next layer.
    with TemporaryDirectory(prefix="learnloop-upload-") as temp_dir:
        file_path = Path(temp_dir) / f"material{suffix}"
        uploaded.save(file_path)
        extracted = service.process_material(file_path)
        extracted["source_document"] = original_name

    return jsonify({"extracted": extracted}), 200


@api.get("/quizzes/<quiz_id>")
def get_quiz(quiz_id):
    return jsonify(service.get_quiz_for_learning(quiz_id, database()))


@api.post("/quizzes/<quiz_id>/attempts")
def submit_attempt(quiz_id):
    # Treat missing/wrong Content-Type and malformed JSON as a contract-level
    # 400 rather than Flask's default 415 for non-JSON media types.
    payload = request.get_json(silent=True)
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
