"""`brief generate`: whose briefings are written, where they go, and what picks the components."""

import json
import logging
from collections.abc import Callable, Sequence
from datetime import date
from pathlib import Path

import langsmith.utils
import pytest
from pydantic import SecretStr

from brief import cli
from brief.cli import generate_pipeline, main
from brief.config import settings
from rag.embed import FakeEmbedder
from rag.generate import GeneratePipeline
from rag.generate.models import Draft, Profile, RetrievedSource
from rag.generate.render import MarkdownRenderer
from rag.generate.retrieve import InterestRetriever
from rag.generate.write import FakeWriter, OpenAIWriter, Writer
from rag.index.enrich import FakeEnricher, OpenAIEnricher
from rag.openai import OpenAIEmbedder
from rag.stores import InMemorySourceRecordStore, InMemoryVectorStore
from tests.generate.made_up import AS_OF, Index, InterestEmbedder

SOURCES = Path(__file__).parents[1] / "fixtures" / "index" / "sources_small.json"
USERS = {"first": "Telemedicine", "second": "Drug pricing", "third": "Vaccines"}
MADE_UP_KEY = SecretStr("made-up-key")


class FailsForOneUser(FakeWriter):
    """An error that quotes what it was given, as a real one may."""

    def write(
        self, profile: Profile, sources: Sequence[RetrievedSource], *, as_of: date
    ) -> Draft:
        if profile.position == "Private position second":
            raise ValueError(f"could not write for {profile}")
        return super().write(profile, sources, as_of=as_of)


@pytest.fixture
def app_data(tmp_path: Path) -> Path:
    users = [
        {
            "id": user,
            "name": user.title(),
            "profile": {
                "position": f"Private position {user}",
                "interests": [interest],
                "location": "USA",
            },
        }
        for user, interest in USERS.items()
    ]
    (tmp_path / "users.json").write_text(json.dumps(users), encoding="utf-8")
    return tmp_path


def pipeline(writer: Writer) -> GeneratePipeline:
    index = Index(InterestEmbedder(list(USERS.values())))
    for user, interest in USERS.items():
        index.add(user, {interest: 0.9})
        index.add(f"old {user}", {interest: 1.0}, published_at=date(2025, 4, 5))
        index.add(f"oldest {user}", {interest: 0.5}, published_at=date(2025, 4, 6))
    return GeneratePipeline(
        retriever=index.retriever(), writer=writer, renderer=MarkdownRenderer()
    )


def generate(
    app_data: Path,
    *who: str,
    writer: Writer | None = None,
    when: Sequence[str] = ("--as-of", "2025-05-06"),
) -> int:
    return main(
        ["generate", *who, *when, "--app-data-dir", str(app_data)],
        pipeline_for_generate=pipeline(writer or FakeWriter()),
    )


def briefings(app_data: Path) -> dict[str, str]:
    """Each user's briefing for the day."""
    return {
        saved.parent.name: saved.read_text(encoding="utf-8")
        for saved in (app_data / "briefings").glob("*/2025-05-06.md")
    }


def test_all_writes_a_briefing_for_every_user(
    app_data: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert generate(app_data, "--all") == 0

    saved = briefings(app_data)
    assert saved.keys() == USERS.keys()
    for user, interest in USERS.items():
        assert f"## {interest}" in saved[user]
        assert f"(https://example.com/{user})" in saved[user]
    out = capsys.readouterr().out
    assert "first/2025-05-06.md: 2 sources cited" in out
    assert "Briefings as of 2025-05-06: 3 written, 0 failed" in out


def test_one_user_failing_does_not_stop_the_others(
    app_data: Path,
    capsys: pytest.CaptureFixture[str],
    caplog: pytest.LogCaptureFixture,
) -> None:
    assert generate(app_data, "--all", writer=FailsForOneUser()) == 1

    assert briefings(app_data).keys() == {"first", "third"}
    assert "2 written, 1 failed" in capsys.readouterr().out
    assert "No briefing for user second: ValueError" in caplog.text
    assert "write for" in caplog.text  # The line that failed,
    assert "Private position" not in caplog.text  # but not what it was given.


def test_a_run_logs_each_user_and_each_step_without_their_profile(
    app_data: Path, caplog: pytest.LogCaptureFixture
) -> None:
    # As a new process has them, so that `main` is what turns progress on.
    for package in ("brief", "rag"):
        logging.getLogger(package).setLevel(logging.NOTSET)

    assert generate(app_data, "--user", "first") == 0

    logged = caplog.text
    assert "Generate run started, as of 2025-05-06" in logged
    assert "Briefing for user first started" in logged
    assert "Generate step retrieve: 1 interests in, 2 sources out" in logged
    assert "Generate step write: 2 sources in, 2 items out" in logged
    assert "Generate step render: 2 items in, 2 sources cited" in logged
    assert "Briefing for user first finished in" in logged
    assert "Generate run finished: 1 users in, 1 briefings out" in logged
    assert "Private position" not in logged
    assert "Telemedicine" not in logged


TYPED_PROFILE = (
    "--position",
    "Analyst",
    "--interest",
    "Telemedicine",
    "--interest",
    "Vaccines",
    "--location",
    "USA",
)


def test_a_typed_profile_prints_its_briefing_and_saves_nothing(
    app_data: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert generate(app_data, *TYPED_PROFILE) == 0

    printed = capsys.readouterr()
    assert "## Telemedicine" in printed.out
    assert "## Vaccines" in printed.out
    assert "(https://example.com/first)" in printed.out
    assert "(https://example.com/third)" in printed.out
    assert "## Drug pricing" not in printed.out  # Not one of its interests.
    assert "sources cited, not saved" in printed.err
    assert not (app_data / "briefings").exists()


@pytest.mark.parametrize(
    "flags",
    [
        ("--position", "Analyst", "--location", "USA"),  # No interest.
        ("--interest", "Vaccines", "--location", "USA"),  # No position.
        ("--position", "Analyst", "--interest", "Vaccines"),  # No location.
        (),  # Nothing at all.
        ("--all", "--interest", "Vaccines"),  # A user and a profile.
        ("--user", "first", *TYPED_PROFILE),
    ],
)
def test_a_typed_profile_needs_all_its_parts_and_no_user(
    app_data: Path, flags: tuple[str, ...]
) -> None:
    with pytest.raises(SystemExit) as stopped:
        generate(app_data, *flags)

    assert stopped.value.code == 2
    assert not (app_data / "briefings").exists()


def test_user_writes_only_that_users_briefing(app_data: Path) -> None:
    assert generate(app_data, "--user", "second") == 0

    assert briefings(app_data).keys() == {"second"}


def test_an_unknown_user_is_an_error(
    app_data: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert generate(app_data, "--user", "nobody") == 1

    assert "nobody" in capsys.readouterr().err
    assert briefings(app_data) == {}


def test_the_window_is_the_month_up_to_the_as_of_date(app_data: Path) -> None:
    generate(app_data, "--user", "first")

    [saved] = briefings(app_data).values()
    assert "oldest first" in saved
    assert "Summary old first" not in saved


def test_the_clock_options_are_those_of_brief_index(
    app_data: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    generate(app_data, "--all", when=("--demo-start", "2000-01-01"))

    assert "Briefings as of 20" in capsys.readouterr().out
    assert briefings(app_data) == {}  # A day long after the sample's.


@pytest.mark.parametrize("who", [[], ["--all", "--user", "first"]])
def test_either_every_user_or_one_is_asked_for(app_data: Path, who: list[str]) -> None:
    with pytest.raises(SystemExit):
        generate(app_data, *who)


def test_generate_needs_an_index_that_was_kept(
    app_data: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    with pytest.raises(SystemExit):
        main(["generate", "--all", "--app-data-dir", str(app_data)])

    assert "INDEX_DATABASE_URL and QDRANT_URL" in capsys.readouterr().err


# Which components are picked


def test_without_an_openai_key_generate_uses_the_stand_ins_and_says_so(
    app_data: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    picked = generate_pipeline(InMemorySourceRecordStore(), InMemoryVectorStore())
    assert isinstance(picked.retriever, InterestRetriever)
    assert isinstance(picked.retriever.embedder, FakeEmbedder)
    assert isinstance(picked.writer, FakeWriter)

    generate(app_data, "--user", "first")
    assert "stand-in briefings" in capsys.readouterr().out


def test_with_an_openai_key_generate_uses_openai(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "OPENAI_API_KEY", MADE_UP_KEY)

    picked = generate_pipeline(InMemorySourceRecordStore(), InMemoryVectorStore())

    assert isinstance(picked.retriever, InterestRetriever)
    assert isinstance(picked.retriever.embedder, OpenAIEmbedder)
    assert picked.retriever.min_score == 0.3
    assert isinstance(picked.writer, OpenAIWriter)


@pytest.mark.parametrize(
    ("pick", "stand_in", "real"),
    [
        (cli.pick_embedder, FakeEmbedder, OpenAIEmbedder),
        (cli.pick_enricher, FakeEnricher, OpenAIEnricher),
        (cli.pick_writer, FakeWriter, OpenAIWriter),
    ],
)
def test_each_model_is_openai_only_with_a_key(
    monkeypatch: pytest.MonkeyPatch,
    pick: Callable[[], object],
    stand_in: type,
    real: type,
) -> None:
    monkeypatch.setattr(settings, "OPENAI_API_KEY", None)
    assert isinstance(pick(), stand_in)

    monkeypatch.setattr(settings, "OPENAI_API_KEY", MADE_UP_KEY)
    assert isinstance(pick(), real)


def test_with_in_memory_stores_brief_index_never_uses_openai(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "OPENAI_API_KEY", MADE_UP_KEY)

    main(["index", "--source", str(SOURCES), "--runs-dir", str(tmp_path)])

    [saved] = tmp_path.glob("index-*.json")
    config = json.loads(saved.read_text())["config"]
    assert config["embedding_model"] == "fake-embedding-8"
    assert config["enricher"] == "FakeEnricher"


@pytest.mark.parametrize("prefix", ["LANGSMITH", "LANGCHAIN"])
@pytest.mark.parametrize("name", ["TRACING", "TRACING_V2"])
def test_tracing_is_off_whatever_the_environment_says(
    app_data: Path, monkeypatch: pytest.MonkeyPatch, prefix: str, name: str
) -> None:
    for other in ("TRACING", "TRACING_V2"):
        monkeypatch.delenv(f"LANGSMITH_{other}")
        monkeypatch.delenv(f"LANGCHAIN_{other}")
    monkeypatch.setenv(f"{prefix}_{name}", "true")

    generate(app_data, "--all")

    langsmith.utils.get_env_var.cache_clear()  # type: ignore[attr-defined]
    assert not langsmith.utils.tracing_is_enabled()


class TestWithRealStores:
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

    def index(self, runs_dir: Path) -> None:
        main(["index", "migrate"])
        main(
            ["index", "--source", str(SOURCES), "--runs-dir", str(runs_dir)]
            + ["--as-of", "2025-05-06"]
        )

    def test_briefings_are_written_from_what_was_indexed(
        self, app_data: Path, tmp_path: Path
    ) -> None:
        self.index(tmp_path / "runs")

        code = main(
            ["generate", "--all", "--as-of", AS_OF.isoformat()]
            + ["--app-data-dir", str(app_data)]
        )

        assert code == 0
        saved = briefings(app_data)
        assert saved.keys() == USERS.keys()
        assert all("## Sources\n\n1. [" in markdown for markdown in saved.values())

    def test_with_an_openai_key_sources_are_enriched_and_embedded_with_openai(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        keys: list[SecretStr] = []

        def embedder(*, api_key: SecretStr) -> FakeEmbedder:
            keys.append(api_key)
            return FakeEmbedder(dimensions=16)

        class Enricher(FakeEnricher):
            prompt_version = "made-up-1"

            def __init__(self, *, api_key: SecretStr) -> None:
                keys.append(api_key)

        monkeypatch.setattr(cli, "OpenAIEmbedder", embedder)
        monkeypatch.setattr(cli, "OpenAIEnricher", Enricher)
        monkeypatch.setattr(settings, "OPENAI_API_KEY", MADE_UP_KEY)

        self.index(tmp_path)

        [saved] = tmp_path.glob("index-*.json")
        config = json.loads(saved.read_text())["config"]
        assert config["embedding_model"] == "fake-embedding-16"
        assert config["enrich_prompt_version"] == "made-up-1"
        assert set(keys) == {MADE_UP_KEY}
