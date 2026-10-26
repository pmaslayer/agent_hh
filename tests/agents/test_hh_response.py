from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from src.agents.hh.response.workflow import (
    HhVacancyResponseWorkflow,
    extract_hh_vacancy_urls_from_markdown,
)
from src.agents.hh.shared.models import HhCollectionPolicy


class FakeResponseLocator:
    def __init__(
        self,
        page: FakeResponsePage,
        selector: str,
        index: int | None = None,
    ) -> None:
        self.page = page
        self.selector = selector
        self.index = index

    @property
    def action_selector(self) -> str:
        if self.index in (None, 0):
            return self.selector
        return f"{self.selector} >> nth={self.index}"

    async def count(self) -> int:
        return self.page.selector_counts.get(self.selector, 1)

    def nth(self, index: int) -> FakeResponseLocator:
        return FakeResponseLocator(self.page, self.selector, index)

    def first(self) -> FakeResponseLocator:
        return self

    async def is_visible(self) -> bool:
        self.page.actions.append(("is_visible", self.action_selector))
        if self.selector == "body":
            return True
        if self.selector.startswith("form, [role='dialog']"):
            return self.selector.split(" >> ", 1)[0] in self.page.visible_selectors
        minimum_clicks = self.page.visible_selectors_after_clicks.get(self.selector)
        if minimum_clicks is not None:
            return sum(self.page.response_click_counts.values()) >= minimum_clicks
        if (
            " >> " in self.selector
            and self.selector.split(" >> ", 1)[0] in self.page.visible_selectors
        ):
            return self.index not in self.page.hidden_locator_indexes.get(self.selector, set())
        if self.selector in self.page.visible_selectors:
            return self.index not in self.page.hidden_locator_indexes.get(self.selector, set())
        for selector, wait_count in self.page.visible_selectors_after_waits.items():
            if self.selector == selector and self.page.wait_timeout_calls >= wait_count:
                return self.index not in self.page.hidden_locator_indexes.get(self.selector, set())
        if self.selector.startswith("role:"):
            return self._is_visible_role()
        if self.selector.startswith("text:"):
            return (
                self.page.text_locators_visible
                and self.selector.removeprefix("text:") in self.page.text
                and self.index not in self.page.hidden_locator_indexes.get(self.selector, set())
            )
        if self.selector.startswith("text="):
            needle = self.selector.removeprefix("text=").strip('"')
            return self.page.css_text_locators_visible and needle in self.page.text
        if ":has-text(" in self.selector:
            needle = self.selector.split(':has-text("', 1)[1].split('")', 1)[0]
            return self.page.css_text_locators_visible and needle in self.page.text
        return False

    def _is_visible_role(self) -> bool:
        if self.selector not in self.page.visible_roles:
            return False
        return self.index not in self.page.hidden_locator_indexes.get(self.selector, set())

    async def scroll_into_view_if_needed(self, **kwargs: int) -> None:
        self.page.actions.append(("scroll_into_view_if_needed", self.action_selector))

    async def click(self, **kwargs: int) -> None:
        self.page.actions.append(("click", self.action_selector, kwargs))
        if "relocation-warning-confirm" in self.selector:
            self.page.text = self.page.after_relocation_confirm_text
            self.page.visible_selectors.discard(self.selector)
        elif (
            "vacancy-response-submit" in self.selector
            or "Отправить отклик" in self.selector
            or "РћС‚РїСЂР°РІРёС‚СЊ РѕС‚РєР»РёРє" in self.selector
        ):
            self.page.text = self.page.after_confirm_text
        else:
            click_count = self.page.response_click_counts.get(self.selector, 0) + 1
            self.page.response_click_counts[self.selector] = click_count
            if self.page.response_click_texts:
                index = min(click_count - 1, len(self.page.response_click_texts) - 1)
                self.page.text = self.page.response_click_texts[index]
            else:
                self.page.text = self.page.after_click_text
            if click_count <= len(self.page.response_click_urls):
                self.page.url = self.page.response_click_urls[click_count - 1]

    async def fill(self, value: str, **kwargs: int) -> None:
        assert kwargs["timeout"] == 12_000
        self.page.actions.append(("fill", self.action_selector, value))
        self.page.filled_values[self.action_selector] = value

    async def get_attribute(self, name: str) -> str | None:
        self.page.actions.append(("get_attribute", self.action_selector, name))
        return self.page.locator_attributes.get(
            (self.action_selector, name)
        ) or self.page.locator_attributes.get((self.selector, name))

    def locator(self, selector: str) -> FakeResponseLocator:
        parent_selector = (
            self.selector if self.index is None else f"{self.selector} >> nth={self.index}"
        )
        return FakeResponseLocator(self.page, f"{parent_selector} >> {selector}")

    async def inner_text(self, **kwargs: int) -> str:
        assert kwargs["timeout"] in {2_000, 5_000}
        values = self.page.locator_texts.get(self.selector)
        if values is not None:
            index = self.index or 0
            if index < len(values):
                return values[index]
        return self.page.text


class FakeResponsePage:
    def __init__(
        self,
        *,
        text: str = "Python developer",
        after_click_text: str = "Отклик отправлен",
        after_confirm_text: str = "Отклик отправлен",
        after_relocation_confirm_text: str = "Отклик отправлен",
        clean_vacancy_text: str | None = None,
    ) -> None:
        self.url = "about:blank"
        self.text = text
        self.initial_text = text
        self.after_click_text = after_click_text
        self.after_confirm_text = after_confirm_text
        self.after_relocation_confirm_text = after_relocation_confirm_text
        self.clean_vacancy_text = clean_vacancy_text
        self.html = "<html><body>vacancy</body></html>"
        self.goto_urls: list[str] = []
        self.actions: list[tuple[Any, ...]] = []
        self.filled_values: dict[str, str] = {}
        self.visible_selectors = {'a[data-qa="vacancy-response-link-top"]'}
        self.visible_selectors_after_waits: dict[str, int] = {}
        self.visible_roles: set[str] = set()
        self.text_locators_visible = True
        self.css_text_locators_visible = False
        self.wait_timeout_calls = 0
        self.selector_counts: dict[str, int] = {}
        self.hidden_locator_indexes: dict[str, set[int]] = {}
        self.locator_texts: dict[str, list[str]] = {}
        self.locator_attributes: dict[tuple[str, str], str] = {}
        self.response_click_texts: list[str] = []
        self.response_click_urls: list[str] = []
        self.response_click_counts: dict[str, int] = {}
        self.visible_selectors_after_clicks: dict[str, int] = {}
        self.redirect_urls: dict[str, str] = {}

    async def goto(self, url: str, *, wait_until: str, **kwargs: int) -> None:
        self.goto_urls.append(url)
        self.actions.append(("goto", url, wait_until, kwargs["timeout"]))
        final_url = self.redirect_urls.get(url, url)
        if "/vacancy/" in final_url and "/applicant/vacancy_response" not in final_url:
            self.text = self.initial_text
        self.url = final_url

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

    async def evaluate(self, script: str, arg: object | None = None) -> str:
        self.actions.append(("evaluate", script, arg))
        return self.clean_vacancy_text or ""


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
    assert extract_hh_vacancy_urls_from_markdown(str(empty_report)) == []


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
    assert "100%" in result

    assert page.goto_urls == ["https://hh.ru/vacancy/1", "https://hh.ru/vacancy/2"]
    assert ("click", 'a[data-qa="vacancy-response-link-top"]', {"timeout": 12_000}) in page.actions


@pytest.mark.asyncio
async def test_hh_response_workflow_clicks_button_after_waiting(tmp_path: Path) -> None:
    report = tmp_path / "report.md"
    report.write_text("- URL: https://hh.ru/vacancy/1\n", encoding="utf-8")
    page = FakeResponsePage()
    page.visible_selectors = set()
    page.visible_selectors_after_waits = {'a[data-qa="vacancy-response-link-top"]': 2}
    workflow = HhVacancyResponseWorkflow(browser_runner=FakeResponseRunner(page))

    result = await workflow.run(str(report))
    assert "100%" in result

    assert page.wait_timeout_calls >= 2
    assert ("click", 'a[data-qa="vacancy-response-link-top"]', {"timeout": 12_000}) in page.actions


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
    assert "100%" in result

    assert ("click", "role:link:Откликнуться", {"timeout": 12_000}) in page.actions


@pytest.mark.asyncio
async def test_hh_response_workflow_falls_back_to_visible_response_text(tmp_path: Path) -> None:
    report = tmp_path / "report.md"
    report.write_text("- URL: https://hh.ru/vacancy/1\n", encoding="utf-8")
    page = FakeResponsePage(text="Python developer Откликнуться")
    page.visible_selectors = set()
    page.visible_roles = set()
    workflow = HhVacancyResponseWorkflow(browser_runner=FakeResponseRunner(page))

    result = await workflow.run(str(report))
    assert "100%" in result

    assert ("click", "text:Откликнуться", {"timeout": 12_000}) in page.actions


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
    assert "100%" in result

    assert ("click", 'a:has-text("Откликнуться")', {"timeout": 12_000}) in page.actions


@pytest.mark.asyncio
async def test_hh_response_workflow_clicks_second_visible_duplicate_button(tmp_path: Path) -> None:
    report = tmp_path / "report.md"
    report.write_text("- URL: https://hh.ru/vacancy/1\n", encoding="utf-8")
    selector = 'a[data-qa="vacancy-response-link-top"]'
    page = FakeResponsePage()
    page.selector_counts[selector] = 2
    page.hidden_locator_indexes[selector] = {0}
    workflow = HhVacancyResponseWorkflow(browser_runner=FakeResponseRunner(page))

    result = await workflow.run(str(report))
    assert "100%" in result

    assert ("scroll_into_view_if_needed", f"{selector} >> nth=1") in page.actions
    assert ("click", f"{selector} >> nth=1", {"timeout": 12_000}) in page.actions


@pytest.mark.asyncio
async def test_hh_response_workflow_clicks_second_visible_role_button(tmp_path: Path) -> None:
    report = tmp_path / "report.md"
    report.write_text("- URL: https://hh.ru/vacancy/1\n", encoding="utf-8")
    role_selector = "role:button:Откликнуться"
    page = FakeResponsePage(text="Python developer Откликнуться")
    page.visible_selectors = set()
    page.text_locators_visible = False
    page.visible_roles = {role_selector}
    page.selector_counts[role_selector] = 2
    page.hidden_locator_indexes[role_selector] = {0}
    workflow = HhVacancyResponseWorkflow(browser_runner=FakeResponseRunner(page))

    result = await workflow.run(str(report))
    assert "100%" in result

    assert ("click", f"{role_selector} >> nth=1", {"timeout": 12_000}) in page.actions


@pytest.mark.asyncio
async def test_hh_response_workflow_clicks_second_visible_confirm_button(tmp_path: Path) -> None:
    report = tmp_path / "report.md"
    report.write_text("- URL: https://hh.ru/vacancy/1\n", encoding="utf-8")
    confirm_selector = 'button[data-qa="vacancy-response-submit-popup"]'
    page = FakeResponsePage(
        after_click_text="Подтвердите отклик",
        after_confirm_text="Отклик отправлен",
    )
    page.visible_selectors.add(confirm_selector)
    page.selector_counts[confirm_selector] = 2
    page.hidden_locator_indexes[confirm_selector] = {0}
    workflow = HhVacancyResponseWorkflow(browser_runner=FakeResponseRunner(page))

    result = await workflow.run(str(report))
    assert "100%" in result

    assert ("click", f"{confirm_selector} >> nth=1", {"timeout": 12_000}) in page.actions


@pytest.mark.asyncio
async def test_hh_response_workflow_uses_policy_waits_around_click(tmp_path: Path) -> None:
    report = tmp_path / "report.md"
    report.write_text("- URL: https://hh.ru/vacancy/1\n", encoding="utf-8")
    page = FakeResponsePage()
    workflow = HhVacancyResponseWorkflow(
        browser_runner=FakeResponseRunner(page),
        collection_policy=HhCollectionPolicy(delay_min_ms=10, delay_max_ms=10),
    )

    await workflow.run(str(report))

    click_index = page.actions.index(
        ("click", 'a[data-qa="vacancy-response-link-top"]', {"timeout": 12_000})
    )
    assert ("wait_for_timeout", 10) in page.actions[:click_index]
    assert ("wait_for_timeout", 10) in page.actions[click_index + 1 :]


@pytest.mark.asyncio
async def test_hh_response_workflow_reports_invisible_button_from_html(tmp_path: Path) -> None:
    report = tmp_path / "report.md"
    report.write_text("- URL: https://hh.ru/vacancy/1\n", encoding="utf-8")
    selector = 'a[data-qa="vacancy-response-link-top"]'
    page = FakeResponsePage(text="Python developer")
    page.visible_selectors = set()
    page.text_locators_visible = False
    page.html = '<a data-qa="vacancy-response-link-top">respond</a>'
    page.selector_counts[selector] = 1
    page.hidden_locator_indexes[selector] = {0}
    workflow = HhVacancyResponseWorkflow(browser_runner=FakeResponseRunner(page))

    result = await workflow.run(str(report))
    assert "0%" in result


@pytest.mark.asyncio
async def test_hh_response_workflow_skips_manual_step_before_click(tmp_path: Path) -> None:
    report = tmp_path / "report.md"
    report.write_text("- URL: https://hh.ru/vacancy/1\n", encoding="utf-8")
    page = FakeResponsePage(text="Выберите резюме для отклика")
    page.visible_selectors.add("form, [role='dialog']")
    workflow = HhVacancyResponseWorkflow(browser_runner=FakeResponseRunner(page))

    result = await workflow.run(str(report))
    assert "0%" in result

    assert not any(action[0] == "click" for action in page.actions)


@pytest.mark.asyncio
async def test_hh_response_workflow_reports_not_found_after_waiting(tmp_path: Path) -> None:
    report = tmp_path / "report.md"
    report.write_text("- URL: https://hh.ru/vacancy/1\n", encoding="utf-8")
    page = FakeResponsePage(text="Python developer")
    page.visible_selectors = set()
    page.text_locators_visible = False
    workflow = HhVacancyResponseWorkflow(browser_runner=FakeResponseRunner(page))

    result = await workflow.run(str(report))
    assert "0%" in result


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
    assert "0%" in result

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
    assert "100%" in result

    assert ("click", 'a[data-qa="vacancy-response-link-top"]', {"timeout": 12_000}) in page.actions
    assert ("click", "text:Отправить отклик", {"timeout": 12_000}) in page.actions
