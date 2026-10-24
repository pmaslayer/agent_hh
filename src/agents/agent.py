from __future__ import annotations

from pydantic_ai import Agent, ModelSettings, RunContext, Tool, ToolOutput

from src.agents.browser import BrowserTaskRunner
from src.agents.hh import respond_hh_vacancies_from_file as run_hh_response
from src.agents.hh import search_hh_vacancies as run_hh_search
from src.agents.llm import build_openrouter_model
from src.agents.schemas import AgentDependencies
from src.config import Settings

AGENT_INSTRUCTIONS = """
Ты AI-ассистент в Telegram.
Отвечай по-русски, если пользователь не просит другой язык.
Пиши ясно, коротко и по делу.
Если не хватает данных, задай один уточняющий вопрос.
Не выдумывай факты и честно говори, когда не знаешь ответ.

Для поиска вакансий на hh.ru используй search_hh_vacancies.
Для откликов по готовому отчёту HH используй respond_hh_vacancies_from_file.
Для остальных задач с сайтами используй use_browser.
"""


def build_agent(settings: Settings) -> Agent[AgentDependencies, str]:
    model = build_openrouter_model(settings)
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
            """Найти вакансии на hh.ru и прикрепить релевантный и нерелевантный отчёты."""
            return await run_hh_search(
                query,
                area=area,
                only_remote=only_remote,
                experience=experience,
                published_period=published_period,
                limit=limit,
                settings=settings,
            )

        async def respond_hh_vacancies_from_file(
            ctx: RunContext[AgentDependencies], report_path: str
        ) -> str:
            """Откликнуться на вакансии HH.ru из сохранённого markdown-отчёта."""
            return await run_hh_response(
                report_path,
                settings=settings,
                on_manual_check=ctx.deps.manual_check_notifier,
            )

        output_type = [
            str,
            ToolOutput(
                search_hh_vacancies,
                name="search_hh_vacancies",
                description=(
                    "Ищет вакансии на hh.ru через сохраненный профиль браузера, оценивает названия "
                    "и прикладывает два Markdown-отчёта: relevant и irrelevant. Используй для "
                    "запросов про вакансии HH или hh.ru. "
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
                    "относительный путь или имя файла из `logs/reports/`. "
                    "Инструмент заполняет сопроводительное письмо "
                    "и текстовые вопросы работодателя. "
                    "Он безопасно пропускает вакансии, где HH просит выбрать резюме, "
                    "пройти тест или заполнить нетекстовую форму."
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
