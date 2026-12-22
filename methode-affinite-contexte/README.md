# Méthode « affinités en contexte »

Segmentation par matériau d'un objet photographié sous plusieurs vues et plusieurs éclairages. Un réseau lit toute la
scène et prédit, pour chaque paire de cellules, si c'est le même matériau. La partition la plus vraisemblable donne les
matériaux et leur nombre. Le réseau n'a jamais vu d'image réelle ni de scène du banc : il s'entraîne sur des scènes 3D
procédurales calculées à la volée.

Le problème est défini dans `PROJET.md`. Les idées de départ sont dans [`IDEES_RECHERCHE.md`](IDEES_RECHERCHE.md), le
suivi et les expériences dans [`TRACKER.md`](TRACKER.md).

## Étapes

1. **Extraction** (`extraction.py`) : pour une pose de référence, les mesures de chaque pixel sous chaque LED, et celles
   des autres vues au même point de la surface. Ombres portées par lancer de rayons vers chaque LED.
2. **Descripteurs** (`descripteurs.py`), le même code pour le réel et la simulation :
   - une stéréophotométrie robuste par pixel donne la base diffuse et la normale. L'écart à la normale lissée du
     maillage est le micro-relief ;
   - le reflet restant est rangé selon l'angle au miroir, en unités d'un diélectrique ordinaire (F0 = 0,04) ;
   - la couleur n'entre que par trois canaux, centrés sur la scène.
3. **Réseau** (`modele.py`) : convolutions, transformeur sur toutes les zones de l'objet, puis un vecteur `z` par cellule.
   La log-cote « même matériau » vaut `biais - |z_i - z_j|^2`.
4. **Partition** (`partition.py`) : regroupement par liaison moyenne à plusieurs seuils, et choix de la partition la plus
   en accord avec toutes les paires. K sort du calcul.

L'entraînement (`entrainement.py`) tire à chaque pas huit scènes du simulateur (`simulateur.py`, `geometrie_sim.py`) :
formes, caméras, nombre et place des LED, matériaux, usure, micro-relief, imprimés et recolorations au hasard.

## Installation et commandes

Depuis `methode-affinite-contexte/`, avec `MATERIALS_SEG_DATA` défini :

```powershell
uv sync
uv run pytest
uv run python -m affinite_contexte.extraction martine moka_pot d8 --poses 0
uv run python -m affinite_contexte.prediction --poids runs/<nom>/dernier.pt --sortie runs/<nom>/pred
uv run python -m affinite_contexte.notation runs/<nom>/pred
```

Entraînement et évaluation complète sur Modal :

```powershell
modal run modal_app.py::caches
modal run --detach modal_app.py::train --nom t01 --options '{"minutes": 60}'
modal run modal_app.py::pred --nom t01 --porte complet
```

Sur Vulcan : `sbatch cluster/entrainer_vulcan.sbatch`, puis `POIDS=... sbatch cluster/predire_vulcan.sbatch`.

## Règles tenues par le code

- La prédiction tourne sous `GARDE_VERITE`, qui interdit toute lecture de `verite/`. Seul `notation.py` la lit.
- Les objets fermés (`garde.py`) ne peuvent pas être ouverts.
- Aucun nom d'objet et aucun nombre de LED n'apparaissent dans la méthode. `plan.py` ne liste que les cas à évaluer.
- Le contrôle de recoloration `exr_v1` est identique au bit près à celui de `fix/hybride-controle-permutation`
  (`tests/test_recoloration.py`).
