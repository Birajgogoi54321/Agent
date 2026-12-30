from functools import lru_cache

from pydantic import SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    @field_validator("database_url")
    @classmethod
    def use_psycopg_driver(cls, value: str) -> str:
        for prefix in ("postgres://", "postgresql://"):
            if value.startswith(prefix):
                return f"postgresql+psycopg://{value.removeprefix(prefix)}"
        return value

    app_name: str = "AGENT OS API"
    environment: str = "development"
    database_url: str = "postgresql+psycopg://agent_os:agent_os_dev@localhost:5432/agent_os"
    web_origin: str = "http://localhost:3000"
    web_origins: str | None = None
    session_cookie_name: str = "agent_os_session"
    session_ttl_hours: int = 12
    cookie_secure: bool = False
    app_secret: SecretStr = SecretStr("development-only-change-before-deploying")
    credential_encryption_key: SecretStr | None = None
    redis_url: str = "redis://localhost:6379/0"
    appwrite_endpoint: str = "https://sgp.cloud.appwrite.io/v1"
    appwrite_project_id: str = "6b34d2990016419828bb"
    appwrite_api_key: SecretStr | None = None
    appwrite_database_id: str = "agent_os_cloud"
    appwrite_media_bucket_id: str = "agent_os_media"
    cloudflare_account_id: str | None = None
    cloudflare_api_token: SecretStr | None = None

    @property
    def allowed_web_origins(self) -> list[str]:
        configured = (self.web_origins or "").strip()
        values = configured.split(",") if configured else [self.web_origin]
        return list(dict.fromkeys(origin.strip() for origin in values if origin.strip()))


@lru_cache
def get_settings() -> Settings:
    return Settings()

