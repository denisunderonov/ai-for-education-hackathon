# LearnLoop AI — frontend integration

Frontend implementation is located in `learnloop/web/static/` and is served by the existing Flask application at `/`. No backend Python files, routes, Service methods, Core modules, database schema, or JSON schemas were changed.

## Implemented API mapping

| UI action | Existing endpoint | Frontend behavior |
|---|---|---|
| Load saved tests | `GET /api/quizzes` | Shows metadata returned by Service; no local JSON-file lookup |
| Open a test | `GET /api/quizzes/{quiz_id}` | Uses the learner-safe quiz projection; expects only the fields exposed by that endpoint |
| Submit answers | `POST /api/quizzes/{quiz_id}/attempts` | Sends `{ "answers": { question_id: option_index_or_null } }`; never sends a score or answer key |
| Show result and review | Response from submit endpoint | Uses server-calculated score and `question_results`; correct options and explanations are read only after submission |
| Load progress | `GET /api/analytics` | Displays aggregate statistics, topic performance, score history, and retake progress |
| Extract material | `POST /api/materials/extract` | Uploads one file in multipart field `file`; displays Parser output only |

## Security and contract decisions

- No `/api/quiz/<name>` endpoint or `quizes/` folder is used. Quiz IDs are URL-encoded and resolved by the existing API/Service.
- The browser does not calculate correctness. The Python Scoring/Core and Service own scoring and persistence.
- Before submission the browser only has the learner-safe payload. It does not attempt to read `correct_answer`, `explanation`, or `source_excerpt`.
- Dynamic question, option, result, and extracted-document text is inserted with DOM `textContent`/text nodes, not `innerHTML`.
- The UI does not require root-level `difficulty` or `time_limit_minutes`. Difficulty is shown per question and the header summarizes `settings.difficulty_distribution` when present.
- The extraction API is accurately described: it runs Parser only. It does not invoke AI Skills, create a quiz, or save a quiz.
- Analytics are labelled as aggregate local-MVP analytics, not personal/student analytics.

## Run

From the project root, install `requirements.txt` in the active environment and start the existing application using the project's documented command (for example `python run.py`). Open `http://127.0.0.1:5000/`.

The frontend expects the existing Flask app and API to be running together. It does not add a separate Flask app or route layer.
