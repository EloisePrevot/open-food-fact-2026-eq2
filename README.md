## Lancer le projet

- Prérequis : Docker
- Données : téléchargées depuis la Release GitHub `snapshots`, (`elt/raw/` inutile sauf pour commencer de 0)
- Premier lancement : ~10-15 min (build des images + restauration PostgreSQL, MongoDB, Qdrant)
- Prêt quand `/heartbeat` répond 200
- API : `http://localhost` (port 80) · Frontend : `http://localhost:8081`

```sh
docker compose up -d --build
curl http://localhost/heartbeat
docker compose down        # arrêter
docker compose down -v     # effacer les données, puis relancer up -d --build
```

Pour lancer le vrai pipeline elt de A-Z:
```
docker compose up -d --build
docker compose logs -f backend
docker compose exec backend sh /app/elt/reload.sh
```

Pour commencer de 0 directement (ne pas utiliser le dump):
```
docker compose down -v
SNAPSHOTS_URL=http://invalid docker compose up -d --build
```


---

## Routes

### `GET /heartbeat`

- Paquet : aucun

```json
{"nomApplication": "Open Food Facts"}
```

### `GET /extracted_data`

- Paquet : aucun
- Format : nombre d'enregistrements bruts stockés, par source

```json
{"nbProduitsAlimentairesScannes": 51429, "nbProduitsAlimentairesDeBase": 5690, "nbRecettesCuisine": 10000}
```

### `GET /transformed_data`

- Paquet : aucun
- Format : `indicateursDeQualite` = nb de produits ayant chaque indicateur ; `categoriesProduitAlimentaire` = nb de produits par catégorie

```json
{
  "indicateursDeQualite": {"NutriScore": 42266, "Nova": 35259, "EcoScore": 16547},
  "categoriesProduitAlimentaire": {
    "Légumes et produits végétaux": 785,
    "Produits de boulangerie": 441,
    "Produits de volaille": 418,
    "...": "..."
  }
}
```

### `GET /donnees_brutes/{identifiant}`

- Paquet : aucun
- Identifiants : `off:<code-barres>` · `cnf:<FoodID>` · `recipe:<hash>`
- Format : `chargeUtile` = enregistrement tel qu'acquis (noms, langues, valeurs vides d'origine)
- Identifiant inexistant : 404

```json
{
  "identifiant": "off:00000028",
  "source": "open_food_facts",
  "dateIngestion": "2026-11-03T03:25:47Z",
  "chargeUtile": {
    "url": "http://world-en.openfoodfacts.org/product/00000028/hershey-s-syrup",
    "code": "00000028",
    "owner": "",
    "brands": "Hershey’s",
    "...": "..."
  }
}
```

Autres sources :

| Identifiant | `source` | Début de `chargeUtile` |
| --- | --- | --- |
| `cnf:2` | `canadian_nutrient_file` | `{"FoodID": "2", "FoodCode": "2", "CountryCode": "", ...}` |
| `recipe:d05b7086851f9c45d10cb57e437ea1988e9c21897a26aabffabd4684a1946f07` | `extended_recipes_dataset` | `{"tastes": ["spicy", "bitter", "savory"], "category": "Air Fryer Recipes", ...}` |

```json
{"message": "Aucun enregistrement pour l'identifiant off:inexistant"}
```

### `GET /readme`

- Paquet : aucun
- Format : texte, contenu de `README.md`

### `GET /type`

- Paquet : aucun

```json
{
  "typesRecette": ["Accompagnement", "Boisson", "Collation", "Dessert", "Déjeuner",
                   "Entrée", "Pain", "Plat principal", "Sauce", "Soupe"]
}
```

### `POST /apparier_ingredient`

- Paquet :

```json
{"ingredient": "500 ml de lait 2 %", "produitDeBase": null, "limite": 2}
```

- Format : candidats triés par score décroissant ; `produitDeBase` null = aucun filtre
- Notre réponse ajoute `nutriScore`, `nova`, `marques` à chaque candidat

```json
{
  "ingredient": "500 ml de lait 2 %",
  "candidats": [
    {
      "identifiant": "off:0055872021011",
      "nomProduit": "Lait 2%",
      "score": 0.994975723573783,
      "produitDeBase": false,
      "nutriScore": "b",
      "nova": null,
      "marques": []
    },
    {
      "identifiant": "off:0055872024012",
      "nomProduit": "Lait 2%",
      "score": 0.994975723573783,
      "produitDeBase": false,
      "nutriScore": "b",
      "nova": 1,
      "marques": [
        "Québon"
      ]
    }
  ]
}
```

### `POST /recette`

- Paquet : `{"typeRecette": str | null, "description": str | null, "limite": int}`
- Format : `typeRecette` filtre, `description` classe ; `description` null = `score` null, sans ordre imposé

Avec description :

```json
{"typeRecette": null, "description": "un plat léger à préparer en vingt minutes", "limite": 2}
```

```json
{
  "recettes": [
    {
      "identifiant": "recipe:4979fc2633c10775c3a54cf29f4be3f270fb1a9d7bfe51cc0c2694cb0508f2b7",
      "nom": "Épinards à citron à la bouche",
      "type": [
        "Boisson"
      ],
      "nbIngredients": 4,
      "score": 0.8244488835334778
    },
    {
      "identifiant": "recipe:e508ad4d043b45c77696317f452c6c646b65a650afc6815a7c83f6082d3a0b8d",
      "nom": "Salade de maïs et d'oignon vert",
      "type": [
        "Accompagnement",
        "Boisson"
      ],
      "nbIngredients": 8,
      "score": 0.8217571973800659
    }
  ]
}
```

Type seul:

```json
{"typeRecette": "Dessert", "description": null, "limite": 2}
```

```json
{
  "recettes": [
    {
      "identifiant": "recipe:5f6570e515de374e8c05bbdc55351c3212286114f27c7a5b53f9ca8e49397de1",
      "nom": "Air Fryer S'Mores",
      "type": ["Dessert"],
      "nbIngredients": 3,
      "score": null
    },
    {
      "identifiant": "recipe:c2a47795ad9b3e1408e3f1837d91c8bb3e66a4774d4b1188d75b2c1b43429adb",
      "nom": "Mini gâteau au chocolat noir avec gel de beurre brun",
      "type": ["Dessert"],
      "nbIngredients": 13,
      "score": null
    }
  ]
}
```

### `POST /cuisiner`

- Paquet :

```json
{
  "identifiantRecette": "recipe:d05b7086851f9c45d10cb57e437ea1988e9c21897a26aabffabd4684a1946f07",
  "marque": null,
  "nutriScoreMin": null,
  "novaMax": null,
  "preferenceProduitDeBase": null,
  "limiteParIngredient": 1
}
```

- Format : produits recommandés par ingrédient ; `ingredientsSansCorrespondance` = ingrédients sans produit qui respecte les filtres

```json
{
  "identifiantRecette": "recipe:d05b7086851f9c45d10cb57e437ea1988e9c21897a26aabffabd4684a1946f07",
  "nomRecette": "Tranches de pommes de terre de friteuse d'air avec sauce à tremper",
     "ingredients": [
        {
          "ingredientTexte": "3/4 cup ketchup",
          "produits": [
            {
              "identifiant": "cnf:2494",
              "nomProduit": "Tomates, ketchup (catsup)",
              "marque": null,
              "nutriScore": "d",
              "nova": null,
              "produitDeBase": true,
              "score": 0.8353659380362736
            }
          ]
        },
        {
          "ingredientTexte": "1/2 cup beer",
          "produits": [
            {
              "identifiant": "off:0876976000128",
              "nomProduit": "Bière Joufflue, Blanche de style belge",
              "marque": "Archibald",
              "nutriScore": null,
              "nova": 3,
              "produitDeBase": false,
              "score": 0.3913868141944984
            }
          ]
        },
    "..."
  ],
  "ingredientsSansCorrespondance": []
}
```

---

## Échelle des scores de similarité

- Score = vient du reclasseur qui donne un score pour les ingrédients, vient du modèle e5-large pour les recettes
- Modèle : On utilise intfloat/multilingual-e5-large pour les recettes et paraphrase-multilingual-MiniLM-L12-v2 pour les ingrédients (trouver les candidats similaires) avec un reclasseur cross-encoder/mmarco-mMiniLMv2-L12-H384-v1
- Bornes : 0 à 1 pour les ingrédients et -1 à 1 pour les recettes, mais en principe elles tombent entre 0,75 et 0,85; plus haut = plus similaire ; listes triées par score décroissant
- Les routes `/apparier_ingredient` et `/cuisiner` ont la même échelle, mais pas `/recette` qui en a une différente
- `/recette` : `score` null quand `description` est null

### Mesures 

`/apparier_ingredient`, 10 cas publiés, `limite` 5:

*Note: pour chaque ingrédient, on met le score du meilleur candidat (1er) et du dernier des 5 (5e), soit la plage de scores d'une réponse réelle. Les ingrédients sont les 10 cas publiés du jeu de test sur Brio*

| Ingrédient | 1er    | 5e     |
| --- |--------|--------|
| 2 tasses de farine tout usage | 0.960  | 0.798  |
| beurre d'arachide crémeux | 0.999  | 0.599  |
| 500 ml de lait 2 % | 0.995  | 0.960  |
| 1 gousse d'ail (`produitDeBase` true) | 0.927  | 0.100  |
| 1 boîte de tomates italiennes en dés | 0.959  | 0.369  |
| 1/2 tasse d'huile d'olive extra vierge | 0.9998 | 0.9985 |
| 1 c. à thé d'extrait de vanille | 0.9995 | 0.824  |
| 500 ml de bouillon de légumes | 0.913  | 0.452  |
| 1/2 tasse de chapelure | 0.512  | 0.044  |
| 1 pincée de sel | 0.549  | 0.235  |

`/recette`, `limite` 5 :

| Description | 1er   | 5e    |
| --- |-------|-------|
| quelque chose de réconfortant pour un souper d'hiver | 0.824 | 0.819 |
| un plat léger à préparer en vingt minutes | 0.824 | 0.818 |
| de quoi recevoir sans passer la journée en cuisine | 0.801 | 0.790 |
| un dessert au chocolat pour un anniversaire | 0.843 | 0.829 |

Requêtes sans rapport de sens (1er résultat) :

| Route | Requête | 1er   |
| --- | --- |-------|
| `/apparier_ingredient` | pneu de voiture | 0.143 |
| `/apparier_ingredient` | ordinateur portable | 0.046 |
| `/apparier_ingredient` | billet d'avion | 0.076 |
| `/apparier_ingredient` | crayon à mine | 0.479 |
| `/recette` | réparer un pneu de voiture | 0.760 |
| `/recette` | installer un logiciel sur un ordinateur | 0.750 |

### Interprétation des scores

Nous observons les plages suivantes : 
- ingrédient 0.51-0.999, 
- recette 0.790-0.843, 
- sans rapport < 0.479 pour les ingrédients et autour de 0.75 pour les recettes. On voit que les bons résultats des recettes sont pour la plupart au-dessus de 0.8 ; en dessous, ceci peut être ambigu.
- L'écart est grand entre le premier et le 5e ingrédient pour faire une bonne sélection, surtout quand les ingrédients n'ont plus de rapport (comme avec ails et ailes)

Notre encodage reste élevé pour les choses qui n'ont pas rapport, mais ça ne veut pas dire qu'il ne fonctionne pas, car les choses qui ont rapport sont plus élevées. Le modèle est ainsi, le score se lit mal, il n'est comme pas à l'échelle.
L'écart entre une vraie demande et une demande sans rapport est petit.
De plus, lorsque les ingrédients sont ambigus, on ne peut pas toujours s'y fier. Par exemple, quelque chose sans rapport a 0,479, ce qui est proche de 0,512 pour la chapelure.