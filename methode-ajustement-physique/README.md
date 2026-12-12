# Méthode « ajustement physique »

Une des méthodes du projet, sur la branche `methode/ajustement-physique`. Le problème, les entrées, la sortie et la définition d'un matériau sont dans le socle,
`PROJET.md`, à la racine du dépôt. Ce dossier contient tout ce qui est propre à cette méthode.

## Principe

- On rassemble, pour chaque point de la surface, toutes ses mesures sur toutes les vues et toutes les LED.
- Un ajustement physique par objet cherche quelques lobes de reflet partagés. La couleur diffuse de chaque point est
  éliminée par le calcul : elle ne pèse jamais sur le choix du matériau.
- Un encodeur appris par point est prévu en complément. Il n'est pas commencé.

La proposition complète est dans `proposition-methode.md`. Elle n'est pas validée par les encadrants.

## État au 2026-12-12

| Étape de la proposition | État |
|---|---|
| Mesures par point | Faites et vérifiées sur `lego`, `rock` et `sneakers` (E007 à E009) |
| A. Ce que le dôme permet de distinguer | Faite (E007, E009) |
| B. Ajustement physique en simulation | Faite sur `rock` (E010). Critères atteints, avec des réglages choisis sur la scène de test |
| C. Ajustement physique sur le réel | À faire |
| D à H. Encodeur appris, hybride, palier à une vue, validation, références | À faire |

Rien n'est encore montré sur de vraies images. Les chiffres, les réserves et ce qui reste à faire sont dans
`TRACKER.md`.

## Contenu du dossier

| Fichier | Contenu |
|---|---|
| `TRACKER.md` | Suivi de la méthode : questions, décisions, journal, expériences E001 à E010, bibliographie, prochaines étapes |
| `proposition-methode.md` | La méthode proposée, son plan d'expériences, ses critères de réussite |
| `choix-de-la-methode.md` | Le rapport d'état de l'art qui fonde ce choix de méthode |
| `mesures-par-point.md` | Le code : comment le lancer, format de la table des mesures, vérifications, temps de calcul |
| `matseg/` | Le code Python |
| `tests/` | Les tests |
| `pyproject.toml`, `uv.lock` | L'environnement Python de la méthode, géré par `uv` |

## Lancer

Depuis ce dossier, avec la racine des données dans `MATERIALS_SEG_DATA` :

```
uv sync
uv run pytest
```

Les commandes de chaque étape sont dans `mesures-par-point.md`. Les sorties vont dans `runs/`, qui n'est pas
versionné.

## Conventions de ce dossier

- Les chemins sont donnés depuis ce dossier, et les commandes se lancent depuis ce dossier.
- Font exception `PROJET.md`, `AGENTS.md` et les chemins qui commencent par `docs/` : ils partent de la racine du
  dépôt. `docs/martine.md` est donc la doc commune sur les données.
- Cette branche ne modifie rien hors de ce dossier (règles dans `AGENTS.md`).
