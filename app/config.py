from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql+psycopg://proplens:proplens@localhost:5432/proplens"
    gemini_api_key: SecretStr | None = None
    llm_provider: Literal["gemini", "fallback"] = "gemini"
    gemini_model: str = "gemini-2.5-flash-lite"
    llm_timeout_seconds: float = Field(default=8.0, gt=0, le=60)
    embedding_model: str = "sentence-transformers/all-MiniLM-L6-v2"
    embedding_dimension: Literal[384] = 384
    log_level: str = "INFO"
    session_secret: SecretStr | None = None
    google_client_id: str = ""
    google_client_secret: SecretStr | None = None
    public_base_url: str = ""
    admin_emails: str = ""
    brevo_api_key: SecretStr | None = None
    alert_from_email: str = ""
    alerts_worker_token: SecretStr | None = None
    alerts_public_enabled: bool = False
    apish_api_key: SecretStr | None = None

    @property
    def email_alerts_ready(self) -> bool:
        """Only offer alerts after delivery and scheduling have been configured."""
        return bool(
            self.alerts_public_enabled
            and self.brevo_api_key
            and self.alert_from_email
            and self.alerts_worker_token
            and self.public_base_url.startswith("https://")
        )

    @field_validator("gemini_api_key", mode="before")
    @classmethod
    def empty_api_key_is_unset(cls, value: object) -> object:
        return None if isinstance(value, str) and not value.strip() else value


@lru_cache
def get_settings() -> Settings:
    return Settings()
