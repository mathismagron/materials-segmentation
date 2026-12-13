# Méthode « ajustement physique »

Une des méthodes du projet, sur la branche `methode/ajustement-physique`. Le problème, les entrées, la sortie et la définition d'un matériau sont dans le socle,
`PROJET.md`, à la racine du dépôt. Ce dossier contient tout ce qui est propre à cette méthode.

## Principe

- On rassemble, pour chaque point de la surface, toutes ses mesures sur toutes les vues et toutes les LED.
- Un ajustement physique par objet cherche quelques lobes de reflet partagés. La couleur diffuse de chaque point est
  éliminée par le calcul : elle ne pèse jamais sur le choix du matériau.
- Un encodeur appris par point est prévu en complément. Il n'est pas commencé.

La proposition complète est dans `proposition-methode.md`. Elle n'est pas validée par les encadrants.

## État au 2026-12-13

| Étape de la proposition | État |
|---|---|
| Mesures par point | Faites et vérifiées sur `lego`, `rock`, `sneakers`, `moka_pot` et les deux sphères de calibration (E007 à E009, E013) |
| A. Ce que le dôme permet de distinguer | Faite (E007, E009) |
| B. Ajustement physique en simulation | Faite (E010), complétée par la coupe de graphe sur tous les points (E011) et les métaux colorés (E012) |
| C. Ajustement physique sur le réel | Commencée (E013, E016). `rock` sort en 1 matériau, ce qui seul ne prouve rien (E015). Échoue sur les deux sphères et sur `moka_pot` : le reflet net est mieux mesuré depuis E016, mais pas encore décidé |
| Revue critique et chaîne révisée | Faites (E015, E016). La chaîne d'origine tombe à 1 matériau sur un contrôle hors de la famille du modèle. La chaîne révisée est la chaîne par défaut depuis le 2026-12-12, sans être validée |
| Portage sur PyTorch et GPU | Fait pour les parties lourdes (E017). Mêmes étiquettes que le code d'origine |
| Preuve par pics de reflet, par morceaux de surface | Essai hors chaîne (E018, `matseg/pics.py`). Critères figés tenus sur les deux sphères et sur `rock`. Trois objets seulement, non validé, pas branché sur la chaîne. Ne tient pas une frontière sans arête (E019, `matseg/descente.py`, critères non tenus). Groupes sans morceaux fixes : mieux, critères non tenus (E020, `matseg/groupes.py`). Sur `lego`, le taux dépend de la géométrie et coupe un flanc à tort (E021, `matseg/profil.py`) |
| D à H. Encodeur appris, hybride, palier à une vue, validation, références | À faire |

Deux chaînes existent dans `matseg/chaine.py` :

- `segmenter_revisee` (E016), la chaîne par défaut depuis le 2026-12-12 : coûts robustes, mesures saturées en
  bornes basses, normale affinée par matériau, nombre de matériaux décidé par l'énergie de l'étiquetage. Elle règle
  cuivre contre or, or contre acier et l'aluminium seul, et tient mieux hors famille (ARI moyen de 0,19 à 0,56).
  Elle ne tient pas tous ses critères figés : deux scènes à lobe hors modèle reculent, le matériau minoritaire
  reste rejeté.
- `segmenter`, la chaîne d'origine (E011 à E014), gardée pour rejouer ces expériences. En simulation dans la
  famille du modèle, elle marche sur des régions étendues. Elle échoue hors famille, sur les matériaux en trop des
  métaux et sur un matériau minoritaire.

Sur le réel, aucune des deux ne sépare encore un objet à plusieurs matériaux. La chaîne révisée est choisie par
défaut, pas validée. Chiffres, réserves et suite dans `TRACKER.md`.

## Contenu du dossier

| Fichier | Contenu |
|---|---|
| `TRACKER.md` | Suivi de la méthode : questions, décisions, journal, expériences E001 à E021, bibliographie, prochaines étapes |
| `proposition-methode.md` | La méthode proposée, son plan d'expériences, ses critères de réussite |
| `choix-de-la-methode.md` | Le rapport d'état de l'art qui fonde ce choix de méthode |
| `mesures-par-point.md` | Le code : comment le lancer, format de la table des mesures, vérifications, temps de calcul, chaîne de segmentation |
| `matseg/` | Le code Python |
| `tests/` | Les tests |
| `modal_vitesse.py` | Lanceur d'une commande de `matseg` sur un GPU loué chez Modal. N'envoie que `matseg/` |
| `pyproject.toml`, `uv.lock` | L'environnement Python de la méthode, géré par `uv`. PyTorch en fait partie depuis E017 |

## Lancer

Depuis ce dossier, avec la racine des données dans `MATERIALS_SEG_DATA` :

```
uv sync
uv run pytest
```

Les commandes de chaque étape sont dans `mesures-par-point.md`. Les sorties vont dans `runs/`, qui n'est pas
versionné. Le bilan de la revue (E015 à E017) se régénère avec `uv run python -m matseg.bilan`, dans
`runs/E015_bilan/`.

## Conventions de ce dossier

- Les chemins sont donnés depuis ce dossier, et les commandes se lancent depuis ce dossier.
- Font exception `PROJET.md`, `AGENTS.md` et les chemins qui commencent par `docs/` : ils partent de la racine du
  dépôt. `docs/martine.md` est donc la doc commune sur les données.
- Cette branche ne modifie rien hors de ce dossier (règles dans `AGENTS.md`).
