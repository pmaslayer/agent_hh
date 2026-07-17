from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from src.agents.hh.response import (
    HhVacancyResponseWorkflow,
    extract_hh_vacancy_urls_from_markdown,
)


class FakeResponseLocator:
    def __init__(self, page: FakeResponsePage, selector: str) -> None:
        self.page = page
        self.selector = selector

    def first(self) -> FakeResponseLocator:
        return self

    async def is_visible(self) -> bool:
        self.page.actions.append(("is_visible", self.selector))
        if self.selector == "body":
            return True
        if self.selector in self.page.visible_selectors:
            return True
        for selector, wait_count in self.page.visible_selectors_after_waits.items():
            if self.selector == selector and self.page.wait_timeout_calls >= wait_count:
                return True
        if self.selector.startswith("role:"):
            return self.selector in self.page.visible_roles
        if self.selector.startswith("text:"):
            return (
                self.page.text_locators_visible
                and self.selector.removeprefix("text:") in self.page.text
            )
        if self.selector.startswith("text="):
            needle = self.selector.removeprefix("text=").strip('"')
            return self.page.css_text_locators_visible and needle in self.page.text
        if ":has-text(" in self.selector:
            needle = self.selector.split(':has-text("', 1)[1].split('")', 1)[0]
            return self.page.css_text_locators_visible and needle in self.page.text
        return False

    async def click(self, **kwargs: int) -> None:
        self.page.actions.append(("click", self.selector, kwargs))
        if (
            "Отправить отклик" in self.selector
            or "РћС‚РїСЂР°РІРёС‚СЊ РѕС‚РєР»РёРє" in self.selector
        ):
            self.page.text = self.page.after_confirm_text
        else:
            self.page.text = self.page.after_click_text

    async def inner_text(self, **kwargs: int) -> str:
        assert kwargs["timeout"] == 5_000
        return self.page.text


class FakeResponsePage:
    def __init__(
        self,
        *,
        text: str = "Python developer",
        after_click_text: str = "Отклик отправлен",
        after_confirm_text: str = "Отклик отправлен",
    ) -> None:
        self.url = "about:blank"
        self.text = text
        self.after_click_text = after_click_text
        self.after_confirm_text = after_confirm_text
        self.html = "<html><body>vacancy</body></html>"
        self.goto_urls: list[str] = []
        self.actions: list[tuple[Any, ...]] = []
        self.visible_selectors = {'a[data-qa="vacancy-response-link-top"]'}
        self.visible_selectors_after_waits: dict[str, int] = {}
        self.visible_roles: set[str] = set()
        self.text_locators_visible = True
        self.css_text_locators_visible = False
        self.wait_timeout_calls = 0

    async def goto(self, url: str, *, wait_until: str, **kwargs: int) -> None:
        self.goto_urls.append(url)
        self.actions.append(("goto", url, wait_until, kwargs["timeout"]))
        self.url = url

    def locator(self, selector: str) -> FakeResponseLocator:
        self.actions.append(("locator", selector))
        return FakeResponseLocator(self, selector)

    def get_by_text(self, text: str, *, exact: bool) -> FakeResponseLocator:
        self.actions.append(("get_by_text", text, exact))
        return FakeResponseLocator(self, f"text:{text}")

    def get_by_role(self, role: str, *, name: str, exact: bool) -> FakeResponseLocator:
        self.actions.append(("get_by_role", role, name, exact))
        return FakeResponseLocator(self, f"role:{role}:{name}")

    async def wait_for_load_state(self, state: str, **kwargs: int) -> None:
        self.actions.append(("wait_for_load_state", state, kwargs["timeout"]))

    async def wait_for_timeout(self, timeout_ms: int) -> None:
        self.wait_timeout_calls += 1
        self.actions.append(("wait_for_timeout", timeout_ms))

    async def content(self) -> str:
        return self.html


class FakeResponseRunner:
    def __init__(self, page: FakeResponsePage) -> None:
        self.page = page
        self.hh_timeout_ms = 12_000
        self.calls = 0

    async def run_with_hh_page(self, callback: Any) -> str:
        self.calls += 1
        return await callback(self.page)


def test_extract_hh_vacancy_urls_from_markdown_deduplicates_query_params(tmp_path: Path) -> None:
    report = tmp_path / "report.md"
    report.write_text(
        "\n".join(
            [
                "- URL: https://hh.ru/vacancy/1?query=python",
                "- URL: https://hh.ru/vacancy/1?hhtmFrom=search",
                "- URL: https://hh.ru/vacancy/2",
                "https://hh.ru/vacancy/3",
            ]
        ),
        encoding="utf-8",
    )

    assert extract_hh_vacancy_urls_from_markdown(str(report)) == [
        "https://hh.ru/vacancy/1",
        "https://hh.ru/vacancy/2",
    ]


def test_extract_hh_vacancy_urls_from_markdown_validates_path(tmp_path: Path) -> None:
    txt_report = tmp_path / "report.txt"
    txt_report.write_text("- URL: https://hh.ru/vacancy/1", encoding="utf-8")
    empty_report = tmp_path / "empty.md"
    empty_report.write_text("нет ссылок", encoding="utf-8")

    with pytest.raises(ValueError, match="markdown-файл"):
        extract_hh_vacancy_urls_from_markdown(str(txt_report))
    with pytest.raises(ValueError, match="Файл не найден"):
        extract_hh_vacancy_urls_from_markdown(str(tmp_path / "missing.md"))
    with pytest.raises(ValueError, match="не найдены"):
        extract_hh_vacancy_urls_from_markdown(str(empty_report))


@pytest.mark.asyncio
async def test_hh_response_workflow_opens_vacancies_in_order_and_clicks_top_button(
    tmp_path: Path,
) -> None:
    report = tmp_path / "report.md"
    report.write_text(
        "- URL: https://hh.ru/vacancy/1\n- URL: https://hh.ru/vacancy/2\n",
        encoding="utf-8",
    )
    page = FakeResponsePage()
    workflow = HhVacancyResponseWorkflow(browser_runner=FakeResponseRunner(page))

    result = await workflow.run(str(report))

    assert page.goto_urls == ["https://hh.ru/vacancy/1", "https://hh.ru/vacancy/2"]
    assert ("click", 'a[data-qa="vacancy-response-link-top"]', {"timeout": 12_000}) in page.actions
    assert "- Успешно: 2" in result
    assert "- Пропущено: 0" in result


@pytest.mark.asyncio
async def test_hh_response_workflow_clicks_button_after_waiting(tmp_path: Path) -> None:
    report = tmp_path / "report.md"
    report.write_text("- URL: https://hh.ru/vacancy/1\n", encoding="utf-8")
    page = FakeResponsePage()
    page.visible_selectors = set()
    page.visible_selectors_after_waits = {'a[data-qa="vacancy-response-link-top"]': 2}
    workflow = HhVacancyResponseWorkflow(browser_runner=FakeResponseRunner(page))

    result = await workflow.run(str(report))

    assert page.wait_timeout_calls >= 2
    assert ("click", 'a[data-qa="vacancy-response-link-top"]', {"timeout": 12_000}) in page.actions
    assert "- Успешно: 1" in result


@pytest.mark.asyncio
async def test_hh_response_workflow_clicks_current_href_response_button(tmp_path: Path) -> None:
    report = tmp_path / "report.md"
    report.write_text("- URL: https://hh.ru/vacancy/1\n", encoding="utf-8")
    page = FakeResponsePage()
    page.visible_selectors = {'a[href*="/applicant/vacancy_response"]'}
    workflow = HhVacancyResponseWorkflow(browser_runner=FakeResponseRunner(page))

    result = await workflow.run(str(report))

    assert ("click", 'a[href*="/applicant/vacancy_response"]', {"timeout": 12_000}) in page.actions
    assert "- Успешно: 1" in result


@pytest.mark.asyncio
async def test_hh_response_workflow_finds_response_as_link_role(tmp_path: Path) -> None:
    report = tmp_path / "report.md"
    report.write_text("- URL: https://hh.ru/vacancy/1\n", encoding="utf-8")
    page = FakeResponsePage(text="Python developer Откликнуться")
    page.visible_selectors = set()
    page.text_locators_visible = False
    page.visible_roles = {"role:link:Откликнуться"}
    workflow = HhVacancyResponseWorkflow(browser_runner=FakeResponseRunner(page))

    result = await workflow.run(str(report))

    assert ("click", "role:link:Откликнуться", {"timeout": 12_000}) in page.actions
    assert "- Успешно: 1" in result


@pytest.mark.asyncio
async def test_hh_response_workflow_falls_back_to_visible_response_text(tmp_path: Path) -> None:
    report = tmp_path / "report.md"
    report.write_text("- URL: https://hh.ru/vacancy/1\n", encoding="utf-8")
    page = FakeResponsePage(text="Python developer Откликнуться")
    page.visible_selectors = set()
    page.visible_roles = set()
    workflow = HhVacancyResponseWorkflow(browser_runner=FakeResponseRunner(page))

    result = await workflow.run(str(report))

    assert ("click", "text:Откликнуться", {"timeout": 12_000}) in page.actions
    assert "- Успешно: 1" in result


@pytest.mark.asyncio
async def test_hh_response_workflow_falls_back_to_css_text_locator(tmp_path: Path) -> None:
    report = tmp_path / "report.md"
    report.write_text("- URL: https://hh.ru/vacancy/1\n", encoding="utf-8")
    page = FakeResponsePage(text="Python developer Откликнуться")
    page.visible_selectors = set()
    page.visible_roles = set()
    page.text_locators_visible = False
    page.css_text_locators_visible = True
    workflow = HhVacancyResponseWorkflow(browser_runner=FakeResponseRunner(page))

    result = await workflow.run(str(report))

    assert ("click", 'a:has-text("Откликнуться")', {"timeout": 12_000}) in page.actions
    assert "- Успешно: 1" in result


@pytest.mark.asyncio
async def test_hh_response_workflow_skips_manual_step_before_click(tmp_path: Path) -> None:
    report = tmp_path / "report.md"
    report.write_text("- URL: https://hh.ru/vacancy/1\n", encoding="utf-8")
    page = FakeResponsePage(text="Выберите резюме для отклика")
    workflow = HhVacancyResponseWorkflow(browser_runner=FakeResponseRunner(page))

    result = await workflow.run(str(report))

    assert "- Успешно: 0" in result
    assert "- Пропущено: 1" in result
    assert "HH требует ручной шаг" in result
    assert not any(action[0] == "click" for action in page.actions)


@pytest.mark.asyncio
async def test_hh_response_workflow_skips_cover_letter_form_after_click(tmp_path: Path) -> None:
    report = tmp_path / "report.md"
    report.write_text("- URL: https://hh.ru/vacancy/1\n", encoding="utf-8")
    page = FakeResponsePage(after_click_text="Сопроводительное письмо Отправить отклик")
    workflow = HhVacancyResponseWorkflow(browser_runner=FakeResponseRunner(page))

    result = await workflow.run(str(report))

    assert "- Успешно: 0" in result
    assert "- Пропущено: 1" in result
    assert "HH требует ручной шаг" in result


@pytest.mark.asyncio
async def test_hh_response_workflow_reports_not_found_after_waiting(tmp_path: Path) -> None:
    report = tmp_path / "report.md"
    report.write_text("- URL: https://hh.ru/vacancy/1\n", encoding="utf-8")
    page = FakeResponsePage(text="Python developer")
    page.visible_selectors = set()
    page.text_locators_visible = False
    workflow = HhVacancyResponseWorkflow(browser_runner=FakeResponseRunner(page))

    result = await workflow.run(str(report))

    assert "- Пропущено: 1" in result
    assert "после ожидания" in result


@pytest.mark.asyncio
async def test_hh_response_workflow_saves_debug_for_problem_when_enabled(tmp_path: Path) -> None:
    report = tmp_path / "report.md"
    report.write_text("- URL: https://hh.ru/vacancy/1\n", encoding="utf-8")
    page = FakeResponsePage(text="Python developer")
    page.visible_selectors = set()
    page.text_locators_visible = False
    workflow = HhVacancyResponseWorkflow(
        browser_runner=FakeResponseRunner(page),
        response_debug_enabled=True,
        response_debug_dir=tmp_path / "hh-debug",
    )

    result = await workflow.run(str(report))

    assert "Debug:" in result
    debug_reports = list((tmp_path / "hh-debug" / "responses").glob("*/response-report.txt"))
    assert len(debug_reports) == 1
    assert "Python developer" in debug_reports[0].read_text(encoding="utf-8")
    assert debug_reports[0].with_name("response-source.html").exists()


@pytest.mark.asyncio
async def test_hh_response_workflow_confirms_simple_send_response_form(tmp_path: Path) -> None:
    report = tmp_path / "report.md"
    report.write_text("- URL: https://hh.ru/vacancy/1\n", encoding="utf-8")
    page = FakeResponsePage(
        after_click_text="Подтвердите отклик Отправить отклик",
        after_confirm_text="Отклик отправлен",
    )
    workflow = HhVacancyResponseWorkflow(browser_runner=FakeResponseRunner(page))

    result = await workflow.run(str(report))

    assert ("click", 'a[data-qa="vacancy-response-link-top"]', {"timeout": 12_000}) in page.actions
    assert ("click", "text:Отправить отклик", {"timeout": 12_000}) in page.actions
    assert "- Успешно: 1" in result


@pytest.mark.asyncio
async def test_hh_response_workflow_treats_already_responded_as_success(tmp_path: Path) -> None:
    report = tmp_path / "report.md"
    report.write_text("- URL: https://hh.ru/vacancy/1\n", encoding="utf-8")
    page = FakeResponsePage(text="Вы уже откликались")
    page.visible_selectors = set()
    workflow = HhVacancyResponseWorkflow(browser_runner=FakeResponseRunner(page))

    result = await workflow.run(str(report))

    assert "- Успешно: 1" in result
    assert not any(action[0] == "click" for action in page.actions)


@pytest.mark.asyncio
async def test_hh_response_workflow_stops_on_login_hint(tmp_path: Path) -> None:
    report = tmp_path / "report.md"
    report.write_text("- URL: https://hh.ru/vacancy/1\n", encoding="utf-8")
    page = FakeResponsePage(text="Войдите в аккаунт, чтобы продолжить")
    page.url = "https://hh.ru/account/login"
    workflow = HhVacancyResponseWorkflow(browser_runner=FakeResponseRunner(page))

    result = await workflow.run(str(report))

    assert "- Успешно: 0" in result
    assert "- Остановка:" in result
    assert "python -m scripts.hh_login" in result
    assert not any(action[0] == "click" for action in page.actions)
