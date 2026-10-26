from __future__ import annotations

import pytest
from src.agents.hh.classification.negative_titles import (
    _CONFIRMED_TITLE_KEYS,
    _CONFIRMED_TITLES,
    is_confirmed_negative_ai_developer_title,
)
from src.agents.hh.classification.relevance import (
    HhHybridVacancyRelevanceClassifier,
    HhVacancyLlmBatchResult,
    HhVacancyLlmDecision,
)
from src.agents.hh.classification.rules import (
    _build_profile,
    _normalize_text,
    _script_decision,
    needs_description_for_ai_assistant_or_sysadmin,
    unrelated_ai_developer_title,
)
from src.agents.hh.shared.models import HhVacancy


def vacancy(title: str, number: int) -> HhVacancy:
    return HhVacancy(title=title, url=f"https://hh.ru/vacancy/{number}")


class FixedBatchAnalyzer:
    def __init__(self) -> None:
        self.calls: list[tuple[str, list[str], list[str | None]]] = []

    async def analyze(self, *, query: str, vacancies: list[HhVacancy]) -> HhVacancyLlmBatchResult:
        self.calls.append(
            (query, [item.title for item in vacancies], [item.description for item in vacancies])
        )
        return HhVacancyLlmBatchResult(
            decisions=[
                HhVacancyLlmDecision(index=index, relevant=True, reason="тестовое решение")
                for index in range(len(vacancies))
            ]
        )


class TitleAnalyzerSpy:
    def __init__(self) -> None:
        self.calls = 0

    async def analyze(self, *, query: str, vacancies: list[HhVacancy]) -> None:
        self.calls += 1
        raise AssertionError("LLM не должен вызываться")


def test_confirmed_title_normalization_preserved() -> None:
    title = "Стажер-разработчик C++ / Computer Vision (офис)"
    assert title in _CONFIRMED_TITLES
    assert is_confirmed_negative_ai_developer_title(
        "  СТАЖЁР-РАЗРАБОТЧИК   C++ / COMPUTER VISION (ОФИС)  "
    )
    assert not is_confirmed_negative_ai_developer_title(title + " — другая вакансия")


@pytest.mark.asyncio
async def test_all_confirmed_titles_skip_description_and_both_llm_stages() -> None:
    assert len(_CONFIRMED_TITLES) == 590
    assert len(_CONFIRMED_TITLE_KEYS) == len(_CONFIRMED_TITLES)
    assert "QA инженер (Python/AI)" in _CONFIRMED_TITLES
    analyzer = FixedBatchAnalyzer()
    title_analyzer = TitleAnalyzerSpy()
    loaded: list[str] = []

    async def load_description(item: HhVacancy) -> str:
        loaded.append(item.title)
        return "Описание"

    titles = [
        title
        for title in _CONFIRMED_TITLES
        if not needs_description_for_ai_assistant_or_sysadmin(query="AI разработчик", title=title)
    ]
    result = await HhHybridVacancyRelevanceClassifier(
        analyzer, title_analyzer=title_analyzer, description_loader=load_description
    ).classify(
        query="AI разработчик",
        vacancies=[vacancy(title, index) for index, title in enumerate(titles, 1)],
    )

    assert len(result) == len(titles)
    assert all(not item.relevant and item.method == "script" for item in result)
    assert loaded == []
    assert title_analyzer.calls == 0
    assert analyzer.calls == []


@pytest.mark.asyncio
async def test_confirmed_title_is_not_rejected_for_its_own_query() -> None:
    title = "Ассистент Генерального директора по аналитике и отчетности"
    result = await HhHybridVacancyRelevanceClassifier().classify(
        query=title, vacancies=[vacancy(title, 1)]
    )

    assert result[0].relevant is True
    assert result[0].method == "script"


@pytest.mark.asyncio
async def test_confirmed_frontend_title_remains_candidate_for_explicit_frontend_query() -> None:
    title = "Frontend-разработчик (AI Agent / SDLC Automation)"
    analyzer = FixedBatchAnalyzer()
    result = await HhHybridVacancyRelevanceClassifier(analyzer).classify(
        query="AI frontend разработчик", vacancies=[vacancy(title, 1)]
    )

    assert result[0].relevant is True


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "title",
    [
        "Продавец-кассир",
        "smm-специалист1",
        "SMM-менеджер123",
        "СММ специалист",
        "Бухгалтер первичного учета",
        "Агент по недвижимости",
        "Менеджер назначения встреч (телемаркетолог)",
        "Кредитный специалист",
        "Менеджер в отделение банка",
        "Консультант в отделение банка",
        "Руководитель сети отделений банка",
        "Менеджер по продажам B2B",
        "Regional Sales Manager",
        "Customer Support Specialist",
        "Customer Care Agent",
        "VIP Support Manager",
        "Супервайзер службы поддержки клиентов",
        "Оператор контакт-центра",
        "Руководитель отдела продаж B2B, AI решения",
        "Business Development Manager AI platform",
        "Рекрутер AI-команды",
        "Специалист по подбору персонала ML",
        "Офис-менеджер AI компании",
        "Менеджер по работе с клиентами AI-продукта",
        "Продавец-консультант нейросетевых устройств",
        "Риелтор AI агентства",
        "Менеджер по работе с недвижимостью",
        "Кредитный менеджер AI сервиса",
        "Финансовый консультант AI-компании",
        "Юрист по AI-продуктам",
        "Контент-креатор AI видео",
        "AI Content Creator",
        "Social Media Manager AI studio",
        "Копирайтер о нейросетях",
        "SEO-специалист AI сервиса",
        "Интернет-маркетолог нейросетевой студии",
        "  СММ--МЕНЕДЖЕР  AI-студии  ",
        "Продавец-кассёр AI товаров",
        "SMM",
        "SMM Lead / AI студия",
        "Преподаватель машинного обучения",
        "Teacher of AI tools",
        "Media Buying Operations Manager AI-студии",
        "Специалист по медиапланированию AI-кампаний",
        "Event-менеджер AI-конференции",
        "Community Lead нейросетевого клуба",
        "Специалист по работе с поставщиками AI-серверов",
        "Менеджер по закупкам AI-оборудования",
        "Видеооператор AI-контента",
        "Монтажёр коротких роликов",
        "Маркетолог AI-студии",
        "Руководитель отдела маркетинга и рекламы",
        "Операционный менеджер AI-компании",
        "Директор по производству и эксплуатации",
        "HR Business Partner AI-компании",
        "Логист AI-стартапа",
        "Руководитель отдела логистики",
        "Account Manager AI-сервиса",
        "Head of Customer Success AI-студии",
        "Графический дизайнер AI-баннеров",
        "Дизайнер одежды для AI-бренда",
        "PR-специалист AI-компании",
        "Менеджер по работе с блогерами AI-студии",
        "Косметолог AI-клиники",
        "Мастер лазерной эпиляции",
        "Менеджер банка AI-сервиса",
        "Главный риск-менеджер AI-банка",
        "Юрисконсульт AI-компании",
        "Product Owner в команду Ипотека / AI банк",
        "Продакт-менеджер СТМ",
        "Менеджер архитектурных проектов",
        "Project-менеджер в e-com",
        "Менеджер маркетплейса AI товаров",
        "Оператор маркетплейса Ozon",
        "Координатор учебного центра AI обучения",
        "Creative Producer AI-видео",
        "Affiliate Manager AI сервиса",
        "Менеджер по работе с партнёрами AI платформы",
        "Менеджер по внутренним коммуникациям AI компании",
        "Портфельный управляющий AI фонда",
        "Промоутер AI сервиса",
        "Медицинский представитель AI клиники",
        "Consumer Research Specialist AI",
        "SDR AI-сервиса",
        "Account Executive AI-продукта",
        "Head of Recruitment AI-компании",
        "Руководитель юридического отдела AI-стартапа",
        "Менеджер по аренде AI-офиса",
        "Тендерный стратег AI-проекта",
        "Руководитель офиса собственника AI-компании",
        "Администратор магазина AI-гаджетов",
        "Менеджер ВЭД AI-оборудования",
        "Финансовый контролёр AI-компании",
        "Редактор контентного портала про AI",
        "Ретушер AI-изображений",
        "User Acquisition Manager AI-продукта",
        "Менеджер по B2B-продажам AI-продукта",
        "Клиентский менеджер AI-компании",
        "Координатор по подбору персонала AI-команды",
        "Администратор в онлайн-школу по нейросетям",
        "Специалист по работе с китайскими поставщиками AI-серверов",
        "Lamoda маркетплейс менеджер",
        "Commercial director AI-фирмы",
        "2D Artist игровой студии",
        "Эксперт по монтажу вертикальных продающих Reels",
        "Креативный стратег контент-завода AI-канала",
        "Контент-стратег нейросетевого блога",
        "Главный архитектор проектов (ГАП)",
        "Ведущий архитектор (ПД, РД)",
    ],
)
async def test_ai_developer_unrelated_title_skips_description_and_llm(title: str) -> None:
    analyzer = FixedBatchAnalyzer()
    title_analyzer = TitleAnalyzerSpy()
    loaded: list[str] = []

    async def load_description(item: HhVacancy) -> str:
        loaded.append(item.title)
        return "Описание"

    result = await HhHybridVacancyRelevanceClassifier(
        analyzer, title_analyzer=title_analyzer, description_loader=load_description
    ).classify(query="AI разработчик", vacancies=[vacancy(title, 1)])

    assert result[0].relevant is False
    assert result[0].method == "script"
    assert result[0].reason
    assert loaded == []
    assert analyzer.calls == []
    assert title_analyzer.calls == 0


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("query", "title"),
    [
        ("AI разработчик", "SMM-специалист1 / Python-разработчик"),
        ("AI разработчик", "SMM-специалист1 по разметке данных"),
        ("Python разработчик", "smm-специалист1"),
        ("AI разработчик", "Кредитный специалист по AI-автоматизации"),
        ("AI разработчик", "Бухгалтер по автоматизации"),
        ("AI разработчик", "Разработчик систем для кассиров"),
        ("AI разработчик", "Инженер по автоматизации банковских отделений"),
        ("AI разработчик", "Специалист по разметке данных для банка"),
        ("AI разработчик", "Руководитель процесса выдачи кредитных продуктов"),
        ("AI разработчик", "Менеджер AI-продукта"),
        ("AI разработчик", "SMM-специалист1 по AI-автоматизации"),
        ("AI разработчик", "Customer Support Automation Engineer"),
        ("AI разработчик", "Technical Support Manager"),
        ("AI разработчик", "Разработчик сервиса поддержки клиентов"),
        ("Python разработчик", "Продавец-кассир"),
        ("Python разработчик", "Customer Support Specialist"),
        ("AI разработчик", "Разработчик систем для отдела продаж"),
        ("AI разработчик", "Инженер интеграции AI для рекрутинга"),
        ("AI разработчик", "AI-аналитик клиентской поддержки"),
        ("AI разработчик", "Технический маркетолог AI-продукта"),
        ("AI разработчик", "Product Marketing Manager AI SaaS"),
        ("AI разработчик", "Разработчик ПО для кассиров и риелторов"),
        ("AI разработчик", "Аналитик финансовых данных для AI"),
        ("AI разработчик", "Инженер автоматизации контент-маркетинга"),
    ],
)
async def test_unrelated_title_rule_keeps_ambiguous_and_non_ai_queries(
    query: str, title: str
) -> None:
    analyzer = FixedBatchAnalyzer()
    loaded: list[str] = []

    async def load_description(item: HhVacancy) -> str:
        loaded.append(item.title)
        return "Описание"

    result = await HhHybridVacancyRelevanceClassifier(
        analyzer, description_loader=load_description
    ).classify(query=query, vacancies=[vacancy(title, 1)])

    assert loaded == [title]
    assert analyzer.calls == [(query, [title], ["Описание"])]
    assert result[0].method == "llm"


@pytest.mark.parametrize(
    "query",
    [
        "AI разработчик",
        "ML developer",
        "LLM разработчик",
        "RAG разработчик",
        "разработчик автоматизации",
    ],
)
def test_unrelated_title_rule_applies_to_ai_developer_queries(query: str) -> None:
    decision = _script_decision(query=query, title="Юрист по договорам AI-продукта")
    assert decision is not None
    assert decision["relevant"] is False
    assert decision["method"] == "script"


def test_unrelated_title_rule_does_not_apply_to_ai_without_developer_role() -> None:
    assert _script_decision(query="AI", title="Юрист") is None


@pytest.mark.parametrize(
    "title",
    [
        "SMM / разработчик ботов",
        "Преподаватель / разработчик учебной платформы",
        "Инженер по AI-автоматизации рекламы",
        "Разработчик платформы для event-менеджеров",
        "Аналитик закупок",
        "Разработчик инструментов для видеооператоров",
        "Маркетолог AI-продукта",
        "Product Marketing Manager (B2B SaaS)",
        "Инженер по автоматизации операционных процессов",
        "AI Operations Manager",
        "Prompt Engineering Mentor",
        "HR-менеджер / разработчик HR-системы",
        "Аналитик транспортной логистики",
        "Account Manager / Инженер AI-интеграций",
        "Графический дизайнер / разработчик AI-интерфейсов",
        "PR-специалист по автоматизации коммуникаций",
        "Разработчик системы для косметологов",
        "Врач рентгенолог-разметчик",
        "Риск-аналитик AI-моделей",
        "AI Product Manager",
        "Product Owner AI-платформы",
        "Project Manager AI-интеграции",
        "Разработчик API маркетплейса",
        "Бизнес-ассистент по AI-автоматизации",
        "Creative Producer / AI Developer",
        "Affiliate Manager / разработчик партнерского API",
        "Менеджер по внутренним коммуникациям и AI-автоматизации",
        "Аналитик инвестиционного фонда",
        "Инженер по AI-автоматизации промоакций",
        "AI Research Scientist",
        "SDR Engineer AI systems",
        "Разработчик инструментов для рекрутинга",
        "Разработчик юридической платформы",
        "AI-аналитик недвижимости",
        "AI-инженер тендерной автоматизации",
        "Executive Assistant / AI Developer",
        "Разработчик учётной системы для магазинов",
        "Инженер AI-автоматизации ВЭД",
        "Финансовый аналитик AI",
        "Разработчик редактора контентного портала",
        "Art Director / AI Developer",
        "Head of ML-SEO / SEO Lead (Senior+)",
        "Разработчик AI CRM для клиентских менеджеров",
        "Координатор по подбору персонала / AI-разработчик",
        "Администратор онлайн-школы / AI-интегратор",
        "Разработчик сервиса для китайских поставщиков",
        "Инженер AI-автоматизации маркетплейса",
        "Commercial director / AI Developer",
        "2D AI Artist",
        "Автор / Редактор / Разработчик AI-инструментов",
        "Project Manager (iGaming)",
        "Проджект-менеджер интернет-магазина",
        "Разработчик персонального AI-ассистента",
        "Персональный ассистент / AI-интегратор",
        "Контент-стратег по AI-автоматизации",
        "AI Architect/Enterprise Architect",
        "Ведущий архитектор AI-платформы",
        "IT-тренер",
        "GEO (Generative Engine Optimization) specialist",
        "Buxgalter",
        "Media byer FB / Медиабайер",
    ],
)
def test_new_groups_keep_technical_or_ambiguous_titles_for_further_analysis(title: str) -> None:
    profile = _build_profile(title)
    assert (
        unrelated_ai_developer_title(
            normalized_title=_normalize_text(title),
            technologies=profile.technologies,
            roles=profile.roles,
        )
        is None
    )


def test_prompt_engineering_mentor_is_not_rejected_by_script() -> None:
    assert not is_confirmed_negative_ai_developer_title("Prompt Engineering Mentor")
    assert _script_decision(query="AI разработчик", title="Prompt Engineering Mentor") is None


@pytest.mark.parametrize("title", ["AI-креатор", "ИИ-креатор"])
def test_ai_creators_are_left_for_further_analysis(title: str) -> None:
    assert not is_confirmed_negative_ai_developer_title(title)
    assert _script_decision(query="AI разработчик", title=title) is None


@pytest.mark.parametrize(
    "title",
    [
        "AI-инженер",
        "Разработчик AI-агентов",
        "Бизнес-ассистент / ассистент руководителя",
        "Системный администратор",
        "QA-разработчик AI",
        "Разработчик 1С AI",
        "Менеджер по продажам AI-продукта",
    ],
)
def test_equivalent_ai_queries_make_same_script_decision(title: str) -> None:
    decisions = [
        _script_decision(query=query, title=title)
        for query in ("AI инженер", "ИИ инженер", "AI разработчик", "AI автоматизатор")
    ]
    assert decisions == [decisions[0]] * 4


@pytest.mark.parametrize(
    "title",
    [
        "Senior Executive Assistant / Бизнес-ассистент в технологическую компанию",
        "Бизнес-ассистент / ассистент руководителя",
        "Системный администратор",
        "QA-разработчик AI",
        "Разработчик 1С AI",
    ],
)
def test_ambiguous_ai_titles_are_not_decided_by_script(title: str) -> None:
    assert _script_decision(query="AI инженер", title=title) is None
