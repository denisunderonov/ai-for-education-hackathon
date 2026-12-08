from flask import Flask, render_template, jsonify
import json
import os


def add_routes(app: Flask):
    @app.route("/quiz/<name>")
    def quiz_page(name):
        return render_template("quiz.html")

    @app.route("/api/quiz/<name>", methods=["GET"])
    def get_quiz(name):
        try:
            quiz_path = os.path.join(
                os.path.dirname(__file__), "quizes", f"{name}.json"
            )
            with open(quiz_path, "r", encoding="utf-8") as f:
                quiz_data = json.load(f)
            return jsonify(quiz_data)
        except (FileNotFoundError, json.JSONDecodeError) as e:
            return jsonify({"error": f"Failed to load quiz: {str(e)}"}), 404
        except Exception as e:
            return jsonify({"error": str(e)}), 500
