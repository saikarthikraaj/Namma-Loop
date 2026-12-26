import os
from pathlib import Path
from dotenv import load_dotenv
from pydantic_settings import BaseSettings, SettingsConfigDict

# backend/app/config.py -> backend/
BASE_DIR = Path(__file__).resolve().parent.parent
ENV_PATH = BASE_DIR / ".env"
load_dotenv(dotenv_path=ENV_PATH, override=False)


def get_sarvam_api_key() -> str:
    """Load and validate SARVAM_API_KEY from backend/.env without exposing its value."""
    key = (os.getenv("SARVAM_API_KEY") or "").strip().strip('"').strip("'")
    if not key or key == "your_sarvam_api_key_here":
        raise RuntimeError(f"SARVAM_API_KEY not configured. Expected in {ENV_PATH}")
    return key


def _resolve_database_url(raw_url: str) -> str:
    prefix = "sqlite+aiosqlite:///./"
    if raw_url.startswith(prefix):
        rel_path = raw_url[len(prefix):]
        abs_path = (BASE_DIR / rel_path).as_posix()
        return f"sqlite+aiosqlite:///{abs_path}"
    return raw_url


class Settings(BaseSettings):
    """Application configuration loaded from backend/.env using absolute paths."""

    DATABASE_URL: str = f"sqlite+aiosqlite:///{(BASE_DIR / 'nammaloop.db').as_posix()}"
    SECRET_KEY: str = "dev-secret-change-in-production"
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60

    SARVAM_API_KEY: str = ""
    SARVAM_BASE_URL: str = "https://api.sarvam.ai"

    FRONTEND_ORIGIN: str = "http://localhost:5173"
    STORAGE_DIR: str = str(BASE_DIR / "storage")
    MAX_AUDIO_SIZE_BYTES: int = 25 * 1024 * 1024  # 25 MB

    model_config = SettingsConfigDict(
        env_file=str(ENV_PATH),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @property
    def resolved_database_url(self) -> str:
        return _resolve_database_url(self.DATABASE_URL)

    @property
    def storage_path(self) -> Path:
        raw = Path(self.STORAGE_DIR)
        path = raw if raw.is_absolute() else (BASE_DIR / raw)
        path.mkdir(parents=True, exist_ok=True)
        return path


settings = Settings()
