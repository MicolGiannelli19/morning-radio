from pathlib import Path

import pytest

from brief.config import PIPELINE_DIR, Settings


def test_env_file_is_the_repo_root_one_wherever_brief_starts() -> None:
    env_file = Settings.model_config["env_file"]
    assert isinstance(env_file, Path) and env_file.is_absolute()
    assert env_file == PIPELINE_DIR.parent / ".env"


def test_the_app_data_dir_defaults_to_the_folder_the_backend_reads() -> None:
    default = Settings.model_fields["APP_DATA_DIR"].default
    assert default == PIPELINE_DIR.parent / "backend" / "data"


def test_the_app_data_dir_can_point_somewhere_else(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("APP_DATA_DIR", str(tmp_path))
    assert Settings().APP_DATA_DIR == tmp_path
