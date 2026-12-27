from functools import lru_cache
from pathlib import Path

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    bot_token: SecretStr = SecretStr("")
    use_local_bot_api: bool = False
    local_bot_api_url: str = "http://telegram-bot-api:8081"
    telegram_local_files_dir: Path = Path("/var/lib/telegram-bot-api")
    redis_url: str = "redis://localhost:6379/0"
    gotenberg_url: str = "http://localhost:3000"
    max_file_size_mb: int = 2000
    max_concurrent_jobs_per_user: int = 2
    job_temp_dir: Path = Path("/tmp/bot_jobs")
    file_metadata_ttl_seconds: int = 1800
    allowed_user_ids: str = ""
    log_level: str = "INFO"

    def permits(self, user_id: int) -> bool:
        return not self.allowed_user_ids or str(user_id) in {
            value.strip() for value in self.allowed_user_ids.split(",")
        }


@lru_cache
def settings() -> Settings:
    return Settings()
