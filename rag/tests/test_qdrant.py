"""What is particular to Qdrant: its collection, and what is left when a call fails."""

import pytest
from qdrant_client import QdrantClient

from rag.qdrant import QdrantVectorStore
from tests.test_stores import id_of, vector


def store(client: QdrantClient, name: str, dimensions: int = 2) -> QdrantVectorStore:
    return QdrantVectorStore(client, collection=name, dimensions=dimensions)


def test_a_collection_is_ready_once_it_has_been_created(
    qdrant_server: QdrantClient, collection: str
) -> None:
    vectors = store(qdrant_server, collection)
    assert not vectors.is_ready()

    vectors.create()
    assert vectors.is_ready()


def test_creating_a_collection_again_keeps_its_vectors(
    qdrant_server: QdrantClient, collection: str
) -> None:
    vectors = store(qdrant_server, collection)
    vectors.create()
    vectors.replace_source(id_of("s1"), [vector("v")])

    vectors.create()

    assert vectors.vectors_for(id_of("s1")) == [vector("v")]


def test_a_collection_for_vectors_of_another_length_is_refused(
    qdrant_server: QdrantClient, collection: str
) -> None:
    store(qdrant_server, collection, dimensions=8).create()

    other = store(qdrant_server, collection, dimensions=1536)

    assert not other.is_ready()
    with pytest.raises(ValueError, match="8 dimensions, not 1536"):
        other.create()


def test_every_field_searches_filter_on_is_indexed(
    qdrant_server: QdrantClient, collection: str
) -> None:
    store(qdrant_server, collection).create()

    indexed = qdrant_server.get_collection(collection).payload_schema

    assert {name: index.data_type.value for name, index in indexed.items()} == {
        "source_id": "uuid",
        "kind": "keyword",
        "published_at": "datetime",
        "regions": "keyword",
        "language": "keyword",
        "cluster_id": "keyword",
        "is_primary": "bool",
        "flagged": "bool",
        "embedding_model": "keyword",
    }


def test_a_collection_that_was_cut_off_before_its_indexes_is_not_ready(
    qdrant_server: QdrantClient, collection: str
) -> None:
    vectors = store(qdrant_server, collection)
    vectors.create()
    qdrant_server.delete_payload_index(collection, "regions")
    assert not vectors.is_ready()

    vectors.create()
    assert vectors.is_ready()


def test_a_source_keeps_its_old_vectors_until_the_new_ones_are_in(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = QdrantClient(":memory:")
    vectors = store(client, "test")
    vectors.create()
    vectors.replace_source(id_of("s1"), [vector("old")])

    def lost(*_: object, **__: object) -> None:
        raise ConnectionError

    monkeypatch.setattr(client, "upsert", lost)
    with pytest.raises(ConnectionError):
        vectors.replace_source(id_of("s1"), [vector("new")])

    assert vectors.vectors_for(id_of("s1")) == [vector("old")]
