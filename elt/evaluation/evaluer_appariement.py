"""Teste automatiquement les 10 cas publiés de POST /apparier_ingredient.

Usage : python elt/evaluation/evaluer_appariement.py [--api URL] [--tous] [--csv FICHIER]
"""

from __future__ import annotations

import csv
import json
import re
import sys
import time
from argparse import ArgumentParser, Namespace
from pathlib import Path
from statistics import median
from typing import Any
from urllib.error import URLError
from urllib.request import Request, urlopen

DIRECTORY = Path(__file__).parent
DEFAULT_API = "http://localhost:80"
PUBLIC_TEST_SET = "jeu_test_appariement_public.json"
EXTRA_TEST_SET = "jeu_test_appariement_supplementaire.json"
PASSING_RATE = 0.6
MARKS = {"valide": "+", "piege": "!", "neutre": " "}
COLUMNS = (
    "Cas",
    "Ingrédient",
    "Premier candidat",
    "Marque",
    "Score",
    "Bons produits sur 5",
    "Pièges",
    "Résultat",
)
LABELS = {1.0: "RÉUSSI", 0.5: "PARTIEL", 0.0: "ÉCHOUÉ"}


def read_json(name: str) -> Any:
    return json.loads((DIRECTORY / name).read_text(encoding="utf-8"))


def find_candidates(api: str, query: dict[str, Any]) -> list[dict[str, Any]]:
    request = Request(
        f"{api}/apparier_ingredient",
        data=json.dumps(query).encode(),
        headers={"Content-Type": "application/json"},
    )
    with urlopen(request, timeout=120) as response:
        return json.load(response)["candidats"]


def verdict(name: str, rules: dict[str, str]) -> str:
    if _matches(rules["piege"], name):
        return "piege"
    if _matches(rules["valide"], name) and not _matches(rules["exclu"], name):
        return "valide"
    return "neutre"


def _matches(pattern: str, name: str) -> bool:
    return bool(pattern) and re.search(pattern, name, re.IGNORECASE) is not None


def score(verdicts: list[str]) -> float:
    if "valide" not in verdicts:
        return 0.0
    return 0.5 if "piege" in verdicts else 1.0


def contract_errors(query: dict[str, Any], candidates: list[dict[str, Any]]) -> list[str]:
    errors = []
    scores = [candidate["score"] for candidate in candidates]
    if scores != sorted(scores, reverse=True):
        errors.append("les scores ne sont pas décroissants")
    if len(candidates) > query["limite"]:
        errors.append("la limite est dépassée")
    basic_food = query.get("produitDeBase")
    if basic_food is not None and any(c["produitDeBase"] is not basic_food for c in candidates):
        errors.append("le filtre produitDeBase n'est pas respecté")
    return errors


def evaluate_case(api: str, case: dict[str, Any], rules: dict[str, str]) -> tuple[float, list[Any]]:
    candidates = find_candidates(api, case["requete"])
    verdicts = [verdict(candidate["nomProduit"], rules) for candidate in candidates]
    errors = contract_errors(case["requete"], candidates)
    points = 0.0 if errors else score(verdicts)
    print_case(case, points, candidates, verdicts, errors)
    return points, table_row(case, points, candidates, verdicts)


def table_row(
    case: dict[str, Any], points: float, candidates: list[dict[str, Any]], verdicts: list[str]
) -> list[Any]:
    best = candidates[0] if candidates else {"nomProduit": "aucun", "score": 0.0}
    return [
        case["id"],
        case["requete"]["ingredient"],
        best["nomProduit"],
        brands(best),
        f"{best['score']:.3f}".replace(".", ","),
        verdicts.count("valide"),
        verdicts.count("piege"),
        LABELS[points].capitalize(),
    ]


def write_table(path: Path, rows: list[list[Any]]) -> None:
    with path.open("w", encoding="utf-8-sig", newline="") as output:
        csv.writer(output, delimiter=";").writerows([COLUMNS, *rows])
    print(f"Tableau enregistré dans {path}")


def evaluate(api: str, test_set: dict[str, Any], judgements: dict[str, Any], rows: list[list[Any]]) -> bool:
    print(f"\n{test_set['nom']}\n")
    total, durations = 0.0, []
    for case in test_set["cas"]:
        started = time.perf_counter()
        points, row = evaluate_case(api, case, judgements[case["id"]])
        total += points
        rows.append(row)
        durations.append((time.perf_counter() - started) * 1000)
    count = len(test_set["cas"])
    print(f"\nTotal : {total:g}/{count} ({total / count:.0%}), temps médian {median(durations):.0f} ms")
    return total / count >= PASSING_RATE


def brands(candidate: dict[str, Any]) -> str:
    return ", ".join(candidate.get("marques") or []) or "marque inconnue"


def display_name(candidate: dict[str, Any]) -> str:
    if candidate["produitDeBase"]:
        return f"{candidate['nomProduit']} (produit de base)"
    return f"{candidate['nomProduit']} ({brands(candidate)})"


def print_case(
    case: dict[str, Any],
    points: float,
    candidates: list[dict[str, Any]],
    verdicts: list[str],
    errors: list[str],
) -> None:
    print(f"{LABELS[points]:8} {case['id']:4} {case['requete']['ingredient']}")
    for candidate, result in zip(candidates, verdicts, strict=True):
        print(f"    {MARKS[result]} {candidate['score']:.3f}  {display_name(candidate)}")
    for error in errors:
        print(f"    ERREUR : {error}")


def parse_arguments() -> Namespace:
    parser = ArgumentParser(description="Teste les cas publiés de /apparier_ingredient.")
    parser.add_argument("--api", default=DEFAULT_API, help="adresse de l'API")
    parser.add_argument("--tous", action="store_true", help="ajoute les cas de l'équipe")
    parser.add_argument("--csv", type=Path, help="enregistre le tableau des résultats")
    return parser.parse_args()


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    arguments = parse_arguments()
    judgements = read_json("jugements_appariement.json")
    names = [PUBLIC_TEST_SET, EXTRA_TEST_SET] if arguments.tous else [PUBLIC_TEST_SET]
    rows: list[list[Any]] = []
    try:
        results = [evaluate(arguments.api, read_json(name), judgements, rows) for name in names]
    except URLError as error:
        print(f"API inaccessible à {arguments.api} : {error}")
        return 2
    if arguments.csv:
        write_table(arguments.csv, rows)
    print("\nSeuil de 60 % atteint" if all(results) else "\nSeuil de 60 % non atteint")
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
