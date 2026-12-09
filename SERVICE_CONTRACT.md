# Контракт взаимодействия `service.py` с Python-модулями LearnLoop AI

**Статус:** согласован и реализован в `learnloop/service.py`  
**Основание:** фактические интерфейсы модулей из `learnloop/core/` в архиве `learnloop-review.zip`  
**Ограничение текущего этапа:** локальный MVP, один пользовательский контекст; API реализован, frontend остаётся в разработке.

## 1. Принципы

1. `service.py` — оркестратор бизнес-сценариев, а не дубликат Parser, Validator, Storage, Scoring или Analytics.
2. Python-код не вызывает LLM. Результат анализа и генерации викторины поступает в Service от внешнего AI Skill/интеграционного слоя как обычный Python-словарь или путь к JSON-файлу.
3. `quiz.json` — общий переиспользуемый учебный ресурс. Попытки и ответы хранятся отдельно.
4. В текущем MVP не добавляются `student_id`, `teacher_id`, `group_id`, `course_id` или `assignment_id` в существующие записи. Не создаются фиктивные пользователи и не перепривязываются исторические попытки.
5. Service не доверяет `score`, переданному извне: результат всегда рассчитывается `scoring.score_quiz()`.
6. Полный объект теста с `correct_answer` используется только внутри доверенного слоя проверки. Для прохождения студенту должен возвращаться безопасный проекционный объект без правильных ответов и внутренних пояснений, если это предусмотрено сценарием показа.

## 2. Фактические интерфейсы модулей

| Модуль | Функция | Вход | Выход | Основные ошибки / особенности |
|---|---|---|---|---|
| Parser | `extract_document(input_path, output_path=None)` | `str \| Path`; необязательный путь JSON | `dict`: `schema_version`, `source_document`, `source_format`, `text`, `sections`, `metadata` | `DocumentParserError` при отсутствии/неподдерживаемом/слишком большом/нечитаемом файле или отсутствии извлекаемого текста; поддерживаются PDF, DOCX, PPTX, TXT, MD; лимит 20 МБ; OCR нет |
| Validator | `validate_quiz(quiz, schema_path=None)` | `dict`; необязательный путь схемы | `list[str]`, пустой список означает валидность | Ошибки представлены строками; проверяет JSON Schema Draft 2020-12, число вопросов, распределение сложности, уникальность ID и ссылки на темы |
| Validator | `validate_quiz_file(input_path, schema_path=None)` | Путь к JSON и необязательный путь схемы | `list[str]` | Ошибки чтения/JSON возвращаются как сообщения в списке; не бросает ошибку валидации как основной результат |
| Storage | `initialize_database(db_path="data/learnloop.db")` | Путь к SQLite | `None` | Создаёт/инициализирует таблицы; вызывается и внутренними операциями Storage |
| Storage | `save_quiz(quiz, db_path="data/learnloop.db", *, quiz_id=None)` | Словарь теста, путь БД, необязательный ID | `str` — сохранённый ID | `TypeError`, ошибки SQLite; сохраняет JSON без изменения формы; если quiz_id не передан отдельным аргументом, Storage генерирует ID самостоятельно, но не добавляет его в исходный JSON payload |
| Storage | `get_quiz(quiz_id, db_path=...)` | ID теста, путь БД | `dict \| None` | `None`, если тест не найден; возвращает полный исходный JSON, включая `correct_answer` |
| Storage | `list_quizzes(db_path=...)` | Путь БД | `list[dict]` с метаданными | Не возвращает полный payload викторины |
| Storage | `save_attempt(quiz_id, answers, score, total_questions, correct_answers, db_path=..., *, attempt_id=None)` | ID теста, `dict` ответов `{question_id: int \| None}`, рассчитанный процент, число вопросов и правильных ответов | `str` — ID попытки | Ошибки SQLite/FK и некорректных данных; не принимает `student_id`; сохраняет ответы отдельно от теста |
| Storage | `get_attempt(attempt_id, db_path=...)` | ID попытки, путь БД | `dict \| None` | `None`, если не найдена; `answers` возвращается декодированным словарём |
| Storage | `list_attempts(quiz_id, db_path=...)` | ID теста, путь БД | `list[dict]` | Только попытки данного теста; персонального фильтра нет |
| Scoring | `score_quiz(quiz, answers)` | Полный словарь теста и ответы `{question_id: int \| None}` | `dict` с `total_questions`, `answered_questions`, `correct_answers`, `incorrect_answers`, `unanswered_questions`, `score`, `question_results`, `topic_results` | `ValueError` при повторяющихся/некорректных ID вопросов, неизвестных ID ответов или значениях ответа вне `None`/целых 0–3; пропуски считаются неправильными в тематическом знаменателе |
| Analytics | `get_learning_analytics(db_path="data/learnloop.db", *, quiz_id=None)` | Путь БД; необязательный ID теста | Сводный `dict`: `average_score`, `attempts_count`, `score_history`, `topic_performance`, `weakest_topics`, `strongest_topics`, `retake_progress` | Только общая аналитика по всем тестам или одному тесту; нет фильтра по студенту/курсу/группе |

Дополнительные функции Analytics: `get_average_score(db_path, *, quiz_id=None)`, `get_score_history(db_path, *, quiz_id=None)`, `get_topic_performance(db_path, *, quiz_id=None)`, `get_retake_progress(db_path, *, quiz_id=None)`.

## 3. Публичные методы Service

Публичные методы ниже реализованы в `learnloop/service.py`. Ошибки Service стабильны и не зависят от текста исключений низкоуровневых библиотек.

| Метод Service | Предлагаемая сигнатура | Входные данные | Выходные данные | Ошибки Service |
|---|---|---|---|---|
| `process_material` | `process_material(file_path: str \| Path, output_path: str \| Path \| None = None) -> dict` | Путь к учебному документу | Parser payload с текстом и секциями; при необходимости сохраняет `extracted.json` | `MaterialProcessingError` (обёртка `DocumentParserError`); `ConfigurationError` при недоступной конфигурации |
| `validate_quiz` | `validate_quiz(quiz: dict, schema_path: str \| Path \| None = None) -> None` | Объект quiz | `None`, если валиден | `QuizValidationError(errors: list[str])` |
| `save_quiz` | `save_quiz(quiz_source: dict \| str \| Path, db_path: str \| Path = "data/learnloop.db", schema_path: str \| Path \| None = None) -> str` | Словарь или путь к JSON | `quiz_id` сохранённой викторины | `QuizInputError`, `QuizValidationError`, `QuizPersistenceError` |
| `list_quizzes` | `list_quizzes(db_path: str \| Path = "data/learnloop.db") -> list[dict]` | Путь БД | Список метаданных тестов (`quiz_id`, `title`, `source_document`, `schema_version`, `created_at`), новые первыми; без полного payload | `QuizRetrievalError` |
| `get_quiz` | `get_quiz(quiz_id: str, db_path: str \| Path = "data/learnloop.db") -> dict` | ID теста | Полный внутренний объект теста; использовать только внутри доверенного Service | `QuizNotFoundError`, `QuizRetrievalError` |
| `get_quiz_for_learning` | `get_quiz_for_learning(quiz_id: str, db_path: str \| Path = "data/learnloop.db") -> dict` | ID теста | Публичная проекция теста без `correct_answer`; не содержит ключей ответов | `QuizNotFoundError`, `QuizRetrievalError` |
| `submit_attempt` | `submit_attempt(quiz_id: str, answers: dict[str, int \| None], db_path: str \| Path = "data/learnloop.db", *, context: dict \| None = None) -> dict` | ID теста; ответы по ID вопроса; необязательный зарезервированный контекст будущего пользователя | `{attempt_id, result}`; `result` — точный результат `score_quiz` | `QuizNotFoundError`, `AnswerValidationError`, `AttemptPersistenceError` |
| `get_attempt` | `get_attempt(attempt_id: str, db_path: str \| Path = "data/learnloop.db") -> dict` | ID попытки | Запись попытки с декодированными ответами | `AttemptNotFoundError`, `AttemptRetrievalError` |
| `get_quiz_analytics` | `get_quiz_analytics(quiz_id: str, db_path: str \| Path = "data/learnloop.db") -> dict` | ID теста | Аналитика по всем попыткам этого теста | `QuizNotFoundError`, `AnalyticsError` |
| `get_learning_analytics` | `get_learning_analytics(db_path: str \| Path = "data/learnloop.db") -> dict` | Путь БД | Общая аналитика локального MVP | `AnalyticsError` |

### Правила `save_quiz`

1. Если `quiz_source` — путь, Service читает JSON и проверяет, что корень — объект.
2. Если `quiz_id` отсутствует, Service генерирует его до валидации, например `quiz_<uuid>`; идентификатор должен соответствовать шаблону схемы `^quiz_[a-zA-Z0-9_-]+$`.
3. Service вызывает `validate_quiz()` и при ошибках не вызывает Storage.
4. При успехе Service передаёт тот же валидированный словарь в `storage.save_quiz(quiz, db_path, quiz_id=quiz["quiz_id"])`.
5. Возвращает ID, полученный от Storage.

Так устраняется известное расхождение: Storage умеет сгенерировать ID, но не добавляет его в JSON payload, тогда как схема требует `quiz_id` внутри объекта.

### Правила `submit_attempt`

1. Service получает полный quiz через `storage.get_quiz()`.
2. Если тест не найден — возвращает `QuizNotFoundError`.
3. Service рассчитывает результат через `scoring.score_quiz(quiz, answers)`. Переданные клиентом баллы не принимаются.
4. Service сохраняет попытку через `storage.save_attempt()`; передаёт `score`, `total_questions`, `correct_answers` только из результата Scoring.
5. Возвращает `attempt_id` и полный `result` вызывающему слою; API возвращает этот результат после отправки попытки. Формат описан в README.
6. Текущая реализация не записывает `student_id` и не интерпретирует `context` как идентификатор пользователя. Параметр `context` зарезервирован для расширения и пока не влияет на Storage.

## 4. Соответствие ошибок

| Источник | Ошибка низкого уровня | Действие Service |
|---|---|---|
| Parser | `DocumentParserError` | Обернуть в `MaterialProcessingError`, сохранить исходную причину (`raise ... from exc`) |
| Чтение JSON | `OSError`, `json.JSONDecodeError`, неверный тип корня | Выдать `QuizInputError` с безопасным сообщением |
| Validator | Непустой список ошибок | Выдать `QuizValidationError`, сохранив `errors` структурированным списком |
| Storage | `sqlite3.Error`, `OSError`, `TypeError` | Обернуть в ошибку соответствующей операции хранения/чтения |
| Scoring | `ValueError`, `TypeError` | Выдать `AnswerValidationError` при проверке пользовательских ответов; не скрывать дефект валидного quiz как ошибку пользователя |
| Analytics | Ошибка чтения/обработки БД | Выдать `AnalyticsError` |

Не следует возвращать пользователю traceback или SQL-текст исключения. Для локального CLI можно логировать traceback в диагностическом режиме.

## 5. Границы ответственности

| Ответственность | Где находится |
|---|---|
| Извлечение текста из PDF/DOCX/PPTX/TXT/MD | Parser |
| Семантический анализ материала и генерация вопросов | Внешние AI Skills; не реализуются в Python Service |
| Проверка структуры quiz по JSON Schema и межполевых ограничений | Validator |
| Сохранение и чтение quiz/attempt | Storage |
| Расчёт правильности и процентов | Scoring |
| Агрегация истории и результатов | Analytics |
| Оркестрация последовательности и преобразование ошибок | Service |
| HTTP, маршруты и сериализация API | API слой `learnloop/web/`; авторизация остаётся за пределами текущего локального MVP |
| Интерфейс пользователя | Frontend; не входит в текущую реализацию |

## 6. Ограничения и будущая многопользовательская модель

- Текущая Analytics — общая аналитика локальной базы, а не персональная аналитика студента.
- Текущие attempts не имеют `student_id`; исторические записи остаются без владельца.
- В будущем попытка может получить `student_id` и необязательный `assignment_id`, но это потребует отдельной миграции Storage и авторизационного слоя.
- Будущая модель должна отделять общую аналитику quiz от персональной аналитики студента.
- Учитель в будущем сможет получать результаты только своих курсов/групп, студент — только собственные результаты. Проверка прав должна выполняться на серверном уровне, а не только в UI.
- Параметр `context` в Service — точка расширения, не механизм безопасности и не доказательство личности пользователя.

## 7. Критерии приёмки Service

1. Материал поддерживаемого формата проходит через Parser; ошибки Parser преобразуются в согласованную ошибку Service.
2. Валидный quiz принимается, получает `quiz_id` до валидации при его отсутствии и сохраняется.
3. Невалидный quiz не попадает в Storage; ошибки валидации доступны вызывающему коду.
4. Повторное получение quiz возвращает исходный payload.
5. `get_quiz_for_learning()` не раскрывает `correct_answer` ни в одном вопросе.
6. Попытка рассчитывается Scoring, а не клиентским значением; сохраняется и читается обратно.
7. Неизвестный `quiz_id`, неизвестный question ID и недопустимое значение ответа дают предсказуемые ошибки.
8. Analytics отражает сохранённые попытки и явно обозначается как общая аналитика локального MVP.
9. В текущей реализации не создаются фиктивные `student_id` и не меняется схема существующих attempts.
10. Все тесты пяти исходных модулей остаются зелёными; добавлены отдельные интеграционные тесты Service.

**Результат реализации:** `learnloop/service.py`; интеграционные тесты — `tests/test_service.py`. На момент фиксации реализации весь набор тестов проходит: 97 passed.

## 8. Вопросы, которые остаются за пределами этого контракта

- HTTP-коды и формат API-ошибок описаны в README; их совместимость с frontend следует проверить при интеграции.
- Авторизация, роли teacher/student и области доступа — отдельный этап multi-user.
- Транзакционность пары операций `score + save_attempt` — текущий Storage сохраняет попытку одним вызовом; дополнительная бизнес-транзакция пока не нужна.
- Правило округления/представления результата для UI — Scoring уже возвращает процент с точностью до двух знаков; формат отображения определит frontend/API.
- Контракт передачи `analysis.json` между `material-analyzer` и генератором quiz должен быть отдельно согласован с командой Skills. `service.process_material()` вызывает только Parser и возвращает `extracted.json`-payload; он не вызывает AI Skills и не создаёт `analysis.json`. Результат Analysis Skill передаётся генератору теста внешним интеграционным слоем.
