from __future__ import annotations

import os
import unittest
from collections import Counter
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

import numpy as np
import psycopg
from psycopg import sql
from psycopg.types.json import Jsonb
from qdrant_client import QdrantClient
from qdrant_client.http import models

from extract.extract import CNF_SOURCE, KAGGLE_SOURCE, OFF_SOURCE
from load.load_state import LoadState
from load.mongo_storage import _changed_groups
from load.qdrant_storage import COLLECTIONS, SPECS, QdrantDataStore, run_qdrant_loads
from off_storage import TABLE as OFF_TABLE
from off_storage import saved_groups, store_off_products
from raw_models import RawArtifact, RawRecord
from raw_storage import RawDataStore
from transform.cnf_foods import cnf_food_documents
from transform.ingredient_identity import ingredient_key
from transform.off_products import clean_off_product, off_product_documents
from transform.qdrant_points import product_point, recipe_point
from transform.raw_records import RawRow
from transform.recipes import clean_recipe, recipe_documents
from transform.transform import DOCUMENT_SOURCES, PRODUCT, RECIPE

OFF_DOCUMENT_SOURCE = DOCUMENT_SOURCES[2]

RECIPE_RAW = {
    "recipe_title": "Poulet simple",
    "category": "Dinner",
    "description": "Un souper rapide",
    "ingredients": ["500 g chicken breast", "salt"],
    "ingredients_canonical": ["chicken breast", "salt"],
    "directions": ["Cook the chicken.", "Season to taste."],
    "course_list": ["main"],
    "is_vegan": "False",
}

OFF_RAW = {
    "code": "001234",
    "product_name": "Poulet bio",
    "generic_name": "Poitrine de poulet",
    "brands": "Marque A, Marque B",
    "categories_en": "Meats, Chicken",
    "countries_tags": "en:canada",
    "nutriscore_grade": "b",
    "nova_group": "2",
    "proteins_100g": "23.5",
    "fat_100g": "",
}

RECIPE_VECTOR_SIZE = SPECS[RECIPE].embedding.size


class FixedEmbedding:
    def __init__(self, model_name: str) -> None:
        self.size = next(spec.embedding.size for spec in SPECS.values() if spec.embedding.model == model_name)

    def embed(self, texts, batch_size=None):
        for _ in texts:
            yield np.ones(self.size, dtype=np.float32)


def word_keywords(text: str) -> models.SparseVector:
    indices = sorted({sum(map(ord, word.casefold())) for word in text.split()})
    return models.SparseVector(indices=indices, values=[1.0] * len(indices))


POSTGRES_DSN = os.getenv(
    "ELT_TEST_POSTGRES_DSN", "postgresql://postgres:postgres@localhost:5432/open_food_facts"
)


class TestConnection(psycopg.Connection):
    schema = ""

    def close(self) -> None:
        if not self.closed:
            self.rollback()
            self.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(self.schema)))
            self.commit()
        super().close()


def raw_database(records: dict[tuple[str, str], list[dict]] | None = None) -> TestConnection:
    connection = _connect_to_test_schema()
    RawDataStore(connection).initialize_schema()
    for (source, path), payloads in (records or {}).items():
        _insert_artifact(connection, source, path, [RawRecord(o, p) for o, p in enumerate(payloads, 1)])
    connection.commit()
    return connection


def _connect_to_test_schema() -> TestConnection:
    try:
        connection = TestConnection.connect(POSTGRES_DSN, connect_timeout=3)
    except psycopg.OperationalError as error:
        raise unittest.SkipTest(f"PostgreSQL indisponible : {error}") from error
    connection.schema = f"test_{uuid4().hex}"
    connection.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(connection.schema)))
    connection.execute(sql.SQL("SET search_path TO {}").format(sql.Identifier(connection.schema)))
    return connection


def _insert_artifact(
    connection: psycopg.Connection, source: str, path: str, records: list[RawRecord]
) -> None:
    artifact_id = connection.execute(
        "INSERT INTO raw_artifacts (source, relative_path, media_type, encoding, sha256, imported_at)"
        " VALUES (%s, %s, 'text/csv', 'utf-8', %s, now()) RETURNING artifact_id",
        (source, path, path),
    ).fetchone()[0]
    if source == OFF_SOURCE:
        store_off_products(connection, records)
        return
    with connection.cursor() as cursor:
        cursor.executemany(
            "INSERT INTO raw_records VALUES (%s, %s, %s, '')",
            [(artifact_id, record.ordinal, Jsonb(record.payload)) for record in records],
        )


def row(payload: dict) -> RawRow:
    return RawRow(artifact_id=1, ordinal=7, payload=payload)


class RecipeTests(unittest.TestCase):
    def test_ingredient_key_normalizes_accents_and_ligatures(self) -> None:
        self.assertEqual(ingredient_key("Œufs frais"), "oeufs-frais")

    def test_recipe_is_cleaned_with_stable_identity(self) -> None:
        first = clean_recipe(row(RECIPE_RAW))

        self.assertEqual(first["_id"], clean_recipe(row(RECIPE_RAW))["_id"])
        self.assertEqual(first["type"], ["Plat principal"])
        self.assertEqual(first["nbIngredients"], 2)
        self.assertEqual(
            first["ingredients"][0],
            {"nom": "chicken breast", "cle": "chicken-breast", "texteOriginal": "500 g chicken breast"},
        )
        self.assertIs(first["regime"]["vegan"], False)
        self.assertEqual(first["refBrut"], {"artifactId": 1, "ordinal": 7})

    def test_duplicate_recipes_keep_first_occurrence(self) -> None:
        postgres = raw_database(
            {
                (KAGGLE_SOURCE, "kaggle-recipes/recipes_extended.json"): [
                    RECIPE_RAW,
                    {**RECIPE_RAW, "description": "Autre description"},
                ]
            }
        )
        stats: Counter = Counter()

        with closing(postgres):
            documents = list(recipe_documents(postgres, stats))

        self.assertEqual([document["description"] for document in documents], ["Un souper rapide"])
        self.assertEqual(stats["doublons"], 1)

    def test_recipe_without_ingredients_is_rejected(self) -> None:
        self.assertIsNone(clean_recipe(row({"recipe_title": "Vide"})))

    def test_recipe_point_keeps_only_search_fields(self) -> None:
        point = recipe_point(clean_recipe(row(RECIPE_RAW)))

        self.assertEqual(set(point["payload"]), {"identifiant", "type", "regimes", "minutesTotales"})
        self.assertIn("Poulet simple", point["text"])
        self.assertIn("chicken breast", point["text"])

    def test_recipe_point_carries_constraints(self) -> None:
        constraints = {
            "is_vegetarian": True,
            "is_gluten_free": False,
            "est_prep_time_min": 10,
            "est_cook_time_min": 15,
        }

        payload = recipe_point(clean_recipe(row({**RECIPE_RAW, **constraints})))["payload"]

        self.assertIn("vegetarien", payload["regimes"])
        self.assertNotIn("sansGluten", payload["regimes"])
        self.assertEqual(payload["minutesTotales"], 25)

    def test_recipe_point_text_is_written_as_sentences(self) -> None:
        point = recipe_point(clean_recipe(row({**RECIPE_RAW, "tastes": '["savory"]', "cook_speed": "fast"})))

        self.assertEqual(
            point["text"],
            "Poulet simple. Dinner. Un souper rapide. Tastes: savory. fast cooking. "
            "Ingredients: chicken breast, salt.",
        )


class OffProductTests(unittest.TestCase):
    def test_north_american_product_is_cleaned(self) -> None:
        product = clean_off_product(row(OFF_RAW))

        self.assertEqual(product["_id"], "off:001234")
        self.assertIs(product["produitDeBase"], False)
        self.assertEqual(product["marques"], ["Marque A", "Marque B"])
        self.assertEqual(product["nutriScore"], "b")
        self.assertEqual(product["nova"], 2)
        self.assertEqual(product["nutriments"], {"proteins": 23.5})
        self.assertEqual(product["cles"], ["poitrine-de-poulet", "poulet-bio"])

    def test_product_outside_north_america_is_rejected(self) -> None:
        self.assertIsNone(clean_off_product(row({**OFF_RAW, "countries_tags": "en:france"})))

    def test_unknown_quality_values_are_not_fabricated(self) -> None:
        product = clean_off_product(row({**OFF_RAW, "nutriscore_grade": "unknown", "nova_group": "x"}))

        self.assertIsNone(product["nutriScore"])
        self.assertIsNone(product["nova"])

    def test_product_point_text_is_written_as_sentences(self) -> None:
        point = product_point(clean_off_product(row(OFF_RAW)))

        self.assertEqual(
            point["text"],
            "Poulet. Poitrine de poulet. Brand: Marque A, Marque B. Categories: Meats, Chicken.",
        )

    def test_product_point_name_text_keeps_only_names(self) -> None:
        point = product_point(clean_off_product(row(OFF_RAW)))

        self.assertEqual(point["nameText"], "Poulet. Poitrine de poulet.")

    def test_product_point_keeps_only_filter_fields(self) -> None:
        point = product_point(clean_off_product(row(OFF_RAW)))

        self.assertEqual(
            point["payload"],
            {
                "identifiant": "off:001234",
                "produitDeBase": False,
                "marques": ["marque a", "marque b"],
                "nutriScore": "b",
                "nova": 2,
            },
        )

    def test_documents_are_read_from_postgres_and_filtered(self) -> None:
        postgres = raw_database(
            {(OFF_SOURCE, "off.csv"): [OFF_RAW, {**OFF_RAW, "code": "9", "countries_tags": "en:france"}]}
        )
        with closing(postgres):
            documents = list(off_product_documents(postgres, Counter()))

        self.assertEqual([document["_id"] for document in documents], ["off:001234"])


class CnfFoodTests(unittest.TestCase):
    def test_food_is_joined_with_group_and_nutrients(self) -> None:
        postgres = raw_database(
            {
                (CNF_SOURCE, "cnf/FOOD GROUP.csv"): [
                    {"FoodGroupID": "11", "FoodGroupName": "Vegetables", "FoodGroupNameF": "Légumes"}
                ],
                (CNF_SOURCE, "cnf/NUTRIENT NAME.csv"): [
                    {
                        "NutrientID": "203",
                        "NutrientCode": "203",
                        "NutrientSymbol": "PROT",
                        "NutrientName": "PROTEIN",
                        "NutrientNameF": "PROTÉINES",
                        "NutrientUnit": "g",
                    }
                ],
                (CNF_SOURCE, "cnf/NUTRIENT AMOUNT.csv"): [
                    {"FoodID": "42", "NutrientID": "203", "NutrientValue": "0.93", "StandardError": ""}
                ],
                (CNF_SOURCE, "cnf/FOOD NAME.csv"): [
                    {
                        "FoodID": "42",
                        "FoodGroupID": "11",
                        "FoodDescription": "Carrots, raw",
                        "FoodDescriptionF": "Carottes crues",
                    }
                ],
            }
        )

        with closing(postgres):
            [food] = list(cnf_food_documents(postgres, Counter()))

        self.assertEqual(food["_id"], "cnf:42")
        self.assertIs(food["produitDeBase"], True)
        self.assertEqual(food["categorie"], "Légumes")
        self.assertEqual(food["nutriments"]["PROT"]["valeur"], 0.93)
        self.assertNotIn("erreurType", food["nutriments"]["PROT"])
        self.assertEqual(food["cles"], ["carottes-crues", "carrots-raw"])


class QdrantTests(unittest.TestCase):
    def setUp(self) -> None:
        self.enterContext(patch("load.qdrant_storage.keyword_document", word_keywords))
        self.enterContext(patch("load.qdrant_storage.TextEmbedding", FixedEmbedding))
        self.client = QdrantClient(":memory:")
        self.store = QdrantDataStore(self.client)
        self.store.ensure_collections()

    def tearDown(self) -> None:
        self.client.close()

    def test_collection_with_another_vector_size_is_recreated(self) -> None:
        collection = COLLECTIONS[RECIPE]
        self.client.delete_collection(collection_name=collection)
        self.client.create_collection(
            collection_name=collection,
            vectors_config=models.VectorParams(size=384, distance=models.Distance.COSINE),
        )

        self.store.ensure_collections()

        self.assertEqual(
            self.client.get_collection(collection).config.params.vectors.size, RECIPE_VECTOR_SIZE
        )

    def test_product_collection_has_name_text_and_keyword_vectors(self) -> None:
        params = self.client.get_collection(COLLECTIONS[PRODUCT]).config.params

        self.assertEqual(set(params.vectors), {"nom", "texte"})
        self.assertEqual(set(params.sparse_vectors), {"mots"})

    def test_product_search_finds_exact_name_first(self) -> None:
        carrot = product_point(clean_off_product(row({**OFF_RAW, "code": "3", "product_name": "Carottes"})))
        chicken = product_point(clean_off_product(row(OFF_RAW)))
        self.store.upsert(PRODUCT, [chicken, carrot])

        result = self.store.search_products("Carottes", limit=2)

        self.assertEqual(result.points[0].payload["identifiant"], "off:3")

    def test_product_search_applies_filters(self) -> None:
        preferred = product_point(clean_off_product(row(OFF_RAW)))
        filtered = product_point(
            clean_off_product(
                row({**OFF_RAW, "code": "2", "brands": "Autre", "nutriscore_grade": "d", "nova_group": "4"})
            )
        )
        self.store.upsert(PRODUCT, [preferred, filtered])

        result = self.store.search_products(
            "poulet", basic_food=False, brand="Marque A", nutri_score_min="B", nova_max=2
        )

        self.assertEqual([point.payload["identifiant"] for point in result.points], ["off:001234"])

    def test_recipe_search_filters_by_type(self) -> None:
        self.store.upsert(RECIPE, [recipe_point(clean_recipe(row(RECIPE_RAW)))])

        self.assertEqual(len(self.store.search_recipes("souper", recipe_type="Plat principal").points), 1)
        self.assertEqual(len(self.store.search_recipes("souper", recipe_type="dessert").points), 0)

    def test_qdrant_is_fed_from_postgres(self) -> None:
        postgres = raw_database(
            {
                (KAGGLE_SOURCE, "kaggle-recipes/recipes_extended.json"): [RECIPE_RAW],
                (OFF_SOURCE, "off.csv"): [OFF_RAW],
            }
        )
        connections = SimpleNamespace(postgres=postgres, qdrant=self.client)

        with closing(postgres):
            summary = run_qdrant_loads(connections, limit=None)

        self.assertEqual(summary["recettes"]["vectorises"], 1)
        self.assertEqual(summary["produits OFF"]["vectorises"], 1)
        self.assertEqual(summary["aliments CNF"]["vectorises"], 0)

    def test_full_load_purges_points_not_reloaded(self) -> None:
        self.add_stale_recipe_point()

        summary = self.load_recipes(limit=None)

        self.assertEqual(summary["supprimes"], {"recipes": 1, "ingredients": 0})
        self.assertEqual(self.client.count("recipes").count, 1)

    def test_limited_load_keeps_points_not_reloaded(self) -> None:
        self.add_stale_recipe_point()

        summary = self.load_recipes(limit=10)

        self.assertNotIn("supprimes", summary)
        self.assertEqual(self.client.count("recipes").count, 2)

    def test_reload_does_not_embed_unchanged_text_again(self) -> None:
        point = recipe_point(clean_recipe(row(RECIPE_RAW)))
        self.store.upsert(RECIPE, [point])

        stats = self.store.upsert(RECIPE, [point])

        self.assertEqual(stats, {"vectorises": 0, "inchanges": 1})

    def test_reload_refreshes_payload_without_embedding(self) -> None:
        point = recipe_point(clean_recipe(row(RECIPE_RAW)))
        self.store.upsert(RECIPE, [point])
        retyped = {**point, "payload": {**point["payload"], "type": ["dessert"]}}

        stats = self.store.upsert(RECIPE, [retyped])

        self.assertEqual(stats["vectorises"], 0)
        self.assertEqual(len(self.store.search_recipes("souper", recipe_type="dessert").points), 1)

    def test_reload_embeds_changed_text(self) -> None:
        point = recipe_point(clean_recipe(row(RECIPE_RAW)))
        self.store.upsert(RECIPE, [point])

        stats = self.store.upsert(RECIPE, [{**point, "text": point["text"] + " épicé"}])

        self.assertEqual(stats["vectorises"], 1)

    def test_up_to_date_source_is_skipped_and_not_purged(self) -> None:
        self.load_recipes(limit=None)

        summary = self.load_recipes(limit=None, skip_up_to_date=True)

        self.assertEqual(summary["recettes"], {"dejaAJour": 1})
        self.assertEqual(summary["supprimes"], {})
        self.assertEqual(self.client.count("recipes").count, 1)

    def test_source_loaded_with_a_limit_is_reloaded_without_limit(self) -> None:
        self.load_recipes(limit=10)

        summary = self.load_recipes(limit=None, skip_up_to_date=True)

        self.assertEqual(summary["recettes"]["inchanges"], 1)

    def add_stale_recipe_point(self) -> None:
        self.client.upsert(
            "recipes",
            [
                models.PointStruct(
                    id=str(uuid4()), vector=[1.0] * RECIPE_VECTOR_SIZE, payload={"recipe_id": "ancien"}
                )
            ],
        )

    def load_recipes(self, limit: int | None, skip_up_to_date: bool = False) -> dict:
        postgres = raw_database({(KAGGLE_SOURCE, "kaggle-recipes/recipes_extended.json"): [RECIPE_RAW]})
        connections = SimpleNamespace(postgres=postgres, qdrant=self.client)
        with closing(postgres):
            return run_qdrant_loads(connections, limit=limit, skip_up_to_date=skip_up_to_date)


class OffGroupReplayTests(unittest.TestCase):
    def test_only_changed_product_groups_are_replaced(self) -> None:
        products = [{"code": str(code), "product_name": f"Produit {code}"} for code in range(50)]
        with closing(raw_database()) as postgres:
            store_off_products(postgres, self.records(products))
            before = self.ordinals(postgres)

            changed = [{**products[0], "product_name": "Renommé"}, *products[1:]]
            store_off_products(postgres, self.records(changed))
            after = self.ordinals(postgres)

        self.assertEqual(len(after), 50)
        self.assertEqual(after["0"][1], "Renommé")
        unchanged = [code for code in before if before[code][2] != before["0"][2]]
        self.assertTrue(all(after[code][0] == before[code][0] for code in unchanged))

    def test_inserted_line_does_not_change_other_groups(self) -> None:
        products = [{"code": str(code), "product_name": f"Produit {code}"} for code in range(50)]
        with closing(raw_database()) as postgres:
            store_off_products(postgres, self.records(products))
            first = saved_groups(postgres)
            store_off_products(
                postgres, self.records([{"code": "nouveau", "product_name": "Nouveau"}, *products])
            )
            second = saved_groups(postgres)

        self.assertEqual(sum(first.get(group) != fingerprint for group, fingerprint in second.items()), 1)

    @staticmethod
    def records(products: list[dict]) -> list[RawRecord]:
        return [RawRecord(ordinal, product) for ordinal, product in enumerate(products, 1)]

    @staticmethod
    def ordinals(postgres: psycopg.Connection) -> dict[str, tuple]:
        rows = postgres.execute(
            sql.SQL("SELECT code, record_ordinal, product_name, groupe FROM {}").format(
                sql.Identifier(OFF_TABLE)
            )
        )
        return {code: (ordinal, name, group) for code, ordinal, name, group in rows}


class ChangedGroupsTests(unittest.TestCase):
    def test_full_previous_load_reloads_only_changed_groups(self) -> None:
        store = SimpleNamespace(loaded_groups=lambda label: {1: "a", 2: "b", 3: "c"})

        changed = _changed_groups(
            store, OFF_DOCUMENT_SOURCE, LoadState("v1", None), None, {1: "a", 2: "x", 4: "d"}
        )

        self.assertEqual(changed, [2, 3, 4])

    def test_limited_previous_load_needs_a_full_reload(self) -> None:
        store = SimpleNamespace(loaded_groups=lambda label: {1: "a"})

        self.assertIsNone(_changed_groups(store, OFF_DOCUMENT_SOURCE, LoadState("v1", 500), None, {1: "b"}))

    def test_unknown_previous_groups_need_a_full_reload(self) -> None:
        store = SimpleNamespace(loaded_groups=lambda label: {})

        self.assertIsNone(_changed_groups(store, OFF_DOCUMENT_SOURCE, LoadState("v1", None), None, {1: "b"}))


class LoadStateTests(unittest.TestCase):
    def test_full_load_covers_any_limit(self) -> None:
        self.assertTrue(LoadState("v1", None).covers(LoadState("v1", 500)))

    def test_limited_load_does_not_cover_a_larger_load(self) -> None:
        self.assertFalse(LoadState("v1", 500).covers(LoadState("v1", None)))
        self.assertFalse(LoadState("v1", 500).covers(LoadState("v1", 1000)))

    def test_other_version_is_not_covered(self) -> None:
        self.assertFalse(LoadState("v1", None).covers(LoadState("v2", None)))


class RawDataStoreTests(unittest.TestCase):
    def test_same_file_is_not_ingested_twice(self) -> None:
        with TemporaryDirectory() as directory, closing(raw_database()) as postgres:
            artifact = self.artifact(Path(directory))
            store = RawDataStore(postgres)
            store.ingest(artifact, [RawRecord(1, {"a": 1})])

            self.assertIsNone(store.ingest(artifact, [RawRecord(1, {"a": 1})]))

    def test_missing_file_already_in_postgres_is_skipped(self) -> None:
        with TemporaryDirectory() as directory, closing(raw_database()) as postgres:
            artifact = self.artifact(Path(directory))
            store = RawDataStore(postgres)
            store.ingest(artifact, [RawRecord(1, {"a": 1})])
            artifact.path.unlink()

            self.assertIsNone(store.ingest(artifact, []))

    def test_missing_unknown_file_is_an_error(self) -> None:
        with TemporaryDirectory() as directory, closing(raw_database()) as postgres:
            artifact = self.artifact(Path(directory))
            artifact.path.unlink()

            with self.assertRaises(FileNotFoundError):
                RawDataStore(postgres).ingest(artifact, [])

    def test_old_unlogged_tables_become_durable(self) -> None:
        with closing(raw_database()) as postgres:
            postgres.execute("ALTER TABLE raw_records SET UNLOGGED")
            postgres.execute("ALTER TABLE raw_artifacts SET UNLOGGED")

            RawDataStore(postgres).initialize_schema()
            unlogged = postgres.execute(
                "SELECT count(*) FROM pg_class "
                "WHERE relnamespace = current_schema()::regnamespace AND relpersistence = 'u'"
            ).fetchone()[0]

        self.assertEqual(unlogged, 0)

    def test_unchanged_file_is_skipped_without_hashing(self) -> None:
        with TemporaryDirectory() as directory, closing(raw_database()) as postgres:
            artifact = self.artifact(Path(directory))
            store = RawDataStore(postgres)
            store.ingest(artifact, [RawRecord(1, {"a": 1})])

            with patch.object(RawDataStore, "_hash_file", side_effect=AssertionError("relu")):
                self.assertIsNone(store.ingest(artifact, [RawRecord(1, {"a": 1})]))

    @staticmethod
    def artifact(directory: Path) -> RawArtifact:
        path = directory / "off.csv"
        path.write_text("a,b", encoding="utf-8")
        return RawArtifact(OFF_SOURCE, path, "off.csv", "utf-8", "text/csv")


if __name__ == "__main__":
    unittest.main()
