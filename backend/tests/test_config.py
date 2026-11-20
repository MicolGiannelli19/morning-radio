from pathlib import Path

from app.core.config import BACKEND_DIR, Settings


def test_env_file_is_the_repo_root_one_wherever_the_server_starts() -> None:
    env_file = Settings.model_config["env_file"]
    assert isinstance(env_file, Path) and env_file.is_absolute()
    assert env_file == BACKEND_DIR.parent / ".env"
