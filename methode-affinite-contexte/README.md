# Méthode « affinités en contexte »

Segmentation par matériau d'un objet photographié sous plusieurs vues et plusieurs éclairages. Un réseau lit toute la
scène et prédit, pour chaque paire de cellules, si c'est le même matériau. La partition la plus vraisemblable donne les
matériaux et leur nombre. Le réseau n'a jamais vu d'image réelle ni de scène du banc : il s'entraîne sur des scènes 3D
procédurales calculées à la volée.

Le problème est défini dans `PROJET.md`. Les idées de départ sont dans [`IDEES_RECHERCHE.md`](IDEES_RECHERCHE.md), le
suivi et les expériences dans [`TRACKER.md`](TRACKER.md).

## État

Au 2026-12-22 : piste en cours, non validée. Poids retenus : t09 (15,6 M de paramètres). Détail et critères dans le
[bilan du tracker](TRACKER.md#bilan-face-aux-critères), chiffres complets dans `resultats/final.json`.

| Jeu | Huit vues | Une vue |
|---|---|---|
| Scènes réalistes `s09` à `s15`, ARI moyen | **0,785** | **0,738** |
| Banc d8, 43 cas (jusqu'à 7 poses par scène), ARI moyen | 0,748 (0,894 sans le bol `s07`) | 0,487 sur six scènes |
| `lego` réel | 0,883, K = 2 sur 2 | |
| `moka_pot` réel, 7 poses | 0,374 | |
| `sneakers` réel | 0,281 | |

Ce sont des scores de développement : aucune de ces scènes n'a servi à l'entraînement, mais elles ont guidé les choix
entre versions.

**Ce qui marche** : le même matériau en plusieurs couleurs (`lego`, cuir de `s10`, `s04` à 5 poses sur 7), deux
matériaux de même couleur (`s02` à toutes les poses, `s01` à 6 poses sur 7, `s14`), les textures nettes (carbone de
`s12`), et aucune sensibilité aux permutations et aux gains de couleur.

**Ce qui ne marche pas** :

- le bol blanc `s07` : intérieur et extérieur confondus aux 7 poses
- `s09_relief` : ARI de 0,499, le satiné imprimé (un quart de la surface) est confondu avec le caoutchouc lisse
- l'aluminium brut de `moka_pot` face à sa poignée noire, et les tissus de `sneakers`
- les matériaux minoritaires, souvent rattachés à un voisin : doublure, lacets et nylon de `s10` (5 à 7 % chacun), or de
  `s12` (8 %)
- quelques objets d'une seule matière, coupés en deux aux poses 50 et 60 (`s04`, `s05`)
- la transformation de couleur la plus forte d'`exr_v1`

![Scènes réalistes](figures/realistes.png)

Autres planches : [couleur et recoloration](figures/couleur.png), [banc d8](figures/banc_d8.png),
[échecs](figures/echecs.png).

## Étapes

1. **Extraction** (`extraction.py`) : pour une pose de référence, les mesures de chaque pixel sous chaque LED, et celles
   des autres vues au même point de la surface. Ombres portées par lancer de rayons vers chaque LED.
2. **Descripteurs** (`descripteurs.py`), le même code pour le réel et la simulation :
   - une stéréophotométrie robuste par pixel donne la base diffuse et la normale. L'écart à la normale lissée du
     maillage est le micro-relief.
   - la lumière renvoyée par l'objet sur lui-même est lue dans les images, au point touché par chaque rayon, puis
     retirée.
   - le reflet restant est rangé selon l'angle au miroir, en unités d'un diélectrique ordinaire (F0 = 0,04).
   - la couleur n'entre que par trois canaux, centrés sur la scène.
3. **Réseau** (`modele.py`) : convolutions, transformeur sur toutes les zones de l'objet, puis un vecteur `z` par
   cellule. La log-cote « même matériau » vaut `biais - |z_i - z_j|^2`.
4. **Partition** (`partition.py`) : recherche de la partition qui maximise la somme des log-cotes à l'intérieur des
   groupes, par déplacements, scissions et fusions. K sort du calcul.
5. **Calage** (`reglage.py`) : un seul nombre, ajouté aux log-cotes. C'est le plus petit qui laisse `rock` et les deux
   sphères de calibration en un seul matériau, et qui sépare ces sphères entre elles.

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
modal deploy modal_app.py
python modal_app.py t01 '{"minutes": 60}'
modal run modal_app.py::pred --nom t01 --porte complet
```

Les poids (62 Mo) ne sont pas versionnés. Ils viennent d'une suite d'entraînements, chacun parti du précédent, avec le
code du commit indiqué : t03 (`2faa6b5`, 45 min), t05 (`7b601e1`, 60 min), t06 (`b6df3f1`, 90 min), t07 (`40b8555`,
arrêté à 42 min), t08 (`16cc089`, arrêté à 62 min), t09 (`45cdb95`, puis `94fbfb2` à partir de 42 min, 205 min en tout).
Options exactes dans les fiches E003 à E009 du tracker.

Pour refaire le calage, la notation et l'audit d'un dossier de prédictions :

```powershell
uv run python -m affinite_contexte.reglage runs/final/poids.pt --caler brut
uv run python -m affinite_contexte.prediction --poids runs/final/poids.pt --sortie runs/final/pred --porte complet
uv run python -m affinite_contexte.notation runs/final/pred
uv run python -m affinite_contexte.audit runs/final/pred
```

Deux options servent aux expériences et ne font pas partie de la méthode retenue : la lecture grise (E009) et la moyenne
de plusieurs réseaux (E011).

Sur Vulcan (scripts écrits d'après `docs/cluster.md`, pas encore exécutés sur le cluster), depuis
`methode-affinite-contexte/` :

```bash
module load python/3.13
virtualenv --no-download .venv && source .venv/bin/activate
pip install --no-index torch numpy scipy pillow
sbatch cluster/entrainer_vulcan.sbatch
POIDS=runs/final/poids.pt sbatch cluster/predire_vulcan.sbatch
```

## Règles tenues par le code

- La prédiction tourne sous `GARDE_VERITE`, qui interdit toute lecture de `verite/`. Seul `notation.py` la lit.
- Les objets fermés (`garde.py`) ne peuvent pas être ouverts.
- Les cartes portent l'empreinte des poids et la règle de lecture. La notation refuse un dossier mélangé.
- Aucun objet du banc et aucun nombre de LED n'apparaissent dans la méthode. Seuls les objets de calibration (`rock` et
  les deux sphères) y sont nommés, pour le calage. `plan.py` ne liste que les cas à évaluer.
- Le contrôle de recoloration `exr_v1` est identique au bit près à celui de `fix/hybride-controle-permutation`
  (`tests/test_recoloration.py`).
