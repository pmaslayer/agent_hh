from __future__ import annotations

from typing import Any

import pytest
from src.agents.artifacts import (
    begin_attachment_collection,
    end_attachment_collection,
    get_current_attachments,
)
from src.agents.hh import (
    HhSearchRequest,
    respond_hh_vacancies_from_file,
    search_hh_vacancies,
)

from tests.agents.hh_helpers import FakePage, make_settings


@pytest.mark.asyncio
async def test_search_hh_vacancies_uses_workflow_defaults() -> None:
    class FakeWorkflow:
        def __init__(self) -> None:
            self.request: HhSearchRequest | None = None

        async def run(self, request: HhSearchRequest) -> str:
            self.request = request
            return "готово"

    workflow = FakeWorkflow()

    result = await search_hh_vacancies(
        "python",
        only_remote=True,
        workflow=workflow,  # type: ignore[arg-type]
    )

    assert result == "готово"
    assert workflow.request == HhSearchRequest(query="python", only_remote=True)


@pytest.mark.asyncio
async def test_search_hh_vacancies_creates_default_workflow_from_settings(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    created: dict[str, Any] = {}

    class FakeBrowserService:
        hh_timeout_ms = 31_000

        def __init__(self, config: Any) -> None:
            created["config"] = config
            self.page = FakePage()

        async def run_with_hh_page(self, callback: Any) -> str:
            return await callback(self.page)

    class FakeRelevanceAnalyzer:
        async def analyze(self, *, query: str, vacancies: list[Any]) -> Any:
            from src.agents.hh.classification.relevance import (
                HhVacancyLlmBatchResult,
                HhVacancyLlmDecision,
            )

            return HhVacancyLlmBatchResult(
                decisions=[
                    HhVacancyLlmDecision(index=index, relevant=False, reason="тест")
                    for index in range(len(vacancies))
                ]
            )

    class FakeTitleAnalyzer:
        async def analyze(self, *, query: str, vacancies: list[Any]) -> Any:
            from src.agents.hh.classification.relevance import (
                HhVacancyTitleLlmBatchResult,
                HhVacancyTitleLlmDecision,
            )

            return HhVacancyTitleLlmBatchResult(
                decisions=[
                    HhVacancyTitleLlmDecision(
                        index=index, status="uncertain", reason="нужно описание"
                    )
                    for index in range(len(vacancies))
                ]
            )

    from src.agents.hh.classification.browser import classify_hh_vacancies_detailed

    async def classify_with_capture(**kwargs: Any) -> Any:
        created["classified_title_analyzer"] = kwargs["title_analyzer"]
        created["title_llm_max_concurrency"] = kwargs["title_llm_max_concurrency"]
        return await classify_hh_vacancies_detailed(**kwargs)

    monkeypatch.setattr("src.agents.hh.search.tool.PlaywrightBrowserService", FakeBrowserService)
    monkeypatch.setattr(
        "src.agents.hh.classification.public.classify_hh_vacancies_detailed", classify_with_capture
    )
    monkeypatch.setattr(
        "src.agents.hh.classification.public.build_enabled_hh_vacancy_analyzers",
        lambda settings: (
            FakeRelevanceAnalyzer(),
            created.setdefault("title_analyzer", FakeTitleAnalyzer()),
        ),
    )

    result = await search_hh_vacancies(
        "python",
        settings=make_settings(
            BROWSER_HEADLESS="true",
            BROWSER_TIMEOUT_MS="31000",
            HH_BROWSER_PROFILE_DIR=".browser/custom-hh",
            HH_VACANCY_LIMIT="1",
            HH_TITLE_LLM_MAX_CONCURRENCY="2",
        ),
    )

    assert result == (
        "Готово: найдено вакансий: 2. Оценено: 2, непрочитанных: 0. "
        "Релевантных: 1, нерелевантных: 1. "
        "Прикреплены два Markdown-отчёта: relevant и irrelevant."
    )
    assert created["config"].headless is True
    assert isinstance(created["title_analyzer"], FakeTitleAnalyzer)
    assert created["classified_title_analyzer"] is created["title_analyzer"]
    assert created["title_llm_max_concurrency"] == 2
    assert created["config"].hh_timeout_ms == 150_000
    assert str(created["config"].hh_profile_dir).endswith(".browser\\custom-hh") or str(
        created["config"].hh_profile_dir
    ).endswith(".browser/custom-hh")


@pytest.mark.asyncio
async def test_search_hh_vacancies_accepts_all_limit() -> None:
    class FakeWorkflow:
        def __init__(self) -> None:
            self.request: HhSearchRequest | None = None

        async def run(self, request: HhSearchRequest) -> str:
            self.request = request
            return "готово"

    workflow = FakeWorkflow()

    result = await search_hh_vacancies(
        "python",
        limit="all",
        workflow=workflow,  # type: ignore[arg-type]
    )

    assert result == "готово"
    assert workflow.request == HhSearchRequest(query="python", limit="all")
    assert workflow.request.limit is None


@pytest.mark.asyncio
async def test_search_hh_vacancies_uses_settings_default_limit_when_omitted() -> None:
    class FakeWorkflow:
        def __init__(self) -> None:
            self.request: HhSearchRequest | None = None

        async def run(self, request: HhSearchRequest) -> str:
            self.request = request
            return "готово"

    workflow = FakeWorkflow()

    await search_hh_vacancies(
        "python",
        workflow=workflow,  # type: ignore[arg-type]
        settings=make_settings(HH_VACANCY_LIMIT="25"),
    )

    assert workflow.request == HhSearchRequest(query="python", limit=25)


@pytest.mark.asyncio
async def test_search_hh_vacancies_passes_published_period() -> None:
    class FakeWorkflow:
        def __init__(self) -> None:
            self.request: HhSearchRequest | None = None

        async def run(self, request: HhSearchRequest) -> str:
            self.request = request
            return "done"

    workflow = FakeWorkflow()

    result = await search_hh_vacancies(
        "python",
        published_period="day",
        workflow=workflow,  # type: ignore[arg-type]
    )

    assert result == "done"
    assert workflow.request == HhSearchRequest(query="python", published_period="day")


@pytest.mark.asyncio
async def test_search_hh_vacancies_saves_markdown_report(tmp_path) -> None:
    class DetailedWorkflow:
        async def run_detailed(self, request: HhSearchRequest) -> Any:
            from src.agents.hh.shared.models import HhSearchResult, HhVacancy

            return HhSearchResult(
                request=request,
                text="Найдено вакансий: 1",
                vacancies=[
                    HhVacancy(
                        title="Python Developer",
                        company="ООО Рога",
                        url="https://hh.ru/vacancy/1",
                    )
                ],
                stop_reason="Достигнут лимит.",
            )

        async def run(self, request: HhSearchRequest) -> str:
            return "Найдено вакансий: 1"

    settings = make_settings(HH_VACANCY_STORAGE_DIR=str(tmp_path / "vacancy"))
    result = await search_hh_vacancies(
        "python разработчик",
        workflow=DetailedWorkflow(),  # type: ignore[arg-type]
        settings=settings,
    )

    files = list((tmp_path / "vacancy").glob("*.md"))
    assert result == (
        "Готово: найдено вакансий: 1. Оценено: 1, непрочитанных: 0. "
        "Релевантных: 1, нерелевантных: 0. "
        "Прикреплены два Markdown-отчёта: relevant и irrelevant."
    )
    assert len(files) == 2
    assert {path.name.rsplit("_", 1)[-1] for path in files} == {"relevant.md", "irrelevant.md"}
    relevant_file = next(path for path in files if path.name.endswith("_relevant.md"))
    assert "python_разработчик" in relevant_file.name
    relevant_text = relevant_file.read_text(encoding="utf-8")
    assert "# HH: python разработчик" in relevant_text
    assert "Запрос для HH: python" in relevant_text
    assert "Python Developer" in relevant_text


@pytest.mark.asyncio
async def test_search_hh_vacancies_reports_manual_stop_and_unread_count(
    tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from src.agents.hh.classification.relevance import HhClassificationResult, HhVacancyRelevance
    from src.agents.hh.shared.models import HhSearchResult, HhVacancy

    vacancies = [
        HhVacancy(title="Python Engineer", url=f"https://hh.ru/vacancy/{index}")
        for index in range(1, 4)
    ]

    class DetailedWorkflow:
        async def run_detailed(self, request: HhSearchRequest) -> HhSearchResult:
            return HhSearchResult(request=request, text="Найдено вакансий: 3", vacancies=vacancies)

    async def classify(**kwargs: Any) -> HhClassificationResult:
        return HhClassificationResult(
            decisions=[
                HhVacancyRelevance(
                    vacancy=vacancies[0],
                    relevant=True,
                    reason="подходит",
                    method="llm",
                    decision_stage="title",
                )
            ],
            unread_count=2,
            stop_reason="HH просит пройти ручную проверку",
        )

    monkeypatch.setattr("src.agents.hh.search.tool.classify_vacancies", classify)
    result = await search_hh_vacancies(
        "Python developer",
        workflow=DetailedWorkflow(),  # type: ignore[arg-type]
        settings=make_settings(HH_VACANCY_STORAGE_DIR=str(tmp_path)),
    )

    assert "найдено вакансий: 3" in result
    assert "Оценено: 1, непрочитанных: 2" in result
    assert "HH просит пройти ручную проверку" in result
    for path in tmp_path.glob("*.md"):
        report = path.read_text(encoding="utf-8")
        assert "Оценено вакансий: 1" in report
        assert "Осталось непрочитанных: 2" in report
        assert vacancies[1].url not in report


@pytest.mark.asyncio
async def test_search_hh_vacancies_attaches_only_two_filtered_reports(tmp_path) -> None:
    class DetailedWorkflow:
        async def run_detailed(self, request: HhSearchRequest) -> Any:
            from src.agents.hh.shared.models import HhSearchResult, HhVacancy

            return HhSearchResult(
                request=request,
                text="Найдено вакансий: 1",
                vacancies=[HhVacancy(title="Python Developer", url="https://hh.ru/vacancy/1")],
            )

    token = begin_attachment_collection()
    try:
        result = await search_hh_vacancies(
            "Python developer",
            workflow=DetailedWorkflow(),  # type: ignore[arg-type]
            settings=make_settings(HH_VACANCY_STORAGE_DIR=str(tmp_path / "vacancy")),
        )
        attachments = get_current_attachments()
    finally:
        end_attachment_collection(token)

    assert "Релевантных: 1, нерелевантных: 0" in result
    assert {attachment.path.suffix for attachment in attachments} == {".md"}
    assert {attachment.path.name.rsplit("_", 1)[-1] for attachment in attachments} == {
        "relevant.md",
        "irrelevant.md",
    }
    assert not any(attachment.path.name.endswith("developer.md") for attachment in attachments)


@pytest.mark.asyncio
async def test_search_hh_vacancies_does_not_save_empty_report(tmp_path) -> None:
    class EmptyWorkflow:
        async def run_detailed(self, request: HhSearchRequest) -> Any:
            from src.agents.hh.shared.models import HhSearchResult

            return HhSearchResult(
                request=request,
                text="Вакансии на HH.ru не найдены.",
                vacancies=[],
            )

        async def run(self, request: HhSearchRequest) -> str:
            return "Вакансии на HH.ru не найдены."

    settings = make_settings(HH_VACANCY_STORAGE_DIR=str(tmp_path / "vacancy"))

    result = await search_hh_vacancies(
        "python",
        workflow=EmptyWorkflow(),  # type: ignore[arg-type]
        settings=settings,
    )

    assert result == "Вакансии на HH.ru не найдены."
    assert not (tmp_path / "vacancy").exists()


@pytest.mark.asyncio
async def test_search_hh_vacancies_logs_storage_error(
    tmp_path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    class DetailedWorkflow:
        async def run_detailed(self, request: HhSearchRequest) -> Any:
            from src.agents.hh.shared.models import HhSearchResult, HhVacancy

            return HhSearchResult(
                request=request,
                text="Найдено вакансий: 1",
                vacancies=[HhVacancy(title="Python", url="https://hh.ru/vacancy/1")],
            )

        async def run(self, request: HhSearchRequest) -> str:
            return "Найдено вакансий: 1"

    blocking_file = tmp_path / "vacancy"
    blocking_file.write_text("not a directory", encoding="utf-8")
    settings = make_settings(HH_VACANCY_STORAGE_DIR=str(blocking_file))

    with caplog.at_level("ERROR", logger="src.agents.hh.tool"):
        result = await search_hh_vacancies(
            "python",
            workflow=DetailedWorkflow(),  # type: ignore[arg-type]
            settings=settings,
        )

    assert result == "Найдено вакансий: 1"
    assert "Не удалось сохранить Markdown-отчёт HH-вакансий" in caplog.text


@pytest.mark.asyncio
async def test_respond_hh_vacancies_from_file_finds_report_name_in_storage(tmp_path) -> None:
    class FakeWorkflow:
        def __init__(self) -> None:
            self.report_path: str | None = None

        async def run(self, report_path: str) -> str:
            self.report_path = report_path
            return "done"

    storage_dir = tmp_path / "vacancy"
    storage_dir.mkdir()
    report = storage_dir / "2026.07.18_00-18_python_developer.md"
    report.write_text("- URL: https://hh.ru/vacancy/1", encoding="utf-8")
    workflow = FakeWorkflow()

    result = await respond_hh_vacancies_from_file(
        report.name,
        workflow=workflow,  # type: ignore[arg-type]
        settings=make_settings(HH_VACANCY_STORAGE_DIR=str(storage_dir)),
    )

    assert result == "done"
    assert workflow.report_path == str(report)


@pytest.mark.asyncio
async def test_respond_hh_vacancies_from_file_adds_md_for_storage_name(tmp_path) -> None:
    class FakeWorkflow:
        def __init__(self) -> None:
            self.report_path: str | None = None

        async def run(self, report_path: str) -> str:
            self.report_path = report_path
            return "done"

    storage_dir = tmp_path / "vacancy"
    storage_dir.mkdir()
    report = storage_dir / "report.md"
    report.write_text("- URL: https://hh.ru/vacancy/1", encoding="utf-8")
    workflow = FakeWorkflow()

    result = await respond_hh_vacancies_from_file(
        "report",
        workflow=workflow,  # type: ignore[arg-type]
        settings=make_settings(HH_VACANCY_STORAGE_DIR=str(storage_dir)),
    )

    assert result == "done"
    assert workflow.report_path == str(report)


@pytest.mark.asyncio
async def test_respond_hh_vacancies_from_file_reports_checked_paths(tmp_path) -> None:
    class FakeWorkflow:
        async def run(self, report_path: str) -> str:
            return "should not run"

    storage_dir = tmp_path / "vacancy"

    result = await respond_hh_vacancies_from_file(
        "missing",
        workflow=FakeWorkflow(),  # type: ignore[arg-type]
        settings=make_settings(HH_VACANCY_STORAGE_DIR=str(storage_dir)),
    )

    assert "Markdown-отчёт HH не найден" in result
    assert "missing" in result
    assert "missing.md" in result
    assert str(storage_dir / "missing") in result
    assert str(storage_dir / "missing.md") in result
