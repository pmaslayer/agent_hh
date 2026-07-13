from __future__ import annotations

from pydantic_ai import Agent, ModelSettings, Tool
from pydantic_ai.models.openai import OpenAIChatModel
from pydantic_ai.profiles.openai import OpenAIModelProfile
from pydantic_ai.providers.openai import OpenAIProvider

from src.agents.browser import BrowserTaskRunner
from src.agents.schemas import AgentDependencies
from src.config import Settings

AGENT_INSTRUCTIONS = """
Ты AI-ассистент в Telegram.
Отвечай по-русски, если пользователь не просит другой язык.
Пиши ясно, коротко и по делу.
Если не хватает данных, задай один уточняющий вопрос.
Не выдумывай факты и честно говори, когда не знаешь ответ.
Если для ответа нужно открыть сайт, проверить актуальную информацию, нажать кнопку на странице
или заполнить форму, используй браузерный инструмент.
Не пиши, что действие в браузере выполнено, если инструмент вернул ошибку.
"""


def build_agent(settings: Settings) -> Agent[AgentDependencies, str]:
    model = OpenAIChatModel(
        settings.openrouter_model,
        provider=OpenAIProvider(
            base_url=settings.openrouter_base_url,
            api_key=settings.openrouter_api_key.get_secret_value(),
        ),
        profile=OpenAIModelProfile(openai_chat_supports_max_completion_tokens=False),
    )
    tools = []
    if settings.browser_agent_enabled:
        browser_runner = BrowserTaskRunner(settings)

        async def use_browser(task: str) -> str:
            """Открыть браузер и выполнить задачу на сайте."""
            return await browser_runner.run(task)

        tools.append(
            Tool(
                use_browser,
                takes_ctx=False,
                name="use_browser",
                description=(
                    "Открывает браузер и выполняет задачу на сайте. Используй, когда нужно "
                    "посетить веб-страницу, найти актуальные данные, нажать элементы или "
                    "заполнить форму."
                ),
            )
        )

    return Agent[AgentDependencies, str](
        model,
        deps_type=AgentDependencies,
        output_type=str,
        instructions=AGENT_INSTRUCTIONS.strip(),
        model_settings=ModelSettings(
            temperature=settings.agent_temperature,
            max_tokens=settings.agent_max_output_tokens,
        ),
        tools=tools,
    )
