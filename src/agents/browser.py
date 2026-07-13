from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlparse

from pydantic_ai import Agent, ModelSettings, RunContext, Tool
from pydantic_ai.models.openai import OpenAIChatModel
from pydantic_ai.profiles.openai import OpenAIModelProfile
from pydantic_ai.providers.openai import OpenAIProvider
from pydantic_ai.usage import UsageLimits

from src.config import Settings

BROWSER_AGENT_INSTRUCTIONS = """
Ты управляешь браузером для основного Telegram-агента.
Работай только по задаче пользователя. Не выполняй платежи, покупки, отправку форм с личными
данными и необратимые действия.

Порядок работы:
1. Открой нужный сайт через open_url.
2. Используй inspect_page, чтобы увидеть текст страницы и доступные элементы.
3. Для кликов и ввода используй только element_ref из inspect_page.
4. После каждого перехода, клика или ввода снова вызывай inspect_page.
5. Когда задача выполнена, верни короткий итог на русском языке.

Если сайт недоступен, элемент не найден или достигнут лимит действий, честно сообщи об этом.
"""


@dataclass
class BrowserAgentDeps:
    page: Any
    allowed_domains: list[str]
    max_steps: int
    steps: int = 0
    element_refs: dict[int, str] = field(default_factory=dict)


class BrowserTaskRunner:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    async def run(self, task: str) -> str:
        try:
            from playwright.async_api import async_playwright
        except ImportError:
            return (
                "Браузерный инструмент недоступен: пакет Playwright не установлен. "
                "Установите зависимости и выполните `python -m playwright install chromium`."
            )

        try:
            async with async_playwright() as playwright:
                browser = await playwright.chromium.launch(
                    headless=self._settings.browser_headless,
                )
                context = await browser.new_context()
                page = await context.new_page()
                try:
                    deps = BrowserAgentDeps(
                        page=page,
                        allowed_domains=self._settings.browser_allowed_domains,
                        max_steps=self._settings.browser_max_steps,
                    )
                    agent = self._build_browser_agent()
                    result = await agent.run(
                        task,
                        deps=deps,
                        usage_limits=UsageLimits(
                            request_limit=self._settings.browser_max_steps + 2,
                            tool_calls_limit=self._settings.browser_max_steps + 2,
                        ),
                    )
                    return str(result.output).strip()
                finally:
                    await context.close()
                    await browser.close()
        except Exception as exc:  # noqa: BLE001
            return f"Не удалось выполнить браузерную задачу: {exc}"

    def _build_browser_agent(self) -> Agent[BrowserAgentDeps, str]:
        model = OpenAIChatModel(
            self._settings.openrouter_model,
            provider=OpenAIProvider(
                base_url=self._settings.openrouter_base_url,
                api_key=self._settings.openrouter_api_key.get_secret_value(),
            ),
            profile=OpenAIModelProfile(openai_chat_supports_max_completion_tokens=False),
        )

        return Agent[BrowserAgentDeps, str](
            model,
            deps_type=BrowserAgentDeps,
            output_type=str,
            instructions=BROWSER_AGENT_INSTRUCTIONS.strip(),
            model_settings=ModelSettings(
                temperature=0.1,
                max_tokens=self._settings.agent_max_output_tokens,
            ),
            tools=[
                Tool(open_url, takes_ctx=True),
                Tool(inspect_page, takes_ctx=True),
                Tool(click_element, takes_ctx=True),
                Tool(fill_element, takes_ctx=True),
            ],
        )


async def open_url(ctx: RunContext[BrowserAgentDeps], url: str) -> str:
    """Открыть URL в браузере."""
    if not _consume_step(ctx.deps):
        return _step_limit_message(ctx.deps)

    normalized_url = _normalize_url(url)
    if not _is_allowed_url(normalized_url, ctx.deps.allowed_domains):
        return f"URL запрещен настройками браузера: {normalized_url}"

    await ctx.deps.page.goto(normalized_url, wait_until="domcontentloaded", timeout=30_000)
    return f"Страница открыта: {ctx.deps.page.url}"


async def inspect_page(ctx: RunContext[BrowserAgentDeps]) -> str:
    """Прочитать страницу и вернуть видимые элементы для дальнейших действий."""
    if not _consume_step(ctx.deps):
        return _step_limit_message(ctx.deps)

    title = await ctx.deps.page.title()
    url = ctx.deps.page.url
    text = await _get_page_text(ctx.deps.page)
    elements = await _collect_elements(ctx.deps.page)
    ctx.deps.element_refs = {element["ref"]: element["selector"] for element in elements}

    rendered_elements = "\n".join(
        f"{element['ref']}. {element['kind']}: {element['label']}" for element in elements
    )
    if not rendered_elements:
        rendered_elements = "Нет видимых интерактивных элементов."

    return (
        f"URL: {url}\n"
        f"Заголовок: {title}\n\n"
        f"Текст страницы:\n{text[:4000]}\n\n"
        f"Элементы:\n{rendered_elements}"
    )


async def click_element(ctx: RunContext[BrowserAgentDeps], element_ref: int) -> str:
    """Кликнуть по элементу из inspect_page по его element_ref."""
    if not _consume_step(ctx.deps):
        return _step_limit_message(ctx.deps)

    selector = ctx.deps.element_refs.get(element_ref)
    if selector is None:
        return "Элемент не найден. Сначала вызови inspect_page и используй актуальный element_ref."

    await ctx.deps.page.locator(selector).first.click(timeout=10_000)
    await ctx.deps.page.wait_for_load_state("domcontentloaded", timeout=10_000)
    return f"Клик выполнен по element_ref={element_ref}. Текущий URL: {ctx.deps.page.url}"


async def fill_element(ctx: RunContext[BrowserAgentDeps], element_ref: int, value: str) -> str:
    """Заполнить поле ввода из inspect_page по его element_ref."""
    if not _consume_step(ctx.deps):
        return _step_limit_message(ctx.deps)

    selector = ctx.deps.element_refs.get(element_ref)
    if selector is None:
        return "Поле не найдено. Сначала вызови inspect_page и используй актуальный element_ref."

    await ctx.deps.page.locator(selector).first.fill(value, timeout=10_000)
    return f"Поле element_ref={element_ref} заполнено."


def _consume_step(deps: BrowserAgentDeps) -> bool:
    if deps.steps >= deps.max_steps:
        return False
    deps.steps += 1
    return True


def _step_limit_message(deps: BrowserAgentDeps) -> str:
    return f"Достигнут лимит браузерных действий: {deps.max_steps}."


def _normalize_url(url: str) -> str:
    value = url.strip()
    if not value.startswith(("http://", "https://")):
        return f"https://{value}"
    return value


def _is_allowed_url(url: str, allowed_domains: list[str]) -> bool:
    if not allowed_domains:
        return True
    hostname = (urlparse(url).hostname or "").lower()
    for domain in allowed_domains:
        normalized = domain.lower().removeprefix("https://").removeprefix("http://")
        normalized = normalized.strip("/")
        if normalized.startswith("*."):
            suffix = normalized[1:]
            if hostname.endswith(suffix):
                return True
        elif hostname == normalized or hostname.endswith(f".{normalized}"):
            return True
    return False


async def _get_page_text(page: Any) -> str:
    try:
        text = await page.locator("body").inner_text(timeout=5_000)
    except Exception:  # noqa: BLE001
        text = await page.content()
    return " ".join(text.split())


async def _collect_elements(page: Any) -> list[dict[str, Any]]:
    return await page.evaluate(
        """
        () => {
            const candidates = Array.from(document.querySelectorAll(
                'a, button, input, textarea, select, [role="button"], [role="link"]'
            ));
            const visible = candidates.filter((element) => {
                const style = window.getComputedStyle(element);
                const rect = element.getBoundingClientRect();
                return (
                    style.visibility !== 'hidden' &&
                    style.display !== 'none' &&
                    rect.width > 0 &&
                    rect.height > 0
                );
            }).slice(0, 80);

            return visible.map((element, index) => {
                const attr = `data-agent-ref-${index}`;
                element.setAttribute(attr, 'true');
                const tag = element.tagName.toLowerCase();
                const role = element.getAttribute('role') || '';
                const type = element.getAttribute('type') || '';
                const label = (
                    element.innerText ||
                    element.getAttribute('aria-label') ||
                    element.getAttribute('placeholder') ||
                    element.getAttribute('name') ||
                    element.getAttribute('value') ||
                    element.getAttribute('href') ||
                    tag
                ).trim().replace(/\\s+/g, ' ').slice(0, 160);
                const kind = type ? `${tag}[${type}]` : (role || tag);
                return {
                    ref: index,
                    selector: `[${attr}="true"]`,
                    kind,
                    label,
                };
            });
        }
        """
    )
