from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql+psycopg://proplens:proplens@localhost:5432/proplens"
    gemini_api_key: SecretStr | None = None
    llm_provider: Literal["gemini", "fallback"] = "gemini"
    gemini_model: str = "gemini-2.0-flash"
    llm_timeout_seconds: float = Field(default=8.0, gt=0, le=60)
    embedding_model: str = "sentence-transformers/all-MiniLM-L6-v2"
    embedding_dimension: Literal[384] = 384
    log_level: str = "INFO"

    @field_validator("gemini_api_key", mode="before")
    @classmethod
    def empty_api_key_is_unset(cls, value: object) -> object:
        return None if isinstance(value, str) and not value.strip() else value


@lru_cache
def get_settings() -> Settings:
    return Settings()
