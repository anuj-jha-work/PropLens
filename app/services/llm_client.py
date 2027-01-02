import logging
import time
from functools import lru_cache
from typing import TypeVar, cast

from google import genai
from google.genai import types
from google.genai.errors import APIError
from httpx import HTTPError
from pydantic import BaseModel, ValidationError

from app.config import get_settings

logger = logging.getLogger(__name__)
ModelT = TypeVar("ModelT", bound=BaseModel)
_UNSUPPORTED_SCHEMA_FIELDS = {"default", "minLength", "maxLength"}


def _gemini_json_schema(model: type[BaseModel]) -> dict[str, object]:
    """Send the JSON Schema subset Gemini accepts; validate strictly on return."""
    original = model.model_json_schema()
    definitions = original.get("$defs", {})

    def clean(value: object) -> object:
        if isinstance(value, list):
            return [clean(item) for item in value]
        if isinstance(value, dict):
            reference = value.get("$ref")
            if isinstance(reference, str) and reference.startswith("#/$defs/"):
                return clean(definitions[reference.removeprefix("#/$defs/")])
            return {
                key: clean(item)
                for key, item in value.items()
                if key not in _UNSUPPORTED_SCHEMA_FIELDS and key != "$defs"
            }
        return value

    return cast(dict[str, object], clean(original))


class LLMError(RuntimeError):
    pass


class GeminiStructuredClient:
    def __init__(self, api_key: str, model: str, timeout_seconds: float) -> None:
        self.model = model
        self.client = genai.Client(
            api_key=api_key,
            http_options=types.HttpOptions(timeout=int(timeout_seconds * 1000)),
        )

    def generate(self, schema: type[ModelT], prompt: str, *, use_schema: bool = True) -> ModelT:
        failure: Exception | None = None
        for attempt in range(2):
            try:
                response = self.client.models.generate_content(
                    model=self.model,
                    contents=prompt,
                    config=types.GenerateContentConfig(
                        response_mime_type="application/json",
                        response_json_schema=_gemini_json_schema(schema) if use_schema else None,
                    ),
                )
            except (APIError, HTTPError, TimeoutError, ConnectionError, ValueError) as error:
                failure = error
            else:
                try:
                    if not response.text:
                        raise ValueError("The model returned an empty response")
                    return schema.model_validate_json(response.text)
                except (ValidationError, ValueError) as error:
                    failure = error

            if attempt == 0:
                error_hint = None
                error_code = None
                error_status = None
                if isinstance(failure, APIError):
                    error_code = failure.code
                    error_status = failure.status
                    message = (failure.message or "").casefold()
                    if "api key" in message or "api_key" in message:
                        error_hint = "api_key"
                    elif "schema" in message:
                        error_hint = "schema"
                    elif "model" in message:
                        error_hint = "model"
                    elif "billing" in message or "free tier" in message:
                        error_hint = "billing"
                    elif "quota" in message or "rate limit" in message:
                        error_hint = "quota"
                logger.warning(
                    "llm_request_retry",
                    extra={
                        "attempt": 1,
                        "error_type": type(failure).__name__,
                        "error_code": error_code,
                        "error_status": error_status,
                        "error_hint": error_hint,
                    },
                )
                time.sleep(0.2)
        raise LLMError("Structured LLM request failed after one retry") from failure


@lru_cache
def get_llm_client() -> GeminiStructuredClient | None:
    settings = get_settings()
    if settings.llm_provider.lower() != "gemini" or not settings.gemini_api_key:
        return None
    try:
        return GeminiStructuredClient(
            api_key=settings.gemini_api_key.get_secret_value(),
            model=settings.gemini_model,
            timeout_seconds=settings.llm_timeout_seconds,
        )
    except (APIError, HTTPError, TimeoutError, ConnectionError, ValueError) as error:
        logger.error(
            "llm_client_initialization_failed",
            extra={"error_type": type(error).__name__},
        )
        raise LLMError("Could not initialize the configured LLM client") from error
