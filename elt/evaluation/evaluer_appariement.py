"""Rejoue les jeux de test d'appariement sur l'API et note les cinq premiers candidats.

Usage : python elt/evaluation/evaluer_appariement.py [url de l'API]
"""

from __future__ import annotations

import json
import re
import sys
import time
from pathlib import Path
from statistics import median
from typing import Any
from urllib.request import Request, urlopen

DIRECTORY = Path(__file__).parent
DEFAULT_API = "http://localhost:80"
TEST_SETS = ("jeu_test_appariement_public.json", "jeu_test_appariement_supplementaire.json")
MARKS = {"valide": "+", "piege": "!", "neutre": " "}


def read_json(name: str) -> Any:
    return json.loads((DIRECTORY / name).read_text(encoding="utf-8"))


def candidate_names(api: str, query: dict[str, Any]) -> list[str]:
    request = Request(
        f"{api}/apparier_ingredient",
        data=json.dumps(query).encode(),
        headers={"Content-Type": "application/json"},
    )
    with urlopen(request, timeout=120) as response:
        return [candidate["nomProduit"] for candidate in json.load(response)["candidats"]]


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


def evaluate(api: str, test_set: dict[str, Any], judgements: dict[str, Any]) -> None:
    print(f"\n{test_set['nom']}")
    total, durations = 0.0, []
    for case in test_set["cas"]:
        started = time.perf_counter()
        names = candidate_names(api, case["requete"])
        durations.append((time.perf_counter() - started) * 1000)
        verdicts = [verdict(name, judgements[case["id"]]) for name in names]
        total += score(verdicts)
        print_case(case, names, verdicts)
    print(f"Total : {total:g}/{len(test_set['cas'])} (temps médian {median(durations):.0f} ms)")


def print_case(case: dict[str, Any], names: list[str], verdicts: list[str]) -> None:
    print(f"{case['id']:4} {score(verdicts):g}  {case['requete']['ingredient']}")
    for name, result in zip(names, verdicts, strict=True):
        print(f"       {MARKS[result]} {name}")


def main() -> None:
    api = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_API
    judgements = read_json("jugements_appariement.json")
    for name in TEST_SETS:
        evaluate(api, read_json(name), judgements)


if __name__ == "__main__":
    main()
