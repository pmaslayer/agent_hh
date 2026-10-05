from __future__ import annotations

from pydantic_ai.models.fallback import FallbackModel
from pydantic_ai.models.openai import OpenAIChatModel
from pydantic_ai.profiles.openai import OpenAIModelProfile
from pydantic_ai.providers.openai import OpenAIProvider

from src.config import Settings


def build_openrouter_model(settings: Settings) -> OpenAIChatModel | FallbackModel:
    primary_model = build_openai_chat_model(settings, settings.openrouter_model)
    if (
        not settings.openrouter_fallback_model
        or settings.openrouter_fallback_model == settings.openrouter_model
    ):
        return primary_model
    fallback_model = build_openai_chat_model(settings, settings.openrouter_fallback_model)
    return FallbackModel(primary_model, fallback_model)


def build_openai_chat_model(settings: Settings, model_name: str) -> OpenAIChatModel:
    return OpenAIChatModel(
        model_name,
        provider=OpenAIProvider(
            base_url=settings.openrouter_base_url,
            api_key=settings.openrouter_api_key.get_secret_value(),
        ),
        profile=OpenAIModelProfile(openai_chat_supports_max_completion_tokens=False),
    )
