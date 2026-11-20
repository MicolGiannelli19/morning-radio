"""The pipeline's settings, read from the environment and the repo-root `.env`.

Nothing else in this project reads `os.environ`. The app has its own settings:
the two projects share no code, only the `.env` file and the App DB.
"""

from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

PIPELINE_DIR = Path(__file__).resolve().parents[1]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        # The top-level .env, found from this file rather than the working
        # directory, so `brief` reads it wherever it is started from.
        env_file=PIPELINE_DIR.parent / ".env",
        env_ignore_empty=True,
        extra="ignore",
    )
    # The App DB, while it is still files: the folder the backend's file
    # stores read. `brief` reads profiles from it and saves runs and briefings
    # to it, in the layout the App DB contract describes (ADR 0006).
    APP_DATA_DIR: Path = PIPELINE_DIR.parent / "backend" / "data"


settings = Settings()
