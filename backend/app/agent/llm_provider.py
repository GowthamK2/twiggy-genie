
from typing import Literal

from langchain_core.language_models.chat_models import (
    BaseChatModel,
)
from langchain_google_genai import (
    ChatGoogleGenerativeAI,
)
from langchain_groq import ChatGroq

from backend.app.core.config import (
    Settings,
    get_settings,
)

ProviderName = Literal["groq", "gemini"]


class LLMConfigurationError(ValueError):
    """Invalid LLM provider configuration."""


def validate_api_key(
    api_key: str,
    provider: str,
) -> str:
    value = api_key.strip()

    invalid_values = {
        "",
        "CHANGE_ME",
        "YOUR_GROQ_API_KEY",
        "YOUR_GEMINI_API_KEY",
    }

    if value in invalid_values:
        raise LLMConfigurationError(
            f"{provider} API key is not configured"
        )

    return value


def validate_model_name(
    model_name: str,
    provider: str,
) -> str:
    value = model_name.strip()

    if not value:
        raise LLMConfigurationError(
            f"{provider} model is not configured"
        )

    return value


def create_groq_llm(
    settings: Settings,
) -> BaseChatModel:

    api_key = validate_api_key(
        settings.groq_api_key.get_secret_value(),
        "Groq",
    )

    model_name = validate_model_name(
        settings.groq_model,
        "Groq",
    )

    return ChatGroq(
        model=model_name,
        api_key=api_key,
        temperature=settings.llm_temperature,
        timeout=settings.llm_timeout_seconds,
        max_retries=0,
    )


def create_gemini_llm(
    settings: Settings,
) -> BaseChatModel:

    api_key = validate_api_key(
        settings.gemini_api_key.get_secret_value(),
        "Gemini",
    )

    model_name = validate_model_name(
        settings.gemini_model,
        "Gemini",
    )

    return ChatGoogleGenerativeAI(
        model=model_name,
        api_key=api_key,
        temperature=settings.llm_temperature,
        timeout=settings.llm_timeout_seconds,
        max_retries=0,
        vertexai=False,
    )


def create_llm(
    provider: ProviderName | None = None,
    *,
    settings: Settings | None = None,
) -> BaseChatModel:

    configuration = (
        settings
        if settings is not None
        else get_settings()
    )

    selected_provider = (
        provider
        if provider is not None
        else configuration.llm_provider
    )

    if selected_provider == "groq":
        return create_groq_llm(
            configuration
        )

    if selected_provider == "gemini":
        return create_gemini_llm(
            configuration
        )

    raise LLMConfigurationError(
        "Unsupported LLM provider"
    )
