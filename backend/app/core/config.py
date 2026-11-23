from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        # The top-level .env, found from this file rather than the working
        # directory, so the server reads it wherever it is started from.
        env_file=BACKEND_DIR.parent / ".env",
        env_ignore_empty=True,
        extra="ignore",
    )
    PROJECT_NAME: str = "morning-brief"
    API_V1_STR: str = "/api/v1"
    # Where the file-backed stores read users and briefings from.
    DATA_DIR: Path = BACKEND_DIR / "data"


settings = Settings()
