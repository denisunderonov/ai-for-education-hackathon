# LearnLoop AI — HTTP API contract

**Status:** initial local MVP contract  
**Base path:** `/api`  
**Content type:** JSON, except document upload (`multipart/form-data`)  
**Scope:** local single-user MVP; no authentication, users, roles, courses, or assignments.

## 1. General rules

- HTTP routes call `learnloop.service`; they do not call Core modules directly.
- The client never submits a score or a correct-answer key. Scoring is performed server-side.
- Before a quiz is submitted, `GET /quizzes/{quiz_id}` returns a learner-safe projection without `correct_answer`, `explanation`, or `source_excerpt`.
- After submission, the result may include correctness, the correct option index, and the explanation so the learner can review the attempt.
- Uploaded source files are temporary. The extraction endpoint returns the Parser payload and removes the temporary file after processing.
- `source_document` contains the uploaded filename, including Unicode characters, without directory components. The temporary file uses an internal name.
- The extraction endpoint does not invoke AI Skills, create `analysis.json`, generate a quiz, or save a quiz. AI Skills remain an external orchestration step. Reviewed `quiz.json` files are currently imported through `learnloop.skill_pipeline import-quiz`.
- All database operations use the path configured as `DATABASE` in the Flask app.

## 2. Endpoints

### 2.1. Extract a learning material

`POST /api/materials/extract`

Request: `multipart/form-data` with one file field named `file`.

Supported extensions: `.pdf`, `.docx`, `.pptx`, `.txt`, `.md`, `.markdown`. Maximum file size: 20 MiB. The multipart request limit allows a small amount of overhead. OCR is not included; image-only or scanned documents without extractable text are rejected by Parser.

Success (`200`):

```json
{
  "extracted": {
    "schema_version": "1.1",
    "source_document": "lesson.pdf",
    "source_format": "pdf",
    "text": "Extracted text...",
    "sections": [],
    "metadata": {
      "character_count": 14,
      "section_count": 1
    }
  }
}
```

The example's text and metadata are illustrative; the actual response contains the Parser output. The original upload is not retained by this endpoint.

Errors: `400` for a missing/invalid upload or a Parser rejection; `413` when the request exceeds the configured request limit.

### 2.2. List quizzes

`GET /api/quizzes`

Success (`200`):

```json
{
  "quizzes": [
    {
      "quiz_id": "quiz_example",
      "title": "Example quiz",
      "source_document": "lesson.pdf",
      "schema_version": "1.1",
      "created_at": "<database timestamp>"
    }
  ]
}
```

The list contains metadata only, newest first. It does not include full question payloads or answer keys.

### 2.3. Get a quiz for learning

`GET /api/quizzes/{quiz_id}`

Success (`200`): the quiz JSON object, preserving its root structure, topics, settings, and question fields except `correct_answer`, `explanation`, and `source_excerpt`, which are removed from every question.

Errors: `404` if the quiz does not exist.

### 2.4. Submit an attempt

`POST /api/quizzes/{quiz_id}/attempts`

Request (`application/json`):

```json
{
  "answers": {
    "q001": 0,
    "q002": 2,
    "q003": null
  }
}
```

`answers` maps question IDs to selected option indexes (`0`–`3`) or `null` for unanswered questions. Omitted question IDs are also treated as unanswered. The request object must contain only the `answers` property.

Success (`201`):

```json
{
  "attempt_id": "<generated attempt ID>",
  "result": {
    "total_questions": 3,
    "answered_questions": 2,
    "correct_answers": 1,
    "incorrect_answers": 1,
    "unanswered_questions": 1,
    "score": 33.33,
    "question_results": [],
    "topic_results": []
  }
}
```

`question_results` and `topic_results` contain the detailed result produced by Scoring. Per-question results include correctness and post-submission feedback fields. The response includes a `Location` header pointing to `/api/attempts/{attempt_id}`.

Errors: `400` for an invalid request shape or invalid answers; `404` if the quiz does not exist.

### 2.5. Get a saved attempt

`GET /api/attempts/{attempt_id}`

Success (`200`): the stored attempt object, including its quiz ID, submitted answers, score, question totals, and completion timestamp.

Errors: `404` if the attempt does not exist.

### 2.6. Get analytics

`GET /api/analytics`

Returns aggregate analytics across the local MVP database.

`GET /api/analytics?quiz_id={quiz_id}`

Returns aggregate analytics for one quiz. Only one non-empty `quiz_id` parameter is accepted.

Success (`200`): Analytics payload with `average_score`, `attempts_count`, `score_history`, `topic_performance`, `weakest_topics`, `strongest_topics`, and `retake_progress`.

Errors: `400` for repeated or empty `quiz_id`; `404` if the requested quiz does not exist.

## 3. Error response

All HTTP errors use this shape:

```json
{
  "error": {
    "code": "invalid_request",
    "message": "A human-readable explanation."
  }
}
```

Current mapping:

| HTTP status | Error code | Meaning |
|---|---|---|
| 400 | `bad_request` or `invalid_request` | Malformed HTTP input, invalid answers, rejected material, or invalid quiz input |
| 404 | `not_found` | Quiz or attempt does not exist |
| 413 | `request_entity_too_large` | Upload request exceeds the configured request limit |
| 500 | `internal_error` | Unexpected service, storage, analytics, or application failure |

Internal tracebacks and database details are not returned to the client.

## 4. Explicitly out of scope

- Authentication and authorization.
- Student, teacher, group, course, and assignment entities.
- Personal analytics or student-specific filtering.
- Calling AI Skills from the Flask process.
- Upload persistence or a materials library.
- HTTP quiz creation/import; the current reviewed-quiz handoff is the `skill_pipeline import-quiz` command.
- OCR for scanned/image-only documents.
