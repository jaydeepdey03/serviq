from functools import lru_cache

from pydantic import SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_DEV_SECRET = "dev-only-insecure-secret-change-me"  # noqa: S105


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_env: str = "dev"
    database_url: str = "postgresql+asyncpg://support:support@localhost:5432/support"

    llm_base_url: str = "https://generativelanguage.googleapis.com/v1beta/openai/"
    llm_api_key: SecretStr = SecretStr("")
    llm_model: str = "gemini-2.0-flash"
    embed_model: str = "gemini-embedding-001"
    embed_dim: int = 768
    embed_send_dimensions: bool = False
    llm_timeout_s: float = 30.0
    llm_max_retries: int = 2

    jwt_secret: SecretStr = SecretStr(_DEV_SECRET)
    jwt_algorithm: str = "HS256"
    token_ttl_minutes: int = 60
    allow_self_registration: bool = False
    password_min_length: int = 10

    agent_max_steps: int = 5
    intent_min_confidence: float = 0.4
    rag_top_k: int = 4
    rag_min_score: float = 0.35
    history_window: int = 10
    summary_batch: int = 4
    conversation_token_budget: int = 50_000
    max_message_chars: int = 4000

    refund_window_days: int = 30
    approval_ttl_hours: int = 24
    tool_timeout_s: float = 10.0

    max_upload_bytes: int = 5 * 1024 * 1024
    chunk_max_chars: int = 2000
    chunk_overlap: int = 200

    otel_enabled: bool = False

    @model_validator(mode="after")
    def _require_real_secret_outside_dev(self) -> "Settings":
        if self.app_env != "dev" and self.jwt_secret.get_secret_value() in ("", _DEV_SECRET):
            raise ValueError("JWT_SECRET must be set when APP_ENV is not 'dev'")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
