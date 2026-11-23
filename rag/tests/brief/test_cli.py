import json
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest
from pydantic import SecretStr

from brief.cli import main, stand_in_index_pipeline
from brief.config import settings
from rag import postgres
from rag.index.checks import ConfiguredChecks
from rag.index.clean import LineRuleCleaner
from rag.index.loaders import JsonFileLoader
from rag.index.runs import PostgresRunStore
from rag.index.urls import normalise_url
from rag.postgres import PostgresSourceRecordStore
from rag.qdrant import QdrantVectorStore

FIXTURE = Path(__file__).parents[1] / "fixtures" / "index" / "sources_small.json"


def utc_today() -> date:
    return datetime.now(UTC).date()


def index(tmp_path: Path, *extra: str) -> list[str]:
    return ["index", "--source", str(FIXTURE), "--runs-dir", str(tmp_path), *extra]


def test_brief_index_prints_the_run_counts(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(index(tmp_path, "--as-of", "2025-05-06")) == 0

    out = capsys.readouterr().out
    assert "as of 2025-05-06" in out
    assert "loaded    4" in out
    assert "indexed   3" in out
    assert "skipped   1" in out
    assert "dated by  url 2, undated 1" in out


def test_the_cli_saves_the_run_record(tmp_path: Path) -> None:
    main(index(tmp_path, "--as-of", "2025-05-06"))

    [saved] = tmp_path.glob("index-*.json")
    record = json.loads(saved.read_text())
    assert record["as_of"] == "2025-05-06"
    assert record["counts"]["statuses"] == {"indexed": 3, "skipped": 1}
    assert record["config"]["embedding_model"] == "fake-embedding-8"


def test_a_second_run_against_the_same_stores_skips_everything(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    pipeline = stand_in_index_pipeline()
    main(index(tmp_path, "--as-of", "2025-05-06"), index_pipeline=pipeline)
    capsys.readouterr()

    main(index(tmp_path, "--as-of", "2025-05-06"), index_pipeline=pipeline)

    out = capsys.readouterr().out
    assert "skipped   4" in out
    assert "indexed" not in out


def test_an_offset_moves_the_as_of_date_back(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    main(index(tmp_path, "--offset-days", "-1"))

    yesterday = utc_today() - timedelta(days=1)
    assert f"as of {yesterday.isoformat()}" in capsys.readouterr().out


def test_without_a_date_option_the_run_is_as_of_today(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    main(index(tmp_path))

    assert f"as of {utc_today().isoformat()}" in capsys.readouterr().out


def test_the_demo_clock_lands_on_the_sample_date_on_the_day_the_demo_started(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    main(index(tmp_path, "--demo-start", utc_today().isoformat()))

    assert "as of 2025-05-06" in capsys.readouterr().out


def test_the_demo_clock_moves_forward_one_day_per_real_day(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    started_yesterday = utc_today() - timedelta(days=1)

    main(index(tmp_path, "--demo-start", started_yesterday.isoformat()))

    assert "as of 2025-05-07" in capsys.readouterr().out


def test_the_cli_says_the_stand_in_stores_keep_nothing_between_runs(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    main(index(tmp_path, "--as-of", "2025-05-06"))

    assert "in-memory stores: nothing is kept after this run" in capsys.readouterr().out


def test_the_printed_counts_show_rejected_sources_by_reason_and_by_domain(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    urls = [f"https://site{n}.example/a" for n in (1, 2, 3, 4)]
    urls += ["https://site4.example/b", "javascript:alert(1)"]
    sources = tmp_path / "sources.json"
    sources.write_text(
        json.dumps(
            {
                "reference_by_id": {
                    str(n): {"url": url, "text": "", "title": "T"}
                    for n, url in enumerate(urls[:5])
                }
                | {"last": {"url": urls[5], "text": "Text.", "title": "T"}}
            }
        )
    )

    main(["index", "--source", str(sources), "--runs-dir", str(tmp_path / "runs")])

    out = capsys.readouterr().out
    assert (
        "rejected:invalid_input 5  "
        "(site4.example 2, site1.example 1, site2.example 1, 1 more)" in out
    )
    assert "rejected:unsafe_url    1  ((no domain) 1)" in out
    [saved] = (tmp_path / "runs").glob("index-*.json")
    domains = json.loads(saved.read_text())["counts"]["domains"]
    assert domains["rejected:invalid_input"]["site3.example"] == 1


def test_brief_index_uses_the_real_checks_and_cleaner() -> None:
    pipeline = stand_in_index_pipeline()
    assert isinstance(pipeline.checks, ConfiguredChecks)
    assert isinstance(pipeline.cleaner, LineRuleCleaner)


def test_a_run_needs_a_sources_file(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit):
        main(["index"])

    assert "--source" in capsys.readouterr().err


def test_there_is_nothing_to_migrate_without_real_stores(
    capsys: pytest.CaptureFixture[str],
) -> None:
    with pytest.raises(SystemExit):
        main(["index", "migrate"])

    err = capsys.readouterr().err
    assert "INDEX_DATABASE_URL" in err and "QDRANT_URL" in err


@pytest.mark.parametrize("only", ["INDEX_DATABASE_URL", "QDRANT_URL"])
def test_one_real_store_without_the_other_is_refused(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    only: str,
) -> None:
    monkeypatch.setattr(settings, only, SecretStr("postgresql://index:secret@db/index"))

    with pytest.raises(SystemExit):
        main(index(tmp_path))

    err = capsys.readouterr().err
    assert "INDEX_DATABASE_URL and QDRANT_URL" in err
    assert "secret" not in err


class TestWithRealStores:
    """Each `main()` connects afresh, as each `brief` command does."""

    @pytest.fixture(autouse=True)
    def use_real_stores(
        self,
        empty_database: str,
        collection: str,
        qdrant_url: str,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.setattr(settings, "INDEX_DATABASE_URL", SecretStr(empty_database))
        monkeypatch.setattr(settings, "QDRANT_URL", qdrant_url)
        monkeypatch.setattr(settings, "QDRANT_COLLECTION", collection)

    def test_migrate_says_what_it_applied_and_can_be_repeated(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        assert main(["index", "migrate"]) == 0
        assert "Applied 0001_source_and_run.sql" in capsys.readouterr().out

        assert main(["index", "migrate"]) == 0
        out = capsys.readouterr().out
        assert "Applied" not in out
        assert "up to date" in out

    def test_stores_that_are_not_set_up_are_refused(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        with pytest.raises(SystemExit):
            main(index(tmp_path))

        assert "brief index migrate" in capsys.readouterr().err

    def test_a_collection_made_for_another_embedding_model_is_refused(
        self, qdrant_url: str, collection: str
    ) -> None:
        main(["index", "migrate"])
        other = QdrantVectorStore.connect(
            qdrant_url, api_key=None, collection=collection, dimensions=1536
        )
        with pytest.raises(ValueError, match="8 dimensions, not 1536"):
            other.create()
        assert not other.is_ready()
        other.close()

    def test_the_next_command_finds_what_the_last_one_indexed(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        main(["index", "migrate"])
        main(index(tmp_path, "--as-of", "2025-05-06"))
        first = capsys.readouterr().out
        assert "indexed   3" in first
        assert "in-memory" not in first

        main(index(tmp_path, "--as-of", "2025-05-06"))

        assert "skipped   4" in capsys.readouterr().out

    def test_a_run_is_saved_with_the_sources_it_indexed(self, tmp_path: Path) -> None:
        main(["index", "migrate"])
        main(index(tmp_path, "--as-of", "2025-05-06"))

        [saved] = tmp_path.glob("index-*.json")
        record = json.loads(saved.read_text())
        assert record["config"]["record_store"] == "PostgresSourceRecordStore"
        assert record["config"]["vector_store"] == "QdrantVectorStore"
        with postgres.connect(_database_url()) as connection:
            run = PostgresRunStore(connection).get(record["id"])
            assert run is not None
            assert run.counts.statuses == {"indexed": 3, "skipped": 1}
            records = PostgresSourceRecordStore(connection)
            for raw in JsonFileLoader(FIXTURE).load():
                source = records.get_by_url(normalise_url(raw.url))
                assert source is not None
                assert str(source.status) == "indexed"
                assert source.first_seen_at == date(2025, 5, 6)


def _database_url() -> str:
    assert settings.INDEX_DATABASE_URL is not None
    return settings.INDEX_DATABASE_URL.get_secret_value()
