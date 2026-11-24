"""The RAG project's settings, read from the environment and the repo-root `.env`.

Nothing else in this project reads `os.environ`. The app has its own settings:
the two projects share no code, only the `.env` file and the App DB.
"""

from pathlib import Path

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

RAG_DIR = Path(__file__).resolve().parents[1]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        # The top-level .env, found from this file rather than the working
        # directory, so `brief` reads it wherever it is started from.
        env_file=RAG_DIR.parent / ".env",
        env_ignore_empty=True,
        extra="ignore",
    )
    # The App DB, while it is still files: the folder the backend's file
    # stores read. `brief` reads profiles from it and saves runs and briefings
    # to it, in the layout the App DB contract describes (ADR 0006).
    APP_DATA_DIR: Path = RAG_DIR.parent / "backend" / "data"

    # The index's stores (ADR 0001). Set both, or neither for in-memory stores
    # that forget everything when the run ends. The database URL may hold a
    # password, so it is never printed.
    INDEX_DATABASE_URL: SecretStr | None = None
    QDRANT_URL: str | None = None
    QDRANT_API_KEY: SecretStr | None = None
    QDRANT_COLLECTION: str = "index"

    # With real stores, enrichment, embeddings and briefings come from OpenAI if this
    # is set, and from the offline stand-ins if not. In-memory stores never use it.
    OPENAI_API_KEY: SecretStr | None = None


settings = Settings()
