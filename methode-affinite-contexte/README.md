# Méthode « affinités en contexte »

Segmentation par matériau d'un objet photographié sous plusieurs vues et plusieurs éclairages. Un réseau lit toute la
scène et prédit, pour chaque paire de cellules, si c'est le même matériau. La partition la plus vraisemblable donne les
matériaux et leur nombre. Le réseau n'a jamais vu d'image réelle ni de scène du banc : il s'entraîne sur des scènes 3D
procédurales calculées à la volée.

Le problème est défini dans `PROJET.md`. Les idées de départ sont dans [`IDEES_RECHERCHE.md`](IDEES_RECHERCHE.md), le
suivi et les expériences dans [`TRACKER.md`](TRACKER.md).

## État

Au 2026-12-23 : piste en cours, non validée. Poids retenus : t09 (15,6 M de paramètres). Détail et critères dans le
[bilan du tracker](TRACKER.md#bilan-face-aux-critères), chiffres complets dans `resultats/final.json`.

| Jeu | Huit vues | Une vue |
|---|---|---|
| Scènes réalistes `s09` à `s15`, ARI moyen | **0,785** | **0,738** |
| Banc d8, 43 cas (jusqu'à 7 poses par scène), ARI moyen | 0,748 (0,894 sans le bol `s07`) | 0,487 sur six scènes |
| `lego` réel | 0,883, K = 2 sur 2 | |
| `moka_pot` réel, 7 poses | 0,374 | |
| `sneakers` réel | 0,281 | |

Une autre version, la moyenne de deux réseaux (E019, `resultats/t09_t13_moyenne.json`), est meilleure sur `moka_pot`
(0,604) et sur le mSym réaliste (0,652 contre 0,611). Elle n'est pas retenue, car elle découpe `lego` en 5 matériaux et
devient sensible aux gains de couleur sur `s03`.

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

Quatre options servent aux expériences et ne font pas partie de la méthode retenue : la lecture grise (E009), la moyenne
de plusieurs réseaux (E011, E019), une seule partition pour toutes les poses d'un objet (`fusion.py`, E016) et la mise à
l'écart des cellules d'arête (E018).

Une porte complète peut se répartir sur plusieurs machines sans GPU avec `--part i/n` (`prediction.py`). Sur Modal, la
fonction `sans_gpu` de `modal_app.py` lance n'importe quel module de la méthode sur huit cœurs.

## Entraînement long sur Vulcan

Les scripts sont écrits d'après `docs/cluster.md` et **n'ont jamais tourné sur le cluster**. La reprise entre deux
tâches et le calcul à plusieurs processus ont été testés sur processeur seulement. Aucune donnée n'est à copier : les
scènes sont simulées sur place. Il faut seulement les poids de départ, t13, qui ont vu le simulateur corrigé.

1. Sur le nœud de connexion, récupérer le code et préparer l'environnement :

```bash
git clone -b methode/affinite-contexte https://github.com/mathismagron/materials-segmentation.git
cd materials-segmentation/methode-affinite-contexte
mkdir -p runs/t13
module load python/3.13
virtualenv --no-download .venv && source .venv/bin/activate
pip install --no-index torch numpy scipy pillow
```

2. Depuis le PC, envoyer les poids (62 Mo, `<compte>` est le compte Alliance) :

```powershell
scp runs/t13/poids.pt <compte>@vulcan.alliancecan.ca:materials-segmentation/methode-affinite-contexte/runs/t13/
```

3. Sur le cluster, depuis `methode-affinite-contexte/`, faire un essai de dix minutes sur 2 GPU :

```bash
NOM=essai MINUTES=10 sbatch --time=00:30:00 --gres=gpu:l40s:2 cluster/entrainer_vulcan.sbatch \
    --depart runs/t13/poids.pt --rejeu 8 --regions 0.5
```

4. Si l'essai finit par une ligne `"fin": true` dans `$SCRATCH/affinite-contexte/essai/journal.jsonl`, lancer la
   première tâche du vrai entraînement, 12 heures prévues en tout sur 4 GPU (2 jours-GPU) :

```bash
NOM=v01 MINUTES=720 sbatch --array=1-1 --gres=gpu:l40s:4 --cpus-per-task=16 --mem=128G \
    cluster/entrainer_vulcan.sbatch --depart runs/t13/poids.pt --rejeu 8 --regions 0.5
```

5. Point d'arrêt : rapatrier `$SCRATCH/affinite-contexte/v01/dernier.pt`, puis caler. Continuer seulement si le décalage
   reste à 1,0 ou moins. Le taux d'apprentissage est encore haut à ce stade, donc les scores du banc sont pessimistes.
6. Relancer la même commande avec `--array=1-4%1`. Chaque tâche reprend l'état de la précédente, et une tâche en trop
   s'arrête aussitôt.
7. À la fin, caler, passer la porte complète et décider selon la règle d'E012 (tracker).

## Règles tenues par le code

- La prédiction tourne sous `GARDE_VERITE`, qui interdit toute lecture de `verite/`. Seul `notation.py` la lit.
- Les objets fermés (`garde.py`) ne peuvent pas être ouverts.
- Les cartes portent l'empreinte des poids et la règle de lecture. La notation refuse un dossier mélangé.
- Aucun objet du banc et aucun nombre de LED n'apparaissent dans la méthode. Seuls les objets de calibration (`rock` et
  les deux sphères) y sont nommés, pour le calage. `plan.py` ne liste que les cas à évaluer.
- Le contrôle de recoloration `exr_v1` est identique au bit près à celui de `fix/hybride-controle-permutation`
  (`tests/test_recoloration.py`).
