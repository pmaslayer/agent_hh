from __future__ import annotations

from pydantic_ai import Agent, ModelSettings, Tool, ToolOutput
from pydantic_ai.models.fallback import FallbackModel
from pydantic_ai.models.openai import OpenAIChatModel
from pydantic_ai.profiles.openai import OpenAIModelProfile
from pydantic_ai.providers.openai import OpenAIProvider

from src.agents.browser import BrowserTaskRunner
from src.agents.hh import respond_hh_vacancies_from_file as run_hh_response
from src.agents.hh import search_hh_vacancies as run_hh_search
from src.agents.schemas import AgentDependencies
from src.config import Settings

AGENT_INSTRUCTIONS = """
Ты AI-ассистент в Telegram.
Отвечай по-русски, если пользователь не просит другой язык.
Пиши ясно, коротко и по делу.
Если не хватает данных, задай один уточняющий вопрос.
Не выдумывай факты и честно говори, когда не знаешь ответ.

Если пользователь просит найти вакансии на hh.ru, заверши ответ через search_hh_vacancies.
Это финальный способ вернуть пользователю список вакансий: не пересказывай и не дополняй результат
после выполнения search_hh_vacancies.

Если пользователь просит откликнуться на вакансии из уже созданного markdown-файла HH,
заверши ответ через respond_hh_vacancies_from_file.
Используй этот инструмент, когда пользователь дал полный путь,
относительный путь или просто имя markdown-отчёта,
наприме `vacancy/2026.07.17_19-19_python.md` или `2026.07.18_00-18_python_разработчик.md`.
Не требуй полный путь вручную: если дано только имя файла, инструмент сам проверит папку `vacancy/`.
Не используй его для поиска вакансий и не пытайся выбирать резюме,
писать сопроводительные письма или проходить дополнительные формы.

Для search_hh_vacancies заполняй необязательные параметры только при явной просьбе пользователя:
- area только при явном регионе, например "в Москве" или "по России".
- experience только при явном стаже HH-формата: "без опыта", "1-3 года", "3-6 лет", "более 6 лет".
- only_remote только при явном запросе удаленной работы.
- published_period только при явном периоде публикации: "за сутки" -> "day",
  "за три дня" -> "three_days", "за неделю" -> "week", "за всё время" -> "all_time".
  Если период не указан, оставляй пустым.
- limit: если пользователь явно указал число вакансий, передавай это число. Если просит
  "все вакансии", "весь список", "до конца выдачи" или похожее, передавай строку
  "all". Если числа и просьбы найти все нет, оставляй пустым.
Не выводи area, experience, only_remote, published_period или limit из общего контекста вакансии;
слова вроде middle оставляй в query.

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
    output_type: type[str] | list[object] = str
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
            published_period: str | int | None = None,
            limit: int | str | None = None,
        ) -> str:
            """Найти вакансии на hh.ru через сохраненную браузерную сессию."""
            return await run_hh_search(
                query,
                area=area,
                only_remote=only_remote,
                experience=experience,
                published_period=published_period,
                limit=limit,
                settings=settings,
            )

        async def respond_hh_vacancies_from_file(report_path: str) -> str:
            """Откликнуться на вакансии HH.ru из сохраненного markdown-отчета."""
            return await run_hh_response(report_path, settings=settings)

        output_type = [
            str,
            ToolOutput(
                search_hh_vacancies,
                name="search_hh_vacancies",
                description=(
                    "Ищет вакансии на hh.ru через сохраненный профиль браузера и возвращает "
                    "готовый список вакансий. Используй для запросов про вакансии HH или hh.ru. "
                    "Поддерживает query, area, only_remote, "
                    "experience, published_period и limit. Необязательные "
                    "поля area, only_remote, experience, published_period и limit "
                    "оставляй пустыми, если пользователь явно "
                    "не попросил такой фильтр. Для периода публикации "
                    'передавай published_period="day", "three_days", '
                    '"week" или "all_time". Для просьбы найти все '
                    "вакансии "
                    'или пройти до конца выдачи передавай limit="all".'
                ),
            ),
            ToolOutput(
                respond_hh_vacancies_from_file,
                name="respond_hh_vacancies_from_file",
                description=(
                    "Откликается на вакансии HH.ru из уже сохранённого markdown-файла отчёта. "
                    "Используй, когда пользователь просит откликнуться по готовому "
                    "`.md` файлу и передал полный путь, "
                    "относительный путь или имя файла из `vacancy/`. "
                    "Инструмент безопасно пропускает вакансии, "
                    "где HH просит выбрать резюме, "
                    "написать письмо, "
                    "пройти тест, ответить на вопросы или заполнить форму."
                ),
            ),
        ]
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
        output_type=output_type,
        instructions=AGENT_INSTRUCTIONS.strip(),
        model_settings=ModelSettings(
            temperature=settings.agent_temperature,
            max_tokens=settings.agent_max_output_tokens,
        ),
        tools=tools,
    )
