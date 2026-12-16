"""Stockage PostgreSQL append-only des artefacts et enregistrements bruts.

La couche brute est reconstruite à partir des sources, jamais modifiée en place.
On optimise donc le chargement pour la vitesse :

* tables journalisées : PostgreSQL vide une table ``UNLOGGED`` après un arrêt brusque,
  et un clone sans fichiers bruts ne pourrait pas la reconstruire ;
* ``COPY ... FROM STDIN`` au lieu de ``INSERT``, bien plus rapide en masse ;
* index secondaires créés une seule fois, après le chargement.

CNF et Kaggle vont dans ``raw_records`` (JSONB); Open Food Facts va dans sa
propre table typée ``off_products`` (voir ``off_storage``).
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable
from datetime import UTC, datetime

import psycopg
from psycopg import sql

from extract.extract import OFF_SOURCE
from off_storage import GROUPS_TABLE, store_off_products
from off_storage import TABLE as OFF_TABLE
from raw_models import RawArtifact, RawRecord

DURABLE_TABLES = ("raw_artifacts", "raw_records", OFF_TABLE, GROUPS_TABLE)


class RawDataStore:
    """Persiste les données brutes sans leur appliquer de règle métier."""

    def __init__(self, connection: psycopg.Connection) -> None:
        self._connection = connection

    def initialize_schema(self) -> None:
        """Crée les tables brutes sans les index secondaires et journalise les anciennes."""
        self._connection.execute(
            """
            CREATE TABLE IF NOT EXISTS raw_artifacts (
                artifact_id   BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
                source        TEXT        NOT NULL,
                relative_path TEXT        NOT NULL,
                media_type    TEXT        NOT NULL,
                encoding      TEXT        NOT NULL,
                sha256        TEXT        NOT NULL,
                imported_at   TIMESTAMPTZ NOT NULL,
                record_count  BIGINT      NOT NULL DEFAULT 0,
                UNIQUE (source, relative_path, sha256)
            );
            """
        )
        self._connection.execute(
            """
            ALTER TABLE raw_artifacts
                ADD COLUMN IF NOT EXISTS file_size BIGINT,
                ADD COLUMN IF NOT EXISTS modified_ns BIGINT;
            """
        )
        self._connection.execute(
            """
            CREATE TABLE IF NOT EXISTS raw_records (
                artifact_id    BIGINT NOT NULL REFERENCES raw_artifacts(artifact_id),
                record_ordinal BIGINT NOT NULL,
                payload_json   JSONB  NOT NULL,
                payload_sha256 TEXT   NOT NULL,
                PRIMARY KEY (artifact_id, record_ordinal)
            );
            """
        )
        self._log_unlogged_tables()
        self._connection.commit()

    def _log_unlogged_tables(self) -> None:
        rows = self._connection.execute(
            """
            SELECT relname FROM pg_class
            WHERE relnamespace = current_schema()::regnamespace
                AND relpersistence = 'u' AND relname = ANY(%s)
            ORDER BY array_position(%s, relname::text)
            """,
            (list(DURABLE_TABLES), list(DURABLE_TABLES)),
        ).fetchall()
        for (table,) in rows:
            self._connection.execute(sql.SQL("ALTER TABLE {} SET LOGGED").format(sql.Identifier(table)))

    def create_indexes(self) -> None:
        """Crée les index secondaires une fois le chargement terminé."""
        self._connection.execute(
            """
            CREATE INDEX IF NOT EXISTS raw_records_payload_sha256_index
                ON raw_records (artifact_id, payload_sha256);
            """
        )
        # Index par source : le chargement de la BD2/BD3 sélectionne une source
        # (recettes, CNF, OFF) en lisant cet index plutôt qu'en balayant toute
        # la table raw_artifacts. Les enregistrements d'un artefact sont ensuite
        # lus via la clé primaire (artifact_id, record_ordinal), déjà indexée.
        self._connection.execute(
            """
            CREATE INDEX IF NOT EXISTS raw_artifacts_source_index
                ON raw_artifacts (source);
            """
        )
        self._connection.commit()

    def ingest(self, artifact: RawArtifact, records: Iterable[RawRecord]) -> int | None:
        """Enregistre un artefact une seule fois par contenu et chemin source.

        La taille et la date de modification sont vérifiées avant l'empreinte :
        un fichier intact n'est même pas relu (13 Go pour Open Food Facts).
        Dans un clone, les fichiers bruts sont absents : le dump restauré suffit.
        """
        if self._restored_without_file(artifact) or self._same_file_on_disk(artifact):
            return None
        artifact_hash = self._hash_file(artifact)

        with self._connection.transaction():
            if self._artifact_exists(artifact, artifact_hash):
                self._remember_file_stat(artifact, artifact_hash)
                return None
            artifact_id = self._insert_artifact(artifact, artifact_hash)
            self._remember_file_stat(artifact, artifact_hash)
            record_count = self._write_records(artifact, artifact_id, records)
            self._connection.execute(
                "UPDATE raw_artifacts SET record_count = %s WHERE artifact_id = %s",
                (record_count, artifact_id),
            )

        return record_count

    def _restored_without_file(self, artifact: RawArtifact) -> bool:
        if artifact.path.exists():
            return False
        known = self._connection.execute(
            "SELECT 1 FROM raw_artifacts WHERE source = %s AND relative_path = %s LIMIT 1",
            (artifact.source, artifact.relative_path),
        ).fetchone()
        return known is not None

    def _same_file_on_disk(self, artifact: RawArtifact) -> bool:
        stat = artifact.path.stat()
        latest = self._connection.execute(
            """
            SELECT file_size, modified_ns FROM raw_artifacts
            WHERE source = %s AND relative_path = %s
            ORDER BY artifact_id DESC LIMIT 1
            """,
            (artifact.source, artifact.relative_path),
        ).fetchone()
        return latest == (stat.st_size, stat.st_mtime_ns)

    def _remember_file_stat(self, artifact: RawArtifact, artifact_hash: str) -> None:
        stat = artifact.path.stat()
        self._connection.execute(
            """
            UPDATE raw_artifacts SET file_size = %s, modified_ns = %s
            WHERE source = %s AND relative_path = %s AND sha256 = %s
            """,
            (stat.st_size, stat.st_mtime_ns, artifact.source, artifact.relative_path, artifact_hash),
        )

    def _artifact_exists(self, artifact: RawArtifact, artifact_hash: str) -> bool:
        existing_artifact = self._connection.execute(
            """
            SELECT artifact_id
            FROM raw_artifacts
            WHERE source = %s AND relative_path = %s AND sha256 = %s
            """,
            (artifact.source, artifact.relative_path, artifact_hash),
        ).fetchone()
        return existing_artifact is not None

    def _insert_artifact(self, artifact: RawArtifact, artifact_hash: str) -> int:
        return self._connection.execute(
            """
            INSERT INTO raw_artifacts (
                source, relative_path, media_type, encoding, sha256, imported_at
            ) VALUES (%s, %s, %s, %s, %s, %s)
            RETURNING artifact_id
            """,
            (
                artifact.source,
                artifact.relative_path,
                artifact.media_type,
                artifact.encoding,
                artifact_hash,
                datetime.now(UTC),
            ),
        ).fetchone()[0]

    def _write_records(self, artifact: RawArtifact, artifact_id: int, records: Iterable[RawRecord]) -> int:
        if artifact.source == OFF_SOURCE:
            return store_off_products(self._connection, records)
        return self._copy_records(artifact_id, records)

    def _copy_records(self, artifact_id: int, records: Iterable[RawRecord]) -> int:
        """Charge les enregistrements via COPY FROM STDIN (chemin le plus rapide)."""
        record_count = 0

        with (
            self._connection.cursor() as cursor,
            cursor.copy(
                """
                COPY raw_records (
                    artifact_id, record_ordinal, payload_json, payload_sha256
                ) FROM STDIN
                """
            ) as copy,
        ):
            for record in records:
                payload_json = json.dumps(
                    record.payload,
                    ensure_ascii=False,
                    separators=(",", ":"),
                    allow_nan=False,
                )
                payload_sha256 = hashlib.sha256(payload_json.encode("utf-8")).hexdigest()
                copy.write_row((artifact_id, record.ordinal, payload_json, payload_sha256))
                record_count += 1

        return record_count

    @staticmethod
    def _hash_file(artifact: RawArtifact) -> str:
        digest = hashlib.sha256()
        with artifact.path.open("rb") as source_file:
            for chunk in iter(lambda: source_file.read(1_048_576), b""):
                digest.update(chunk)

        return digest.hexdigest()
