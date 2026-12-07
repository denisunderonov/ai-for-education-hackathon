def calculate_distribution(question_count: int) -> dict:
    if not 3 <= question_count <= 100:
        raise ValueError("Question count must be between 3 and 100")

    weights = {
        "easy": 0.30,
        "medium": 0.50,
        "hard": 0.20,
    }

    raw = {
        key: question_count * weight
        for key, weight in weights.items()
    }

    result = {
        key: int(value)
        for key, value in raw.items()
    }

    remainder = question_count - sum(result.values())

    priority = {"medium": 0, "easy": 1, "hard": 2}

    order = sorted(
        raw,
        key=lambda key: (
            -(raw[key] - result[key]),
            priority[key]
        )
    )

    for key in order[:remainder]:
        result[key] += 1

    return result