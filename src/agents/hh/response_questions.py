"""Совместимые импорты для обработки вопросов HH."""

from src.agents.hh.response.interaction.forms import fill_question_answer_form
from src.agents.hh.response.interaction.helpers import (
    QUESTION_ANSWER_FAILURE_REASON,
    QUESTION_OPTION_MISMATCH_REASON,
    QUESTION_TEXT_FIELD_MISMATCH_REASON,
    UNSUPPORTED_QUESTION_FORM_REASON,
)
from src.agents.hh.response.interaction.models import (
    HhQuestionAnswer,
    HhQuestionAnswerGenerator,
    HhQuestionAnswers,
    LlmHhQuestionAnswerGenerator,
    build_hh_question_answer_generator,
)
from src.agents.hh.response.interaction.prompt import (
    QUESTION_ANSWER_INSTRUCTIONS,
    build_question_answer_prompt,
)

__all__ = [
    "QUESTION_ANSWER_INSTRUCTIONS",
    "QUESTION_ANSWER_FAILURE_REASON",
    "QUESTION_OPTION_MISMATCH_REASON",
    "QUESTION_TEXT_FIELD_MISMATCH_REASON",
    "UNSUPPORTED_QUESTION_FORM_REASON",
    "HhQuestionAnswer",
    "HhQuestionAnswers",
    "HhQuestionAnswerGenerator",
    "LlmHhQuestionAnswerGenerator",
    "build_hh_question_answer_generator",
    "build_question_answer_prompt",
    "fill_question_answer_form",
]
