from __future__ import annotations

import asyncio
from typing import Protocol

from pydantic import BaseModel, ConfigDict, Field, field_validator
from pydantic_ai import Agent, ModelSettings

from src.agents.llm import build_openrouter_model
from src.config import Settings

LLM_ANALYSIS_FAILURE_REASON = "не удалось выполнить LLM-анализ"

MATCH_INSTRUCTIONS = """
Ты помогаешь решить, стоит ли откликаться на вакансию HH.
Верни только структурированный ответ.

Порядок решения:
1. Сначала определи, является ли вакансия AI-ролевой.
2. Если это AI-роль, язык программирования не фильтрует вакансию.
3. Если это обычная backend/developer/software engineer роль, проверь совпадение
   основного языка вакансии с языком из резюме.
4. Опыт, образование и грейд не используй как причину отказа.
5. DevOps, SRE, DBA и QA Automation не считай подходящими только из-за слова
   Engineer или упоминания Python.

Правила respond=true:
- Вакансия про AI-инженерию, AI-разработку, LLM, RAG, AI-агентов,
  AI-интеграции, ML/LLM-прототипы или автоматизацию через AI.
- AI-автоматизация бизнес-процессов подходит, только если там есть разработка,
  интеграции, LLM/RAG/агенты или прототипирование, а не просто использование
  ChatGPT как пользовательского инструмента.
- Вакансия про backend-разработку или обычную роль developer/software engineer,
  и основной язык программирования вакансии есть в резюме.
- Сейчас основной язык в резюме: Python. Для обычных backend/developer/software
  engineer вакансий в тексте вакансии должен быть Python.

Правила respond=false:
- Backend/developer/software engineer вакансия явно требует другой основной язык
  и не является AI-ролевой: C++, Java, C#, Go, PHP, Ruby, 1C, Kotlin, Swift.
- Frontend-only JavaScript/TypeScript вакансия без AI-разработки.
- Отдельные специальности, даже если там встречается Python: DevOps, SRE, DBA,
  QA Automation, системное администрирование, инфраструктурная эксплуатация,
  безопасность, чистое тестирование.
- Неразработческие роли: продажи, HR, маркетинг, продюсер, преподаватель,
  аналитик без разработки, менеджер без практического кодинга/AI-интеграций.

- Если данных мало, но нет явного конфликта с правилами выше, выбирай respond=true.
- reason пиши коротко по-русски, без пересказа полного текста вакансии.
""".strip()


class HhVacancyMatchDecision(BaseModel):
    model_config = ConfigDict(extra="forbid")

    respond: bool
    reason: str = Field(min_length=1)
    confidence: float | None = Field(default=None, ge=0, le=1)

    @field_validator("reason")
    @classmethod
    def normalize_reason(cls, value: str) -> str:
        return " ".join(value.split())


class HhVacancyAnalyzer(Protocol):
    async def analyze(self, *, resume_text: str, vacancy_text: str) -> HhVacancyMatchDecision: ...


class LlmHhVacancyAnalyzer:
    def __init__(self, settings: Settings) -> None:
        self._agent = Agent[None, HhVacancyMatchDecision](
            build_openrouter_model(settings),
            output_type=HhVacancyMatchDecision,
            instructions=MATCH_INSTRUCTIONS,
            model_settings=ModelSettings(
                temperature=0,
                max_tokens=settings.agent_max_output_tokens,
            ),
        )
        self._timeout_seconds = settings.agent_request_timeout_seconds

    async def analyze(self, *, resume_text: str, vacancy_text: str) -> HhVacancyMatchDecision:
        prompt = build_match_prompt(resume_text=resume_text, vacancy_text=vacancy_text)
        result = await asyncio.wait_for(
            self._agent.run(prompt),
            timeout=self._timeout_seconds,
        )
        output = result.output
        if isinstance(output, HhVacancyMatchDecision):
            return output
        return HhVacancyMatchDecision.model_validate(output)


def build_hh_vacancy_analyzer(settings: Settings) -> HhVacancyAnalyzer:
    return LlmHhVacancyAnalyzer(settings)


def build_match_prompt(*, resume_text: str, vacancy_text: str) -> str:
    return "\n\n".join(
        [
            "Резюме кандидата:",
            resume_text.strip(),
            "Текст вакансии:",
            vacancy_text.strip(),
        ]
    )
