# ruff: noqa: E501
from __future__ import annotations

import asyncio
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

from src.agents.hh.models import HhBrowserRunner
from src.agents.hh.page import (
    LOGIN_HINT,
    get_body_text,
    get_page_content,
    requires_manual_check,
    requires_manual_login,
)
from src.agents.hh.response_debug import save_hh_response_debug_artifact
from src.agents.hh.utils import vacancy_url_key
from src.browser import PlaywrightUnavailableError

_VACANCY_URL_RE = re.compile(r"^\s*-\s*URL:\s*(https://hh\.ru/vacancy/[^\s)>\]]+)", re.M)
_TRAILING_PUNCTUATION = ".,;:"

_RESPONSE_SELECTORS = (
    'a[data-qa="vacancy-response-link-top"]',
    'a[data-qa="vacancy-response-link"]',
    'a[href*="/applicant/vacancy_response"]',
    'button[data-qa*="vacancy-response"]',
    'a[data-qa*="vacancy-response"]',
    '[data-qa="vacancy-serp__vacancy_response"]',
)
_RESPONSE_BUTTON_TEXTS = (
    "\u041e\u0442\u043a\u043b\u0438\u043a\u043d\u0443\u0442\u044c\u0441\u044f",
)

_CONFIRM_RESPONSE_SELECTORS = (
    'button[data-qa="vacancy-response-submit-popup"]',
    'button[data-qa="vacancy-response-submit"]',
    'button[data-qa*="vacancy-response-submit"]',
)
_CONFIRM_RESPONSE_BUTTON_TEXTS = (
    "\u041e\u0442\u043f\u0440\u0430\u0432\u0438\u0442\u044c \u043e\u0442\u043a\u043b\u0438\u043a",
)

_SUCCESS_MARKERS = (
    "\u0432\u044b \u043e\u0442\u043a\u043b\u0438\u043a\u043d\u0443\u043b\u0438\u0441\u044c",
    "\u043e\u0442\u043a\u043b\u0438\u043a \u043e\u0442\u043f\u0440\u0430\u0432\u043b\u0435\u043d",
    "\u043e\u0442\u043a\u043b\u0438\u043a \u0443\u0436\u0435 \u043e\u0442\u043f\u0440\u0430\u0432\u043b\u0435\u043d",
    "\u0432\u044b \u0443\u0436\u0435 \u043e\u0442\u043a\u043b\u0438\u043a\u0430\u043b\u0438\u0441\u044c",
)
_MANUAL_FORM_MARKERS = (
    "\u0441\u043e\u043f\u0440\u043e\u0432\u043e\u0434\u0438\u0442\u0435\u043b\u044c\u043d\u043e\u0435 \u043f\u0438\u0441\u044c\u043c\u043e",
    "\u0432\u044b\u0431\u0435\u0440\u0438\u0442\u0435 \u0440\u0435\u0437\u044e\u043c\u0435",
    "\u0440\u0435\u0437\u044e\u043c\u0435 \u0434\u043b\u044f \u043e\u0442\u043a\u043b\u0438\u043a\u0430",
    "\u043e\u0442\u0432\u0435\u0442\u044c\u0442\u0435 \u043d\u0430 \u0432\u043e\u043f\u0440\u043e\u0441\u044b",
    "\u0432\u043e\u043f\u0440\u043e\u0441\u044b \u0440\u0430\u0431\u043e\u0442\u043e\u0434\u0430\u0442\u0435\u043b\u044f",
    "\u043f\u0440\u043e\u0439\u0442\u0438 \u0442\u0435\u0441\u0442",
    "\u0442\u0435\u0441\u0442\u043e\u0432\u043e\u0435 \u0437\u0430\u0434\u0430\u043d\u0438\u0435",
)

_MANUAL_STEP_REASON = "\u0048\u0048 \u0442\u0440\u0435\u0431\u0443\u0435\u0442 \u0440\u0443\u0447\u043d\u043e\u0439 \u0448\u0430\u0433"
_RESPONSE_BUTTON_NOT_FOUND_REASON = (
    "\u043a\u043d\u043e\u043f\u043a\u0430 \u043e\u0442\u043a\u043b\u0438\u043a\u0430 \u043d\u0435 \u043d\u0430\u0439\u0434\u0435\u043d\u0430 "
    "\u043f\u043e\u0441\u043b\u0435 \u043e\u0436\u0438\u0434\u0430\u043d\u0438\u044f \u0437\u0430\u0433\u0440\u0443\u0437\u043a\u0438 \u0441\u0442\u0440\u0430\u043d\u0438\u0446\u044b"
)


@dataclass(frozen=True)
class HhResponseItem:
    url: str
    status: Literal["success", "skipped", "error"]
    reason: str
    debug_path: str | None = None


@dataclass
class HhResponseRunResult:
    found_count: int
    items: list[HhResponseItem] = field(default_factory=list)
    stop_reason: str | None = None

    @property
    def success_count(self) -> int:
        return sum(1 for item in self.items if item.status == "success")

    @property
    def skipped_count(self) -> int:
        return sum(1 for item in self.items if item.status == "skipped")

    @property
    def error_count(self) -> int:
        return sum(1 for item in self.items if item.status == "error")


class HhVacancyResponseWorkflow:
    def __init__(
        self,
        *,
        browser_runner: HhBrowserRunner,
        response_debug_enabled: bool = False,
        response_debug_dir: Path | None = None,
    ) -> None:
        self._browser_runner = browser_runner
        self._response_debug_enabled = response_debug_enabled
        self._response_debug_dir = response_debug_dir

    async def run(self, report_path: str) -> str:
        try:
            urls = extract_hh_vacancy_urls_from_markdown(report_path)
        except ValueError as exc:
            return str(exc)

        result = HhResponseRunResult(found_count=len(urls))
        try:
            return await self._browser_runner.run_with_hh_page(
                lambda page: self._run_on_page(page, urls, result)
            )
        except PlaywrightUnavailableError:
            return (
                "\u041e\u0442\u043a\u043b\u0438\u043a\u0438 \u043d\u0430 HH.ru \u043d\u0435\u0434\u043e\u0441\u0442\u0443\u043f\u043d\u044b: "
                "\u043f\u0430\u043a\u0435\u0442 Playwright \u043d\u0435 \u0443\u0441\u0442\u0430\u043d\u043e\u0432\u043b\u0435\u043d. "
                "\u0423\u0441\u0442\u0430\u043d\u043e\u0432\u0438\u0442\u0435 \u0437\u0430\u0432\u0438\u0441\u0438\u043c\u043e\u0441\u0442\u0438 \u0438 \u0432\u044b\u043f\u043e\u043b\u043d\u0438\u0442\u0435 `python -m playwright install chromium`."
            )
        except Exception as exc:  # noqa: BLE001
            return f"\u041d\u0435 \u0443\u0434\u0430\u043b\u043e\u0441\u044c \u0432\u044b\u043f\u043e\u043b\u043d\u0438\u0442\u044c \u043e\u0442\u043a\u043b\u0438\u043a\u0438 \u043d\u0430 HH.ru: {exc}"

    async def _run_on_page(self, page: Any, urls: list[str], result: HhResponseRunResult) -> str:
        for url in urls:
            try:
                item = await respond_to_hh_vacancy_on_page(
                    page,
                    url,
                    timeout_ms=self._browser_runner.hh_timeout_ms,
                )
            except HhResponseStop as exc:
                result.stop_reason = str(exc)
                break
            except Exception as exc:  # noqa: BLE001
                item = HhResponseItem(url=url, status="error", reason=str(exc))
            result.items.append(await self._add_debug_artifact_for_problem(page, item))
        return render_hh_response_report(result)

    async def _add_debug_artifact_for_problem(
        self,
        page: Any,
        item: HhResponseItem,
    ) -> HhResponseItem:
        if item.status == "success":
            return item
        if not self._response_debug_enabled or self._response_debug_dir is None:
            return item
        debug_path = await save_hh_response_debug_artifact(
            page,
            item.url,
            item.reason,
            self._response_debug_dir,
        )
        if debug_path is None:
            return item
        return HhResponseItem(item.url, item.status, item.reason, str(debug_path))


class HhResponseStop(RuntimeError):
    pass


def extract_hh_vacancy_urls_from_markdown(report_path: str) -> list[str]:
    path = Path(report_path).expanduser()
    if path.suffix.lower() != ".md":
        raise ValueError(
            "\u041d\u0443\u0436\u0435\u043d markdown-\u0444\u0430\u0439\u043b \u0441 \u0440\u0430\u0441\u0448\u0438\u0440\u0435\u043d\u0438\u0435\u043c `.md`."
        )
    if not path.exists():
        raise ValueError(
            f"\u0424\u0430\u0439\u043b \u043d\u0435 \u043d\u0430\u0439\u0434\u0435\u043d: {report_path}"
        )
    if not path.is_file():
        raise ValueError(
            f"\u041f\u0443\u0442\u044c \u043d\u0435 \u044f\u0432\u043b\u044f\u0435\u0442\u0441\u044f \u0444\u0430\u0439\u043b\u043e\u043c: {report_path}"
        )

    text = path.read_text(encoding="utf-8")
    urls: list[str] = []
    seen: set[str] = set()
    for match in _VACANCY_URL_RE.finditer(text):
        normalized = vacancy_url_key(match.group(1).strip().rstrip(_TRAILING_PUNCTUATION))
        if normalized.startswith("https://hh.ru/vacancy/") and normalized not in seen:
            seen.add(normalized)
            urls.append(normalized)

    if not urls:
        raise ValueError(
            "\u0412 markdown-\u0444\u0430\u0439\u043b\u0435 \u043d\u0435 \u043d\u0430\u0439\u0434\u0435\u043d\u044b \u0441\u0442\u0440\u043e\u043a\u0438 \u0432\u0438\u0434\u0430 `- URL: https://hh.ru/vacancy/...`."
        )
    return urls


async def respond_to_hh_vacancy_on_page(page: Any, url: str, *, timeout_ms: int) -> HhResponseItem:
    await page.goto(url, wait_until="domcontentloaded", timeout=timeout_ms)
    await _wait_for_load_state(page, timeout_ms)
    await _raise_if_manual_stop_needed(page)

    before_text = await _normalized_body_text(page)
    if _contains_any(before_text, _SUCCESS_MARKERS):
        return HhResponseItem(
            url,
            "success",
            "\u043e\u0442\u043a\u043b\u0438\u043a \u0443\u0436\u0435 \u043e\u0442\u043f\u0440\u0430\u0432\u043b\u0435\u043d",
        )
    if _contains_any(before_text, _MANUAL_FORM_MARKERS):
        return HhResponseItem(url, "skipped", _MANUAL_STEP_REASON)

    locator = await _find_response_locator_with_waits(page, timeout_ms)
    if locator is None:
        return HhResponseItem(url, "skipped", _RESPONSE_BUTTON_NOT_FOUND_REASON)

    await _click(locator, timeout_ms)
    await _wait_for_load_state(page, timeout_ms)
    await _wait_short(page)
    await _raise_if_manual_stop_needed(page)

    after_text = await _normalized_body_text(page)
    if _contains_any(after_text, _SUCCESS_MARKERS):
        return HhResponseItem(
            url,
            "success",
            "\u043e\u0442\u043a\u043b\u0438\u043a \u043e\u0442\u043f\u0440\u0430\u0432\u043b\u0435\u043d",
        )
    if _contains_any(after_text, _MANUAL_FORM_MARKERS):
        return HhResponseItem(url, "skipped", _MANUAL_STEP_REASON)

    confirm_locator = await _find_confirm_response_locator(page)
    if confirm_locator is None:
        return HhResponseItem(
            url,
            "skipped",
            "\u043f\u043e\u0441\u043b\u0435 \u043a\u043b\u0438\u043a\u0430 \u043d\u0435 \u043d\u0430\u0439\u0434\u0435\u043d \u044f\u0432\u043d\u044b\u0439 \u0441\u0442\u0430\u0442\u0443\u0441 \u043e\u0442\u043f\u0440\u0430\u0432\u043a\u0438",
        )

    await _click(confirm_locator, timeout_ms)
    await _wait_for_load_state(page, timeout_ms)
    await _wait_short(page)
    await _raise_if_manual_stop_needed(page)

    confirmed_text = await _normalized_body_text(page)
    if _contains_any(confirmed_text, _SUCCESS_MARKERS):
        return HhResponseItem(
            url,
            "success",
            "\u043e\u0442\u043a\u043b\u0438\u043a \u043e\u0442\u043f\u0440\u0430\u0432\u043b\u0435\u043d",
        )
    if _contains_any(confirmed_text, _MANUAL_FORM_MARKERS):
        return HhResponseItem(url, "skipped", _MANUAL_STEP_REASON)
    return HhResponseItem(
        url,
        "skipped",
        "\u043f\u043e\u0441\u043b\u0435 \u043f\u043e\u0434\u0442\u0432\u0435\u0440\u0436\u0434\u0435\u043d\u0438\u044f \u043d\u0435 \u043d\u0430\u0439\u0434\u0435\u043d \u044f\u0432\u043d\u044b\u0439 \u0441\u0442\u0430\u0442\u0443\u0441 \u043e\u0442\u043f\u0440\u0430\u0432\u043a\u0438",
    )


def render_hh_response_report(result: HhResponseRunResult) -> str:
    lines = [
        "\u0413\u043e\u0442\u043e\u0432\u043e: \u043e\u0431\u0440\u0430\u0431\u043e\u0442\u043a\u0430 \u043e\u0442\u043a\u043b\u0438\u043a\u043e\u0432 HH.ru \u0437\u0430\u0432\u0435\u0440\u0448\u0435\u043d\u0430.",
        f"- \u041d\u0430\u0439\u0434\u0435\u043d\u043e \u0441\u0441\u044b\u043b\u043e\u043a: {result.found_count}",
        f"- \u0423\u0441\u043f\u0435\u0448\u043d\u043e: {result.success_count}",
        f"- \u041f\u0440\u043e\u043f\u0443\u0449\u0435\u043d\u043e: {result.skipped_count}",
        f"- \u041e\u0448\u0438\u0431\u043e\u043a: {result.error_count}",
    ]
    if result.stop_reason is not None:
        lines.append(
            f"- \u041e\u0441\u0442\u0430\u043d\u043e\u0432\u043a\u0430: {result.stop_reason}"
        )

    problem_items = [item for item in result.items if item.status != "success"]
    if problem_items:
        lines.extend(["", "\u041f\u0440\u043e\u0431\u043b\u0435\u043c\u043d\u044b\u0435 URL:"])
        for item in problem_items:
            line = f"- {item.url}: {item.reason}"
            if item.debug_path is not None:
                line += f". Debug: {item.debug_path}"
            lines.append(line)
    return "\n".join(lines)


async def _find_response_locator(page: Any) -> Any | None:
    locator = await _find_locator_by_selectors(page, _RESPONSE_SELECTORS)
    if locator is not None:
        return locator
    return await _find_locator_by_text(page, _RESPONSE_BUTTON_TEXTS)


async def _find_confirm_response_locator(page: Any) -> Any | None:
    locator = await _find_locator_by_selectors(page, _CONFIRM_RESPONSE_SELECTORS)
    if locator is not None:
        return locator
    return await _find_locator_by_text(page, _CONFIRM_RESPONSE_BUTTON_TEXTS)


async def _find_locator_by_selectors(page: Any, selectors: tuple[str, ...]) -> Any | None:
    for selector in selectors:
        locator = await _visible_first_locator(page, selector)
        if locator is not None:
            return locator
    return None


async def _find_locator_by_text(page: Any, texts: tuple[str, ...]) -> Any | None:
    for text in texts:
        for role in ("button", "link"):
            role_locator = await _visible_role(page, role, text)
            if role_locator is not None:
                return role_locator

        text_locator = await _visible_text_locator(page, text)
        if text_locator is not None:
            return text_locator

        for selector in (
            f'a:has-text("{text}")',
            f'button:has-text("{text}")',
            f'text="{text}"',
            f"text={text}",
        ):
            locator = await _visible_first_locator(page, selector)
            if locator is not None:
                return locator
    return None


async def _visible_text_locator(page: Any, text: str) -> Any | None:
    get_by_text = getattr(page, "get_by_text", None)
    if get_by_text is None:
        return None
    try:
        locator = get_by_text(text, exact=True)
        first = getattr(locator, "first", None)
        if callable(first):
            locator = first()
        if await _is_visible(locator):
            return locator
    except Exception:  # noqa: BLE001
        return None
    return None


async def _visible_role(page: Any, role: str, name: str) -> Any | None:
    get_by_role = getattr(page, "get_by_role", None)
    if get_by_role is None:
        return None
    try:
        locator = get_by_role(role, name=name, exact=True)
        first = getattr(locator, "first", None)
        if callable(first):
            locator = first()
        if await _is_visible(locator):
            return locator
    except Exception:  # noqa: BLE001
        return None
    return None


async def _find_response_locator_with_waits(page: Any, timeout_ms: int) -> Any | None:
    wait_budget_ms = max(3_000, min(timeout_ms, 12_000))
    poll_ms = 500
    attempts = max(1, wait_budget_ms // poll_ms)
    for attempt in range(attempts):
        locator = await _find_response_locator(page)
        if locator is not None:
            return locator
        await _wait_for_dynamic_response_controls(
            page, timeout_ms
        ) if attempt == 0 else await _wait_short(page)
        await _raise_if_manual_stop_needed(page)
        page_text = await _normalized_body_text(page)
        if _contains_any(page_text, _SUCCESS_MARKERS + _MANUAL_FORM_MARKERS):
            break
    return await _find_response_locator(page)


async def _visible_first_locator(page: Any, selector: str) -> Any | None:
    try:
        locator = page.locator(selector)
        first = getattr(locator, "first", None)
        if callable(first):
            locator = first()
        if await _is_visible(locator):
            return locator
    except Exception:  # noqa: BLE001
        return None
    return None


async def _is_visible(locator: Any) -> bool:
    is_visible = getattr(locator, "is_visible", None)
    if is_visible is None:
        return True
    return bool(await is_visible())


async def _click(locator: Any, timeout_ms: int) -> None:
    try:
        await locator.click(timeout=timeout_ms)
    except TypeError:
        await locator.click()


async def _wait_for_load_state(page: Any, timeout_ms: int) -> None:
    wait_for_load_state = getattr(page, "wait_for_load_state", None)
    if wait_for_load_state is None:
        return
    try:
        await wait_for_load_state("domcontentloaded", timeout=timeout_ms)
    except Exception:  # noqa: BLE001
        pass


async def _wait_for_dynamic_response_controls(page: Any, timeout_ms: int) -> None:
    wait_for_load_state = getattr(page, "wait_for_load_state", None)
    if wait_for_load_state is not None:
        try:
            await wait_for_load_state("networkidle", timeout=min(timeout_ms, 5_000))
        except Exception:  # noqa: BLE001
            pass
    await _wait_short(page)


async def _wait_short(page: Any) -> None:
    wait_for_timeout = getattr(page, "wait_for_timeout", None)
    if wait_for_timeout is None:
        await asyncio.sleep(0)
        return
    await wait_for_timeout(500)


async def _raise_if_manual_stop_needed(page: Any) -> None:
    page_text = await get_body_text(page)
    page_html = await get_page_content(page)
    url = str(getattr(page, "url", ""))
    if requires_manual_login(url, page_text):
        raise HhResponseStop(LOGIN_HINT)
    if requires_manual_check(url, page_text, page_html):
        raise HhResponseStop(
            "HH.ru \u043f\u0440\u043e\u0441\u0438\u0442 \u043f\u0440\u043e\u0439\u0442\u0438 \u0440\u0443\u0447\u043d\u0443\u044e \u043f\u0440\u043e\u0432\u0435\u0440\u043a\u0443 \u0438\u043b\u0438 \u043f\u043e\u043a\u0430\u0437\u044b\u0432\u0430\u0435\u0442 DDOS-GUARD. "
            "\u041f\u0440\u043e\u0439\u0434\u0438\u0442\u0435 \u043f\u0440\u043e\u0432\u0435\u0440\u043a\u0443 \u0447\u0435\u0440\u0435\u0437 `python -m scripts.hh_login` \u0438 \u043f\u043e\u0432\u0442\u043e\u0440\u0438\u0442\u0435 \u043e\u0442\u043a\u043b\u0438\u043a\u0438."
        )


async def _normalized_body_text(page: Any) -> str:
    return " ".join((await get_body_text(page)).lower().split())


def _contains_any(text: str, markers: tuple[str, ...]) -> bool:
    return any(marker.lower() in text for marker in markers)
