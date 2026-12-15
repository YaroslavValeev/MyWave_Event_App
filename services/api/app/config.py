"""Application settings (env validation via pydantic-settings)."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

_INSECURE_SECRETS = frozenset(
    {
        "change-me-to-a-long-random-string",
        "change-me",
        "secret",
        "changeme",
    }
)

# services/api/app/config.py → services/api → repo root
_API_DIR = Path(__file__).resolve().parents[1]
_REPO_ROOT = _API_DIR.parent.parent

_DEFAULT_CORS = ["http://127.0.0.1:3000", "http://localhost:3000"]


def _split_cors(value: object) -> list[str]:
    if value is None or value == "":
        return list(_DEFAULT_CORS)
    if isinstance(value, list):
        return [str(item).strip() for item in value if str(item).strip()]
    if isinstance(value, str):
        return [part.strip() for part in value.split(",") if part.strip()]
    raise TypeError("CORS_ORIGINS must be a comma-separated string or list")


class Settings(BaseSettings):
    """Runtime configuration loaded from environment / .env files."""

    model_config = SettingsConfigDict(
        env_file=(
            str(_REPO_ROOT / ".env"),
            str(_API_DIR / ".env"),
        ),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = Field(default="MyWave Event App", alias="APP_NAME")
    app_env: Literal["development", "staging", "production", "test"] = Field(
        default="development",
        alias="APP_ENV",
    )
    api_host: str = Field(default="0.0.0.0", alias="API_HOST")
    api_port: int = Field(default=8000, alias="API_PORT")
    api_public_url: str = Field(default="http://127.0.0.1:8000", alias="API_PUBLIC_URL")
    secret_key: str = Field(default="change-me-to-a-long-random-string", alias="SECRET_KEY")
    # NoDecode: comma-separated env strings must not be JSON-parsed first.
    cors_origins: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: list(_DEFAULT_CORS),
        alias="CORS_ORIGINS",
    )
    database_url: str = Field(default="sqlite:///./data/mywave_event.db", alias="DATABASE_URL")
    redis_url: str | None = Field(default=None, alias="REDIS_URL")
    enable_audit_log: bool = Field(default=True, alias="ENABLE_AUDIT_LOG")
    enable_event_report_llm: bool = Field(default=True, alias="ENABLE_EVENT_REPORT_LLM")
    enable_event_report_stt: bool = Field(default=False, alias="ENABLE_EVENT_REPORT_STT")
    # FVLS Contract / Media / Profile / Finance adapters (ADR-0018). Default off.
    enable_fvls_contracts: bool = Field(default=False, alias="ENABLE_FVLS_CONTRACTS")
    enable_fvls_media: bool = Field(default=False, alias="ENABLE_FVLS_MEDIA")
    enable_fvls_profile: bool = Field(default=False, alias="ENABLE_FVLS_PROFILE")
    enable_fvls_finance: bool = Field(default=False, alias="ENABLE_FVLS_FINANCE")
    fvls_contracts_base_url: str | None = Field(default=None, alias="FVLS_CONTRACTS_BASE_URL")
    fvls_contracts_client_id: str | None = Field(default=None, alias="FVLS_CONTRACTS_CLIENT_ID")
    fvls_contracts_client_secret: str | None = Field(
        default=None, alias="FVLS_CONTRACTS_CLIENT_SECRET"
    )
    openai_api_key: str | None = Field(default=None, alias="OPENAI_API_KEY")
    openai_model: str = Field(default="gpt-4o-mini", alias="OPENAI_MODEL")
    # OpenAI-compatible base, e.g. https://api.openai.com/v1 or a regional proxy / OpenRouter.
    openai_base_url: str = Field(
        default="https://api.openai.com/v1",
        alias="OPENAI_BASE_URL",
    )
    openai_timeout_seconds: float = Field(
        default=300.0,
        alias="OPENAI_TIMEOUT_SECONDS",
    )
    # Override data root (Docker volume): DATA_DIR=/data so mail_outbox lives with SQLite.
    data_dir_override: str | None = Field(default=None, alias="DATA_DIR")
    jwt_access_token_expire_minutes: int = Field(
        default=1440,
        alias="JWT_ACCESS_TOKEN_EXPIRE_MINUTES",
    )
    owner_approval_email: str = Field(
        default="y.valeev@gmail.com",
        alias="OWNER_APPROVAL_EMAIL",
    )
    public_web_url: str = Field(
        default="http://127.0.0.1:3000",
        alias="PUBLIC_WEB_URL",
    )
    otp_ttl_minutes: int = Field(default=10, alias="OTP_TTL_MINUTES")
    smtp_host: str | None = Field(default=None, alias="SMTP_HOST")
    smtp_port: int = Field(default=587, alias="SMTP_PORT")
    smtp_user: str | None = Field(default=None, alias="SMTP_USER")
    smtp_password: str | None = Field(default=None, alias="SMTP_PASSWORD")
    smtp_from: str | None = Field(default=None, alias="SMTP_FROM")
    smtp_use_tls: bool = Field(default=True, alias="SMTP_USE_TLS")

    @field_validator("cors_origins", mode="before")
    @classmethod
    def parse_cors_origins(cls, value: object) -> list[str]:
        return _split_cors(value)

    @field_validator(
        "redis_url",
        "openai_api_key",
        "data_dir_override",
        "fvls_contracts_base_url",
        "fvls_contracts_client_id",
        "fvls_contracts_client_secret",
        mode="before",
    )
    @classmethod
    def empty_optional_to_none(cls, value: object) -> object:
        if value == "":
            return None
        return value

    @field_validator("openai_base_url", mode="before")
    @classmethod
    def normalize_openai_base_url(cls, value: object) -> object:
        if value is None or value == "":
            return "https://api.openai.com/v1"
        text = str(value).strip().rstrip("/")
        return text or "https://api.openai.com/v1"

    @model_validator(mode="after")
    def reject_insecure_production_secret(self):
        if not self.is_production:
            return self
        key = (self.secret_key or "").strip()
        if key in _INSECURE_SECRETS or len(key) < 32:
            raise ValueError(
                "SECRET_KEY must be a unique value of at least 32 characters in production"
            )
        return self

    @property
    def is_development(self) -> bool:
        return self.app_env == "development"

    @property
    def is_production(self) -> bool:
        return self.app_env == "production"

    @property
    def repo_root(self) -> Path:
        return _REPO_ROOT

    @property
    def data_dir(self) -> Path:
        if self.data_dir_override:
            return Path(self.data_dir_override).expanduser().resolve()
        return _REPO_ROOT / "data"


@lru_cache
def get_settings() -> Settings:
    return Settings()
