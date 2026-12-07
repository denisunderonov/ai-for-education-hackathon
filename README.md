# Хакатон «Искусственный интеллект для образования»

LearnLoop AI — локально запускаемый инструмент, который превращает учебный документ в интерактивный тест, позволяет пройти его, получить аналитику по результатам и повторить вопросы по слабым темам.


## Python application service

Application-level orchestration is implemented in `learnloop/service.py`. It coordinates document extraction, quiz validation and persistence, answer scoring, attempt persistence, and aggregate analytics. It does not call an LLM, AI Skill, HTTP API, or frontend. AI Skill outputs are passed into the service by an external integration layer.

Run tests from the repository root:

```bash
PYTHONPATH="$PWD" python -m pytest -q
```
