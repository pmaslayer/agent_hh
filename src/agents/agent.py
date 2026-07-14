from __future__ import annotations

from pydantic_ai import Agent, ModelSettings, Tool
from pydantic_ai.models.fallback import FallbackModel
from pydantic_ai.models.openai import OpenAIChatModel
from pydantic_ai.profiles.openai import OpenAIModelProfile
from pydantic_ai.providers.openai import OpenAIProvider

from src.agents.browser import BrowserTaskRunner
from src.agents.hh import search_hh_vacancies as run_hh_search
from src.agents.schemas import AgentDependencies
from src.config import Settings

AGENT_INSTRUCTIONS = """
Ты AI-ассистент в Telegram.
Отвечай по-русски, если пользователь не просит другой язык.
Пиши ясно, коротко и по делу.
Если не хватает данных, задай один уточняющий вопрос.
Не выдумывай факты и честно говори, когда не знаешь ответ.
Если пользователь просит найти вакансии на hh.ru, используй специальный инструмент
search_hh_vacancies.
Для search_hh_vacancies заполняй необязательные параметры только при явной просьбе пользователя:
- area только при явном регионе, например "в Москве" или "по России".
- experience только при явном стаже HH-формата: "без опыта", "1-3 года", "3-6 лет", "более 6 лет".
- only_remote только при явном запросе удаленной работы.
- limit только при явно указанном числе вакансий.
Не выводи area, experience, only_remote или limit из общего контекста вакансии;
слова вроде middle оставляй в query.
После ответа search_hh_vacancies показывай пользователю только реальные вакансии из результата
инструмента. Не добавляй обобщающие строки, вакансии без ссылки и не меняй число вакансий
без явной просьбы пользователя.
Если для другого ответа нужно открыть сайт, проверить актуальную информацию,
нажать кнопку на странице или заполнить форму, используй браузерный инструмент.
Не пиши, что действие в браузере выполнено, если инструмент вернул ошибку.
"""


def _build_model(settings: Settings) -> OpenAIChatModel | FallbackModel:
    primary_model = _build_openai_chat_model(settings, settings.openrouter_model)
    if not settings.openrouter_fallback_model:
        return primary_model
    fallback_model = _build_openai_chat_model(settings, settings.openrouter_fallback_model)
    return FallbackModel(primary_model, fallback_model)


def _build_openai_chat_model(settings: Settings, model_name: str) -> OpenAIChatModel:
    return OpenAIChatModel(
        model_name,
        provider=OpenAIProvider(
            base_url=settings.openrouter_base_url,
            api_key=settings.openrouter_api_key.get_secret_value(),
        ),
        profile=OpenAIModelProfile(openai_chat_supports_max_completion_tokens=False),
    )


def build_agent(settings: Settings) -> Agent[AgentDependencies, str]:
    model = _build_model(settings)
    tools = []
    if settings.browser_agent_enabled:
        browser_runner = BrowserTaskRunner(settings)

        async def use_browser(task: str) -> str:
            """Открыть браузер и выполнить задачу на сайте."""
            return await browser_runner.run(task)

        async def search_hh_vacancies(
            query: str,
            area: str | None = None,
            only_remote: bool | None = None,
            experience: str | None = None,
            limit: int | None = None,
        ) -> str:
            """Найти вакансии на hh.ru через сохраненную браузерную сессию."""
            return await run_hh_search(
                query,
                area=area,
                only_remote=only_remote,
                experience=experience,
                limit=limit,
                settings=settings,
            )

        tools.append(
            Tool(
                search_hh_vacancies,
                takes_ctx=False,
                name="search_hh_vacancies",
                description=(
                    "Ищет вакансии на hh.ru через сохраненный профиль браузера. Используй для "
                    "запросов про вакансии HH или hh.ru. Поддерживает query, area, only_remote, "
                    "experience и limit. Необязательные поля area, only_remote, experience и limit "
                    "оставляй пустыми, если пользователь явно не попросил такой фильтр. "
                    "Не добавляй вакансии без ссылки и обобщающие строки сверх результата "
                    "инструмента."
                ),
            )
        )
        tools.append(
            Tool(
                use_browser,
                takes_ctx=False,
                name="use_browser",
                description=(
                    "Открывает браузер и выполняет задачу на сайте. Используй, когда нужно "
                    "посетить веб-страницу, найти актуальные данные, нажать элементы или "
                    "заполнить форму, кроме стандартного поиска вакансий на hh.ru."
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
