import json
from pathlib import Path

from rag.index.loaders import InMemoryLoader, JsonFileLoader, SourceLoader
from rag.index.models import RawSource

FIXTURE = Path(__file__).parents[1] / "fixtures" / "index" / "sources_small.json"


def test_json_file_loader_reads_every_source_in_file_order() -> None:
    sources = list(JsonFileLoader(FIXTURE).load())

    assert [s.ref_id for s in sources] == [
        "11111111-0000-0000-0000-000000000001",
        "11111111-0000-0000-0000-000000000002",
        "11111111-0000-0000-0000-000000000003",
        "11111111-0000-0000-0000-000000000004",
    ]
    first = sources[0]
    assert first.url == "https://News.Example.com/2025/05/02/ai-funding/"
    assert first.title == "AI startups raise record funding"
    assert first.description.startswith("European AI startups")
    assert first.text.startswith("[iframe](javascript:false)")
    assert first.source_type == "web_results"


def test_the_file_has_no_published_or_fetched_dates() -> None:
    for source in JsonFileLoader(FIXTURE).load():
        assert source.published_at is None
        assert source.fetched_at is None


def test_missing_fields_load_as_empty_strings(tmp_path: Path) -> None:
    path = tmp_path / "sources.json"
    path.write_text(json.dumps({"reference_by_id": {"x": {"url": "https://a.com"}}}))

    [source] = JsonFileLoader(path).load()

    assert source == RawSource(
        ref_id="x",
        url="https://a.com",
        title="",
        description="",
        text="",
        source_type="",
    )


def test_an_entry_that_is_not_an_object_loads_as_an_empty_source(
    tmp_path: Path,
) -> None:
    path = tmp_path / "sources.json"
    path.write_text(json.dumps({"reference_by_id": {"x": None, "y": "text"}}))

    assert list(JsonFileLoader(path).load()) == [
        RawSource(ref_id=ref_id, url="", title="", description="", text="")
        for ref_id in ("x", "y")
    ]


def test_in_memory_loader_yields_what_it_was_given() -> None:
    raw = RawSource(
        ref_id="1", url="https://a.com", title="t", description="", text="x"
    )
    loader: SourceLoader = InMemoryLoader([raw])
    assert list(loader.load()) == [raw]
