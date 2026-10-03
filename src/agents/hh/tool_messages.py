from __future__ import annotations


def format_markdown_attachment_reply(
    vacancy_count: int,
    *,
    relevant_count: int,
    irrelevant_count: int,
    unread_count: int = 0,
    stop_reason: str | None = None,
) -> str:
    message = (
        "\u0413\u043e\u0442\u043e\u0432\u043e: "
        "\u043d\u0430\u0439\u0434\u0435\u043d\u043e "
        "\u0432\u0430\u043a\u0430\u043d\u0441\u0438\u0439: "
        f"{vacancy_count}. "
        f"Оценено: {relevant_count + irrelevant_count}, "
        f"непрочитанных: {unread_count}. "
        "\u0420\u0435\u043b\u0435\u0432\u0430\u043d\u0442\u043d\u044b\u0445: "
        f"{relevant_count}, "
        "\u043d\u0435\u0440\u0435\u043b\u0435\u0432\u0430\u043d\u0442\u043d\u044b\u0445: "
        f"{irrelevant_count}. "
        "\u041f\u0440\u0438\u043a\u0440\u0435\u043f\u043b\u0435\u043d\u044b \u0434\u0432\u0430 "
        "Markdown-\u043e\u0442\u0447\u0451\u0442\u0430: "
        "relevant \u0438 irrelevant."
    )
    if stop_reason is not None:
        message += f" Причина остановки оценки: {stop_reason}"
    return message
