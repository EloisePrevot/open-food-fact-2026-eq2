from __future__ import annotations

import hashlib
from collections import Counter, defaultdict
from collections.abc import Collection, Iterable, Iterator, Mapping
from dataclasses import dataclass
from typing import Any
from uuid import NAMESPACE_URL, uuid5

from fastembed import TextEmbedding
from qdrant_client import QdrantClient
from qdrant_client.http import models
from tqdm import tqdm

from connections import DatabaseConnections
from load.batching import batched
from load.load_state import LoadState, is_up_to_date, requested_state
from load.stratified_sample import category_of, resolve_limit, stratified_sample
from transform.transform import DOCUMENT_SOURCES, PRODUCT, RECIPE, DocumentSource
from transform.values import NUTRI_SCORE_GRADES

UNNAMED_VECTOR = ""
KEYWORD_MODEL = "qdrant/bm25"
KEYWORD_LANGUAGE = "french"
BATCH_SIZE = 256
EMBED_BATCH_SIZE = 16
FINGERPRINT_FIELD = "empreinte"
SCROLL_SIZE = 10_000
PURGE_BATCH_SIZE = 1_000

PAYLOAD_INDEXES = {
    RECIPE: {
        "type": models.PayloadSchemaType.KEYWORD,
        "regimes": models.PayloadSchemaType.KEYWORD,
        "minutesTotales": models.PayloadSchemaType.INTEGER,
    },
    PRODUCT: {
        "produitDeBase": models.PayloadSchemaType.BOOL,
        "marques": models.PayloadSchemaType.KEYWORD,
        "nutriScore": models.PayloadSchemaType.KEYWORD,
        "nova": models.PayloadSchemaType.INTEGER,
    },
}


@dataclass(frozen=True)
class EmbeddingSpec:
    model: str
    size: int
    passage_prefix: str = ""
    query_prefix: str = ""


@dataclass(frozen=True)
class CollectionSpec:
    name: str
    embedding: EmbeddingSpec
    dense_fields: Mapping[str, str]
    keyword_vector: str | None = None
    keyword_field: str | None = None
    constraint_fields: tuple[str, ...] = ()

    @property
    def text_fields(self) -> tuple[str, ...]:
        fields = [*self.dense_fields.values(), self.keyword_field]
        return tuple(dict.fromkeys(name for name in fields if name))

    @property
    def is_unnamed(self) -> bool:
        return list(self.dense_fields) == [UNNAMED_VECTOR] and self.keyword_vector is None

    @property
    def version(self) -> str:
        return " ".join(
            (self.embedding.model, *self.dense_fields, self.keyword_vector or "", *self.constraint_fields)
        )

    def dense_sizes(self) -> dict[str, int]:
        return {name: self.embedding.size for name in self.dense_fields}

    def sparse_names(self) -> set[str]:
        return {self.keyword_vector} if self.keyword_vector else set()


SPECS = {
    RECIPE: CollectionSpec(
        name="recipes",
        embedding=EmbeddingSpec("intfloat/multilingual-e5-large", 1024, "passage: ", "query: "),
        dense_fields={UNNAMED_VECTOR: "text"},
        constraint_fields=("regimes", "minutesTotales"),
    ),
    PRODUCT: CollectionSpec(
        name="ingredients",
        embedding=EmbeddingSpec("sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2", 384),
        dense_fields={"nom": "nameText", "texte": "text"},
        keyword_vector="mots",
        keyword_field="nameText",
    ),
}
COLLECTIONS = {kind: spec.name for kind, spec in SPECS.items()}


def keyword_document(text: str) -> Any:
    return models.Document(text=text, model=KEYWORD_MODEL, options={"language": KEYWORD_LANGUAGE})


@dataclass(frozen=True)
class PreparedPoint:
    id: str
    texts: dict[str, str]
    payload: dict[str, Any]

    def has_same_text(self, existing_payload: dict[str, Any] | None) -> bool:
        return (
            existing_payload is not None
            and existing_payload.get(FINGERPRINT_FIELD) == self.payload[FINGERPRINT_FIELD]
        )


def _prepare(spec: CollectionSpec, point: dict[str, Any]) -> PreparedPoint:
    texts = {name: point[name] for name in spec.text_fields}
    return PreparedPoint(
        id=str(uuid5(NAMESPACE_URL, f"{spec.name}:{point['id']}")),
        texts=texts,
        payload={**point["payload"], FINGERPRINT_FIELD: _fingerprint(spec, texts)},
    )


def _fingerprint(spec: CollectionSpec, texts: dict[str, str]) -> str:
    return hashlib.sha256("\n".join((spec.embedding.model, *texts.values())).encode()).hexdigest()[:16]


def _dense_sizes(vectors: Any) -> dict[str, int]:
    if isinstance(vectors, models.VectorParams):
        return {UNNAMED_VECTOR: vectors.size}
    return {name: params.size for name, params in (vectors or {}).items()}


def _overwrites(points: list[PreparedPoint]) -> list[models.OverwritePayloadOperation]:
    return [
        models.OverwritePayloadOperation(
            overwrite_payload=models.SetPayload(payload=point.payload, points=[point.id])
        )
        for point in points
    ]


class QdrantDataStore:
    def __init__(self, client: QdrantClient, embedding_factory: Any | None = None) -> None:
        self.client = client
        self._embedding_factory = embedding_factory or TextEmbedding
        self._models: dict[str, Any] = {}
        self._loaded_ids: defaultdict[str, set[str]] = defaultdict(set)

    def ensure_collections(self) -> None:
        existing = {collection.name for collection in self.client.get_collections().collections}
        for kind, spec in SPECS.items():
            if spec.name in existing and not self._has_layout(spec):
                self.client.delete_collection(collection_name=spec.name)
                existing.discard(spec.name)
            if spec.name not in existing:
                self._create_collection(spec)
            self._create_payload_indexes(spec.name, PAYLOAD_INDEXES[kind])

    def _has_layout(self, spec: CollectionSpec) -> bool:
        params = self.client.get_collection(spec.name).config.params
        same_dense = _dense_sizes(params.vectors) == spec.dense_sizes()
        return same_dense and set(params.sparse_vectors or {}) == spec.sparse_names()

    def upsert(self, kind: str, points: Iterable[dict[str, Any]]) -> Counter:
        spec = SPECS[kind]
        stats = Counter(vectorises=0, inchanges=0)
        with tqdm(desc=f"Indexation {spec.name}", unit="docs") as progress:
            for batch in batched(points, BATCH_SIZE):
                stats.update(self._upsert_batch(spec, [_prepare(spec, point) for point in batch]))
                progress.update(len(batch))
        return stats

    def _upsert_batch(self, spec: CollectionSpec, points: list[PreparedPoint]) -> Counter:
        collection = spec.name
        existing = self._existing_payloads(collection, points)
        to_embed = [point for point in points if not point.has_same_text(existing.get(point.id))]
        to_refresh = [
            point for point in points if point not in to_embed and existing[point.id] != point.payload
        ]
        if to_embed:
            self.client.upsert(collection_name=collection, points=self._embed(spec, to_embed))
        if to_refresh:
            self.client.batch_update_points(
                collection_name=collection, update_operations=_overwrites(to_refresh)
            )
        self._loaded_ids[collection].update(point.id for point in points)
        return Counter(vectorises=len(to_embed), inchanges=len(points) - len(to_embed))

    def _existing_payloads(self, collection: str, points: list[PreparedPoint]) -> dict[str, dict[str, Any]]:
        records = self.client.retrieve(
            collection_name=collection,
            ids=[point.id for point in points],
            with_payload=True,
            with_vectors=False,
        )
        return {str(record.id): record.payload or {} for record in records}

    def load_state(self, kind: str, label: str) -> LoadState | None:
        return LoadState.from_dict(self._metadata(COLLECTIONS[kind]).get(label))

    def save_load_state(self, kind: str, label: str, state: LoadState) -> None:
        collection = COLLECTIONS[kind]
        metadata = {**self._metadata(collection), label: state.to_dict()}
        self.client.update_collection(collection_name=collection, metadata=metadata)

    def _metadata(self, collection: str) -> dict[str, Any]:
        return self.client.get_collection(collection).config.metadata or {}

    def purge_unloaded(self, excluded: Collection[str] = ()) -> dict[str, int]:
        return {
            collection: self._purge(collection)
            for collection in COLLECTIONS.values()
            if collection not in excluded
        }

    def _purge(self, collection: str) -> int:
        loaded = self._loaded_ids[collection]
        stale = [point_id for point_id in self._point_ids(collection) if str(point_id) not in loaded]
        for batch in batched(stale, PURGE_BATCH_SIZE):
            self.client.delete(
                collection_name=collection,
                points_selector=models.PointIdsList(points=batch),
                wait=True,
            )
        return len(stale)

    def _point_ids(self, collection: str) -> Iterator[models.ExtendedPointId]:
        offset = None
        while True:
            records, offset = self.client.scroll(
                collection_name=collection,
                limit=SCROLL_SIZE,
                offset=offset,
                with_payload=False,
                with_vectors=False,
            )
            yield from (record.id for record in records)
            if offset is None:
                return

    def search_recipes(
        self, description: str, *, limit: int = 10, recipe_type: str | None = None
    ) -> models.QueryResponse:
        spec = SPECS[RECIPE]
        conditions = [_match("type", recipe_type)] if recipe_type else []
        return self.client.query_points(
            collection_name=spec.name,
            query=self._query_vector(spec, description),
            query_filter=_filter(conditions),
            limit=limit,
            with_payload=True,
        )

    def search_products(
        self,
        ingredient: str,
        *,
        limit: int = 10,
        basic_food: bool | None = None,
        brand: str | None = None,
        nutri_score_min: str | None = None,
        nova_max: int | None = None,
    ) -> models.QueryResponse:
        spec = SPECS[PRODUCT]
        query_filter = _filter(product_conditions(basic_food, brand, nutri_score_min, nova_max))
        vector = self._query_vector(spec, ingredient)
        prefetch = [
            models.Prefetch(query=vector, using=name, filter=query_filter, limit=limit)
            for name in spec.dense_fields
        ]
        prefetch.append(
            models.Prefetch(
                query=keyword_document(ingredient),
                using=spec.keyword_vector,
                filter=query_filter,
                limit=limit,
            )
        )
        return self.client.query_points(
            collection_name=spec.name,
            prefetch=prefetch,
            query=models.FusionQuery(fusion=models.Fusion.RRF),
            limit=limit,
            with_payload=True,
        )

    def _create_collection(self, spec: CollectionSpec) -> None:
        # Vecteurs et index HNSW stockés sur disque (memory-map) plutôt qu'en RAM.
        # Le conteneur partage ~8 Gio avec la JVM, Postgres, Mongo et les modèles
        # d'embeddings ; garder ~67 000 points vectoriels hors du tas évite un
        # dépassement mémoire (OOM) à l'indexation, au prix d'une latence accrue,
        # acceptable pour une preuve de concept.
        dense = {name: _dense_params(size) for name, size in spec.dense_sizes().items()}
        self.client.create_collection(
            collection_name=spec.name,
            vectors_config=dense[UNNAMED_VECTOR] if spec.is_unnamed else dense,
            sparse_vectors_config={
                name: models.SparseVectorParams(
                    modifier=models.Modifier.IDF, index=models.SparseIndexParams(on_disk=True)
                )
                for name in spec.sparse_names()
            },
        )

    def _create_payload_indexes(self, name: str, indexes: dict[str, models.PayloadSchemaType]) -> None:
        for field, schema in indexes.items():
            self.client.create_payload_index(
                collection_name=name, field_name=field, field_schema=schema, wait=True
            )

    def _embed(self, spec: CollectionSpec, points: list[PreparedPoint]) -> list[models.PointStruct]:
        dense = {
            name: self._embed_texts(spec.embedding, [point.texts[text_field] for point in points])
            for name, text_field in spec.dense_fields.items()
        }
        return [
            models.PointStruct(
                id=point.id, vector=_point_vector(spec, dense, index, point), payload=point.payload
            )
            for index, point in enumerate(points)
        ]

    def _embed_texts(self, embedding: EmbeddingSpec, texts: list[str]) -> list[list[float]]:
        # Trier par longueur regroupe des textes de taille voisine dans chaque lot et
        # réduit le remplissage (padding) que le modèle calcule pour rien.
        order = sorted(range(len(texts)), key=lambda index: len(texts[index]))
        vectors = self._model(embedding).embed(
            [embedding.passage_prefix + texts[index] for index in order], batch_size=EMBED_BATCH_SIZE
        )
        result: list[list[float]] = [[] for _ in texts]
        for index, vector in zip(order, vectors, strict=True):
            result[index] = vector.tolist()
        return result

    def _query_vector(self, spec: CollectionSpec, text: str) -> list[float]:
        embedding = spec.embedding
        return next(iter(self._model(embedding).embed([embedding.query_prefix + text]))).tolist()

    def _model(self, embedding: EmbeddingSpec) -> Any:
        if embedding.model not in self._models:
            self._models[embedding.model] = self._embedding_factory(model_name=embedding.model)
        return self._models[embedding.model]


def _point_vector(
    spec: CollectionSpec, dense: dict[str, list[list[float]]], index: int, point: PreparedPoint
) -> Any:
    if spec.is_unnamed:
        return dense[UNNAMED_VECTOR][index]
    vector: dict[str, Any] = {name: vectors[index] for name, vectors in dense.items()}
    if spec.keyword_vector and spec.keyword_field:
        vector[spec.keyword_vector] = keyword_document(point.texts[spec.keyword_field])
    return vector


def product_conditions(
    basic_food: bool | None, brand: str | None, nutri_score_min: str | None, nova_max: int | None
) -> list[models.FieldCondition]:
    conditions = []
    if basic_food is not None:
        conditions.append(_match("produitDeBase", basic_food))
    if brand:
        conditions.append(_match("marques", brand.strip().casefold()))
    if nutri_score_min:
        conditions.append(_match_any("nutriScore", grades_at_least(nutri_score_min)))
    if nova_max is not None:
        conditions.append(models.FieldCondition(key="nova", range=models.Range(lte=nova_max)))
    return conditions


def grades_at_least(minimum: str) -> list[str]:
    grade = minimum.casefold()
    if grade not in NUTRI_SCORE_GRADES:
        raise ValueError("nutri_score_min must be one of A, B, C, D or E.")
    return list(NUTRI_SCORE_GRADES[: NUTRI_SCORE_GRADES.index(grade) + 1])


def run_qdrant_loads(
    connections: DatabaseConnections, limit: int | None, skip_up_to_date: bool = False
) -> dict[str, dict[str, int]]:
    store = QdrantDataStore(connections.qdrant)
    store.ensure_collections()
    summary = {
        source.label: load_source(connections, store, source, limit, skip_up_to_date)
        for source in DOCUMENT_SOURCES
    }
    if limit is None:
        summary["supprimes"] = store.purge_unloaded(_skipped_collections(summary))
    return summary


def load_source(
    connections: DatabaseConnections,
    store: QdrantDataStore,
    source: DocumentSource,
    limit: int | None,
    skip_up_to_date: bool = False,
) -> dict[str, int]:
    source_limit = resolve_limit(source.kind, limit)
    state = requested_state(connections.postgres, source.raw_source, source_limit, SPECS[source.kind].version)
    if skip_up_to_date and is_up_to_date(store.load_state(source.kind, source.label), state):
        print(f"Qdrant : {source.label} déjà à jour, ignoré")
        return {"dejaAJour": 1}
    stats = _load(connections, store, source, source_limit)
    store.save_load_state(source.kind, source.label, state)
    return stats


def _load(
    connections: DatabaseConnections,
    store: QdrantDataStore,
    source: DocumentSource,
    limit: int | None,
) -> dict[str, int]:
    print(f"Qdrant : {source.label}...")
    stats: Counter = Counter()
    documents = stratified_sample(
        source.documents(connections.postgres, stats), limit, category_of(source.kind)
    )
    stats.update(store.upsert(source.kind, map(source.to_point, documents)))
    return dict(stats)


def _skipped_collections(summary: dict[str, dict[str, int]]) -> set[str]:
    return {COLLECTIONS[source.kind] for source in DOCUMENT_SOURCES if "dejaAJour" in summary[source.label]}


def _dense_params(size: int) -> models.VectorParams:
    return models.VectorParams(
        size=size,
        distance=models.Distance.COSINE,
        on_disk=True,
        hnsw_config=models.HnswConfigDiff(on_disk=True),
    )


def _filter(conditions: list[models.FieldCondition]) -> models.Filter | None:
    return models.Filter(must=conditions) if conditions else None


def _match(key: str, value: Any) -> models.FieldCondition:
    return models.FieldCondition(key=key, match=models.MatchValue(value=value))


def _match_any(key: str, values: list[str]) -> models.FieldCondition:
    return models.FieldCondition(key=key, match=models.MatchAny(any=values))
