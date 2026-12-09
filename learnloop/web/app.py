"""Flask application factory for the local LearnLoop application."""
from pathlib import Path

from flask import Flask, jsonify, send_from_directory
from werkzeug.exceptions import HTTPException

from learnloop import service
from learnloop.core import storage
from learnloop.web.routes import api


STATIC_DIR = Path(__file__).resolve().parent / "static"


def create_app(config: dict | None = None) -> Flask:
    """Create the web app, initialize its configured database and routes."""
    app = Flask(
        __name__,
        static_folder=str(STATIC_DIR),
        static_url_path="/static",
    )
    app.config.from_mapping(
        DATABASE=str(service.DEFAULT_DB_PATH),
        MAX_CONTENT_LENGTH=20 * 1024 * 1024 + 64 * 1024,
    )
    if config is not None:
        app.config.update(config)

    # Initialize exactly the database configured for this app instance. The
    # storage initializer is idempotent and creates missing parent folders.
    storage.initialize_database(app.config["DATABASE"])

    app.register_blueprint(api, url_prefix="/api")

    @app.get("/")
    def frontend_index():
        return send_from_directory(STATIC_DIR, "index.html")


    @app.errorhandler(service.ServiceError)
    def handle_service_error(error):
        if isinstance(
            error,
            (service.QuizNotFoundError, service.AttemptNotFoundError),
        ):
            return jsonify(
                error={"code": "not_found", "message": str(error)}
            ), 404

        if isinstance(error, service.AnswerValidationError):
            message = str(error)
        elif isinstance(error, service.QuizInputError):
            message = "Unable to read quiz input."
        elif isinstance(error, service.QuizValidationError):
            message = "Quiz validation failed."
        elif isinstance(error, service.MaterialProcessingError):
            message = "Unable to process uploaded material."
        else:
            app.logger.error("Service error: %s", error, exc_info=error)
            return jsonify(
                error={
                    "code": "internal_error",
                    "message": "The request could not be completed.",
                }
            ), 500

        return jsonify(
            error={"code": "invalid_request", "message": message}
        ), 400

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
        app.logger.exception("Unhandled application error")
        return jsonify(error={
            "code": "internal_error",
            "message": "The request could not be completed.",
        }), 500

    return app
