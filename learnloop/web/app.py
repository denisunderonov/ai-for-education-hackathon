"""Flask application factory for the local LearnLoop API."""
from flask import Flask, jsonify
from werkzeug.exceptions import HTTPException

from learnloop import service
from learnloop.web.routes import api


def create_app(config: dict | None = None) -> Flask:
    app = Flask(__name__, static_folder=None)
    app.config.from_mapping(
        DATABASE=str(service.DEFAULT_DB_PATH),
        # Allow small multipart overhead; Parser enforces the 20 MiB file limit.
        MAX_CONTENT_LENGTH=20 * 1024 * 1024 + 64 * 1024,
    )
    if config is not None:
        app.config.update(config)
    app.register_blueprint(api, url_prefix="/api")

    @app.errorhandler(service.ServiceError)
    def handle_service_error(error):
        if isinstance(error, (service.QuizNotFoundError, service.AttemptNotFoundError)):
            return jsonify(error={"code": "not_found", "message": str(error)}), 404
        if isinstance(error, (service.AnswerValidationError, service.QuizInputError,
                              service.QuizValidationError, service.MaterialProcessingError)):
            return jsonify(error={"code": "invalid_request", "message": str(error)}), 400
        app.logger.error("Service error: %s", error, exc_info=error)
        return jsonify(error={"code": "internal_error", "message": "The request could not be completed."}), 500

    @app.errorhandler(HTTPException)
    def handle_http_error(error):
        response = error.get_response()
        response.set_data(app.json.dumps({"error": {
            "code": error.name.lower().replace(" ", "_"),
            "message": error.description,
        }}))
        response.content_type = "application/json"
        return response

    @app.errorhandler(Exception)
    def handle_unexpected_error(error):
        app.logger.exception("Unhandled API error")
        return jsonify(error={"code": "internal_error", "message": "The request could not be completed."}), 500

    return app