from __future__ import annotations

from typing import Any

from transform.values import join_sentences, labelled


def recipe_point(recipe: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": recipe["identifiant"],
        "text": recipe_search_text(recipe),
        "payload": {
            "identifiant": recipe["identifiant"],
            "type": recipe["type"],
            "regimes": [name for name, respected in recipe["regime"].items() if respected],
            "minutesTotales": _total_minutes(recipe),
        },
    }


def product_point(product: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": product["identifiant"],
        "text": product_search_text(product),
        "nameText": product_name_text(product),
        "payload": {
            "identifiant": product["identifiant"],
            "produitDeBase": product["produitDeBase"],
            "marques": [brand.casefold() for brand in product["marques"]],
            "nutriScore": product["nutriScore"],
            "nova": product["nova"],
        },
    }


def _total_minutes(recipe: dict[str, Any]) -> int | None:
    durations = (recipe["minutesPreparation"], recipe["minutesCuisson"])
    return None if None in durations else sum(durations)


def recipe_search_text(recipe: dict[str, Any]) -> str:
    return join_sentences(
        recipe["nom"],
        recipe["categorie"] or "",
        recipe["description"],
        labelled("Tastes", recipe["gouts"]),
        _cooking(recipe),
        labelled("Ingredients", [ingredient["nom"] for ingredient in recipe["ingredients"]]),
    )


def product_name_text(product: dict[str, Any]) -> str:
    name = _name(product)
    return join_sentences(
        name,
        _other_name(product, name),
        *(product.get("nomsAlternatifs") or []),
        product.get("nomGenerique") or "",
    )


def product_search_text(product: dict[str, Any]) -> str:
    """Le texte vectorisé utilise les noms nettoyés (voir ``description_cleaning``)."""
    name = _name(product)
    categories = product.get("categoriesPrecises", product.get("categories")) or [product["categorie"] or ""]
    return join_sentences(
        name,
        labelled("Also known as", [_other_name(product, name), *(product.get("nomsAlternatifs") or [])]),
        product.get("nomGenerique") or "",
        labelled("Brand", product["marques"]),
        labelled("Categories", categories),
        labelled("Ingredients", [product.get("ingredientsTexte") or ""]),
    )


def _cooking(recipe: dict[str, Any]) -> str:
    speed = f"{recipe['vitesseCuisson']} cooking" if recipe["vitesseCuisson"] else ""
    difficulty = f"{recipe['difficulte']} difficulty" if recipe["difficulte"] else ""
    return ", ".join(part for part in (speed, difficulty) if part)


def _name(product: dict[str, Any]) -> str:
    return product.get("nomNettoye") or product["nomProduit"]


def _other_name(product: dict[str, Any], name: str) -> str:
    other = product.get("nomEnNettoye") or product.get("nomEn") or ""
    return "" if other.casefold() == name.casefold() else other
