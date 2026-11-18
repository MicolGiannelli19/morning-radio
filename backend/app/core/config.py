from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        # Use the top-level .env file (one level above ./backend/)
        env_file="../.env",
        env_ignore_empty=True,
        extra="ignore",
    )
    PROJECT_NAME: str = "morning-brief"
    API_V1_STR: str = "/api/v1"
    # Where the file-backed stores read users and briefings from.
    DATA_DIR: Path = BACKEND_DIR / "data"


settings = Settings()
