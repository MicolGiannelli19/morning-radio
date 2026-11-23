"""The Index vectors, in Qdrant (ADR 0001).

Written with `qdrant-client` rather than LangChain's store, which embeds text as
it saves: the pipeline has already embedded it (ADR 0007).
"""

from collections.abc import Collection, Sequence
from datetime import date
from typing import Any

from qdrant_client import QdrantClient, models

from rag.models import SearchHit, VectorKind, VectorRecord
from rag.stores import storable

TIMEOUT_SECONDS = 30

INDEXED_FIELDS = {
    "source_id": models.PayloadSchemaType.UUID,
    "kind": models.PayloadSchemaType.KEYWORD,
    "published_at": models.PayloadSchemaType.DATETIME,
    "regions": models.PayloadSchemaType.KEYWORD,
    "language": models.PayloadSchemaType.KEYWORD,
    "cluster_id": models.PayloadSchemaType.KEYWORD,
    "is_primary": models.PayloadSchemaType.BOOL,
    "flagged": models.PayloadSchemaType.BOOL,
    "embedding_model": models.PayloadSchemaType.KEYWORD,
}
"""What searches filter on. Filtering on a field that isn't indexed reads every vector."""

_HIT_FIELDS = [
    "source_id",
    "text",
    "published_at",
    "regions",
    "language",
    "cluster_id",
    "is_primary",
]


class QdrantVectorStore:
    """One collection, whose vectors all have the same number of dimensions."""

    def __init__(
        self, client: QdrantClient, *, collection: str, dimensions: int
    ) -> None:
        self._client = client
        self._collection = collection
        self._dimensions = dimensions

    @classmethod
    def connect(
        cls, url: str, *, api_key: str | None, collection: str, dimensions: int
    ) -> QdrantVectorStore:
        client = QdrantClient(url=url, api_key=api_key, timeout=TIMEOUT_SECONDS)
        return cls(client, collection=collection, dimensions=dimensions)

    def close(self) -> None:
        self._client.close()

    def is_ready(self) -> bool:
        """Whether `create` has finished, for vectors of this length."""
        if self._collection_dimensions() != self._dimensions:
            return False
        indexed = self._client.get_collection(self._collection).payload_schema
        return INDEXED_FIELDS.keys() <= indexed.keys()

    def create(self) -> None:
        """Make the collection and index its fields. Safe to repeat.

        The fields are indexed before any vector is saved, so that Qdrant builds
        its search graph with the filters in mind. A collection made for vectors
        of another length is refused with `ValueError`, since it can't be changed.
        """
        found = self._collection_dimensions()
        if found not in (None, self._dimensions):
            raise ValueError(
                f"collection {self._collection!r} holds vectors of {found} dimensions, "
                f"not {self._dimensions}: use another collection"
            )
        if found is None:
            self._client.create_collection(
                self._collection,
                vectors_config=models.VectorParams(
                    size=self._dimensions, distance=models.Distance.COSINE
                ),
            )
        for field, schema in INDEXED_FIELDS.items():
            self._client.create_payload_index(self._collection, field, schema)

    def _collection_dimensions(self) -> int | None:
        if not self._client.collection_exists(self._collection):
            return None
        vectors = self._client.get_collection(self._collection).config.params.vectors
        # Named vectors, which this store never makes, would be a dict.
        return vectors.size if isinstance(vectors, models.VectorParams) else 0

    def replace_source(self, source_id: str, vectors: Sequence[VectorRecord]) -> None:
        stale = models.Filter(must=[_is("source_id", source_id)])
        if vectors:
            self._client.upsert(
                self._collection,
                [_point_from(v, position) for position, v in enumerate(vectors)],
                wait=True,
            )
            stale.must_not = [models.HasIdCondition(has_id=[v.id for v in vectors])]
        self._client.delete(
            self._collection, models.FilterSelector(filter=stale), wait=True
        )

    def vectors_for(self, source_id: str) -> list[VectorRecord]:
        points: list[models.Record] = []
        next_page = None
        while True:
            page, next_page = self._client.scroll(
                self._collection,
                scroll_filter=models.Filter(must=[_is("source_id", source_id)]),
                with_vectors=True,
                offset=next_page,
            )
            points += page
            if next_page is None:
                break
        points.sort(key=lambda point: _payload(point)["position"])
        return [_vector_record_from(point) for point in points]

    def search(
        self,
        query: Sequence[float],
        *,
        embedding_model: str,
        kind: VectorKind,
        window_start: date,
        as_of: date,
        regions: Collection[str] = (),
        limit: int,
    ) -> list[SearchHit]:
        must: list[models.Condition] = [
            _is("embedding_model", embedding_model),
            _is("kind", kind),
            _is("flagged", False),
            models.FieldCondition(
                key="published_at",
                range=models.DatetimeRange(gte=window_start, lte=as_of),
            ),
        ]
        if regions:
            any_region = models.MatchAny(any=list(regions))
            must.append(models.FieldCondition(key="regions", match=any_region))
        found = self._client.query_points(
            self._collection,
            query=list(query),
            query_filter=models.Filter(must=must),
            limit=limit,
            with_payload=_HIT_FIELDS,
        )
        return [_hit_from(point) for point in found.points]


def _is(field: str, value: str | bool) -> models.FieldCondition:
    return models.FieldCondition(key=field, match=models.MatchValue(value=value))


def _point_from(vector: VectorRecord, position: int) -> models.PointStruct:
    published_at = vector.published_at
    return models.PointStruct(
        id=vector.id,
        vector=list(vector.vector),
        payload={
            "source_id": vector.source_id,
            "kind": vector.kind,
            "text": storable(vector.text),
            "embedding_model": vector.embedding_model,
            "published_at": None if published_at is None else published_at.isoformat(),
            "regions": list(vector.regions),
            "language": vector.language,
            "cluster_id": vector.cluster_id,
            "is_primary": vector.is_primary,
            "flagged": vector.flagged,
            # Qdrant keeps no order of its own.
            "position": position,
        },
    )


def _payload(point: models.Record | models.ScoredPoint) -> dict[str, Any]:
    return dict(point.payload or {})


def _vector_record_from(point: models.Record) -> VectorRecord:
    payload = _payload(point)
    del payload["position"]
    published_at = payload["published_at"]
    vector: Any = point.vector
    return VectorRecord(
        **payload
        | {
            "id": str(point.id),
            "vector": tuple(vector),
            "published_at": published_at and date.fromisoformat(published_at),
            "regions": tuple(payload["regions"]),
        }
    )


def _hit_from(point: models.ScoredPoint) -> SearchHit:
    payload = _payload(point)
    return SearchHit(
        **payload
        | {
            "vector_id": str(point.id),
            "score": point.score,
            "published_at": date.fromisoformat(payload["published_at"]),
            "regions": tuple(payload["regions"]),
        }
    )
