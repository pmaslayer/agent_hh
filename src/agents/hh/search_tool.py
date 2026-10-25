# ruff: noqa: E501
from __future__ import annotations

import logging

from src.agents.artifacts import add_attachment
from src.agents.hh.models import (
    HhBrowserRunner,
    HhCollectionPolicy,
    HhSearchRequest,
    HhSearchResult,
    HhWorkflow,
)
from src.agents.hh.policy import collection_policy_from_settings
from src.agents.hh.query import normalize_hh_search_query
from src.agents.hh.relevance_browser import classify_hh_vacancies_detailed
from src.agents.hh.relevance_llm import build_enabled_hh_vacancy_analyzers
from src.agents.hh.search_workflow import HhSearchWorkflow
from src.agents.hh.storage import HhVacancyReportStorage
from src.agents.hh.tool_messages import format_markdown_attachment_reply
from src.browser import BrowserRuntimeConfig, PlaywrightBrowserService
from src.config import Settings

logger = logging.getLogger("src.agents.hh.tool")


async def search_hh_vacancies(
    query: str,
    area: str | None = None,
    only_remote: bool | None = None,
    experience: str | None = None,
    published_period: str | int | None = None,
    limit: int | str | None = None,
    *,
    workflow: HhWorkflow | None = None,
    settings: Settings | None = None,
) -> str:
    """Найти вакансии на hh.ru и прикрепить два отчёта по релевантности названий."""
    original_query = query.strip()
    request_limit = settings.hh_vacancy_limit if limit is None and settings is not None else limit
    request = HhSearchRequest(
        query=normalize_hh_search_query(query),
        area=area,
        only_remote=only_remote,
        experience=experience,
        published_period=published_period,
        limit=request_limit,
    )
    browser_runner: HhBrowserRunner | None = None
    if workflow is None:
        if settings is None:
            raise RuntimeError(
                "\u0414\u043b\u044f \u0437\u0430\u043f\u0443\u0441\u043a\u0430 HH workflow \u043d\u0443\u0436\u043d\u044b \u043d\u0430\u0441\u0442\u0440\u043e\u0439\u043a\u0438 \u043f\u0440\u0438\u043b\u043e\u0436\u0435\u043d\u0438\u044f."
            )
        browser_service = PlaywrightBrowserService(BrowserRuntimeConfig.from_settings(settings))
        browser_runner = browser_service
        workflow = HhSearchWorkflow(
            vacancy_limit=settings.hh_vacancy_limit,
            browser_runner=browser_service,
            parse_debug_enabled=settings.hh_parse_debug_enabled,
            parse_debug_dir=settings.hh_parse_debug_path,
            collection_policy=collection_policy_from_settings(settings),
        )
    else:
        browser_runner = getattr(workflow, "browser_runner", None) or getattr(
            workflow, "_browser_runner", None
        )

    if hasattr(workflow, "run_detailed"):
        result = await workflow.run_detailed(request)  # type: ignore[attr-defined]
    else:
        text = await workflow.run(request)
        result = HhSearchResult(request=request, text=text)

    if settings is not None and result.vacancies:
        try:
            analyzer, title_analyzer = build_enabled_hh_vacancy_analyzers(settings)
            classification = await classify_hh_vacancies_detailed(
                query=original_query,
                vacancies=result.vacancies,
                analyzer=analyzer,
                title_analyzer=title_analyzer,
                script_enabled=settings.hh_script_classification_enabled,
                title_llm_enabled=settings.hh_title_llm_classification_enabled,
                description_llm_enabled=settings.hh_description_llm_classification_enabled,
                title_llm_max_concurrency=settings.hh_title_llm_max_concurrency,
                browser_runner=browser_runner,
                description_debug_directory=result.debug_run_directory,
                collection_policy=getattr(
                    workflow,
                    "collection_policy",
                    getattr(workflow, "_collection_policy", HhCollectionPolicy()),
                ),
            )
            relevant = [item for item in classification.decisions if item.relevant]
            irrelevant = [item for item in classification.decisions if not item.relevant]
            storage = HhVacancyReportStorage(settings.hh_vacancy_storage_path)
            paths = storage.save_relevance_reports(
                result,
                original_query=original_query,
                relevant=relevant,
                irrelevant=irrelevant,
                unread_count=classification.unread_count,
                classification_stop_reason=classification.stop_reason,
                started_at=result.started_at,
            )
        except Exception:  # noqa: BLE001
            logger.exception(
                "\u041d\u0435 \u0443\u0434\u0430\u043b\u043e\u0441\u044c \u0441\u043e\u0445\u0440\u0430\u043d\u0438\u0442\u044c Markdown-\u043e\u0442\u0447\u0451\u0442 HH-\u0432\u0430\u043a\u0430\u043d\u0441\u0438\u0439."
            )
        else:
            for path in paths:
                add_attachment(path, filename=path.name)
            return format_markdown_attachment_reply(
                len(result.vacancies),
                relevant_count=len(relevant),
                irrelevant_count=len(irrelevant),
                unread_count=classification.unread_count,
                stop_reason=classification.stop_reason,
            )

    return result.text
