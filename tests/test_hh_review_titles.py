from __future__ import annotations

from scripts.hh_review_titles import build_review_document


def test_review_skips_all_script_rejections_and_keeps_undecided_titles() -> None:
    irrelevant_report = """\
### 1. Продавец-кассир (новый адрес)
### 2. SMM-специалист (БАДы, wellness, beauty)
### 3. Новая должность
### 4. новая должность
"""
    relevant_report = """\
### 1. AI разработчик
### 2. Новая должность
"""

    document = build_review_document(
        irrelevant_report=irrelevant_report,
        relevant_report=relevant_report,
        query="AI разработчик",
    )

    assert "Всего записей: 6. Уже отклонено скриптом: 2." in document
    assert "Осталось записей: 4; уникальных названий: 2." in document
    assert "Продавец-кассир" not in document
    assert "SMM-специалист" not in document
    assert "- [ ] Новая должность — нерелевантно: 2; релевантно: 1" in document
    assert "- [ ] AI разработчик — 1" in document


def test_review_skips_titles_already_seen_in_previous_checklist() -> None:
    document = build_review_document(
        irrelevant_report="### 1. Новая должность\n### 2. Другая должность\n",
        relevant_report="### 1. новая должность\n",
        query="AI разработчик",
        reviewed_documents=("- [ ] Новая должность — 1\n",),
    )

    assert "Ранее просмотрено: 2." in document
    assert "Осталось записей: 1; уникальных названий: 1." in document
    assert "Новая должность —" not in document
    assert "- [ ] Другая должность — 1" in document
