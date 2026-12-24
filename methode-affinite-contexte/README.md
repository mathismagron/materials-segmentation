# Méthode « affinités en contexte »

Segmentation par matériau d'un objet photographié sous plusieurs vues et plusieurs éclairages. Un réseau lit toute la
scène et prédit, pour chaque paire de cellules, si c'est le même matériau. La partition la plus vraisemblable donne les
matériaux et leur nombre. Le réseau n'a jamais vu d'image réelle ni de scène du banc : il s'entraîne sur des scènes 3D
procédurales calculées à la volée.

Le problème est défini dans `PROJET.md`. Les idées de départ sont dans [`IDEES_RECHERCHE.md`](IDEES_RECHERCHE.md), le
suivi et les expériences dans [`TRACKER.md`](TRACKER.md).

## État

Au 2026-12-24 : piste en cours, non validée. Aucun nouvel entraînement n'a été retenu. La version de la mission du 2026-12-24 garde le
réseau t13 (15,6 M de paramètres) et change la façon de le lire et de décider. Résumé dans [`BILAN.md`](BILAN.md), détail dans le
[suivi](TRACKER.md) (fiches E020 à E037), plan pour le cluster dans [`VULCAN.md`](VULCAN.md).

**S** est la moyenne de sept notes de développement (`score_global.py`). Tout est noté à huit essais de symétrie.

| Mesure | t09, publié avant | t13, nouvelle lecture |
|---|---|---|
| **S** | 0,580 | **0,715** (0,706 à 0,716 selon les essais) |
| Scènes réalistes `s09` à `s15`, huit vues : ARI, mSym | **0,785**, 0,611 | 0,733, **0,643** |
| `banc_poses` sans le bol, 36 cas : ARI | **0,894** | 0,883 |
| `s07_bol`, 7 poses : ARI | 0 | **0,812** |
| `moka_pot` réel, 7 poses : ARI | 0,374 | **0,892** |
| `sneakers` réel : ARI | 0,280 | **0,403** |
| `lego` réel : ARI, K (vrai 2) | **0,882, 2** | 0,358, 4 |
| Témoins homogènes à K = 1 | 22 sur 26 | **24 sur 26** |
| `banc_poses`, 43 cas : K exacts | 33 | **40** |
| Vue unique, `s09` à `s15` : ARI | 0,736 | **0,761** |
| **Lot de validation**, 42 cas jamais lus avant : ARI, K exacts | 0,790, 12 | 0,795, 17 |
| **Verdict gelé**, 27 cas neufs, noté une seule fois : ARI, K exacts | 0,831, 19 | **0,959, 27** |

**À lire avec ce tableau.** Ce gain a été obtenu sur le banc qui a servi à choisir cette version, parmi 68 lectures notées. t13 a aussi été
entraîné plus longtemps que t09, qui vaut 0,618 avec la même lecture. Des 0,135 de gain, le bol en apporte 0,116 à lui seul et `moka_pot` 0,074, tandis que `lego` en retire 0,075.
Sans le bol, S ne passe que de
0,677 à 0,699. Sur le lot de validation, aucun gain n'est détecté. Sur le verdict gelé, neuf scènes neuves à formes simples et matières franches,
l'avantage est net (SAMa y fait 0,409, la couleur seule 0,293), mais ce lot ne contient aucun objet réel. Selon l'ancienne règle d'adoption (E012), la nouvelle ne remplacerait pas t09 : elle perd `lego`, l'ARI réaliste à 0,78 et les gains de couleur
sur `s03` (écart de 0,218 pour 0,03 permis). Au groupe de choisir selon l'usage.

**Ce qui marche** : le même matériau en plusieurs couleurs (`s04` à 5 poses sur 7, cuir de `s10`), deux matériaux de même couleur (`s02`,
`s01`, `s14`, le bol), l'aluminium brut face à la poignée noire de `moka_pot`, et des cartes plausibles sur un autre appareil
([DiLiGenT-MV](figures/autre_dispositif.png), 96 lumières lointaines, sans aucun réglage).

**Ce qui ne marche pas** :

- `lego` : quelques briques à tenons sont mises à part
- `s11` : les cadres d'acier fins se perdent, l'ARI tombe à 0,12
- les tissus de `sneakers`, presque tous blancs, et les petites matières de `s10`
- le bol à la pose 50, `s04_facettes` aux poses 50 et 60
- la transformation de couleur la plus forte d'`exr_v1` sur `s03`

![Avant et après la mission](figures/mission.png)

Les neuf scènes du verdict gelé, pose 0 :

![Verdict gelé](figures/verdict.png)

Planches de la version t09 : [scènes réalistes](figures/realistes.png), [couleur et recoloration](figures/couleur.png), [banc d8](figures/banc_d8.png),
[échecs](figures/echecs.png), [t09, t13 et leur moyenne](figures/candidats.png).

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
4. **Partition** (`partition.py`) : l'objet est lu à 176 cellules de côté au plus, la taille de l'entraînement. On sur-découpe en
   maximisant la somme des log-cotes à l'intérieur des groupes, puis on réunit les régions dont la log-cote moyenne le permet. Chaque
   cellule rejoint la région qui augmente le plus cette somme. K sort du calcul.
5. **Calage** (`reglage.py`) : un seul nombre, ajouté aux log-cotes. C'est le plus petit, à partir de 0,5, qui laisse `rock` et les deux
   sphères de calibration en un seul matériau, et qui sépare ces sphères entre elles. Avec la version de la mission, ces objets
   passent dès 0 : c'est le plancher de 0,5 qui fixe la valeur.

L'entraînement (`entrainement.py`) tire à chaque pas huit scènes du simulateur (`simulateur.py`, `geometrie_sim.py`) :
formes, caméras, nombre et place des LED, matériaux, usure, micro-relief, imprimés et recolorations au hasard. La mission y a ajouté, en
option, de vrais modèles 3D (`maillages.py`), les défauts d'une prise de vue et une perte sur la partition. Aucun réseau entraîné avec
ces options n'a été retenu.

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

Pour refaire la version de la mission, avec les poids de t13 copiés dans `runs/retenu/poids.pt` :

```powershell
uv run python -m affinite_contexte.reglage runs/retenu/poids.pt --cote 176 --decision deux_temps --caler brut
uv run python -m affinite_contexte.prediction --poids runs/retenu/poids.pt --sortie runs/retenu/pred --porte complet
uv run python -m affinite_contexte.notation runs/retenu/pred
uv run python -m affinite_contexte.score_global runs/retenu/pred --cote
uv run python -m affinite_contexte.audit runs/retenu/pred
```

Sans `--cote` ni `--decision`, un fichier de poids garde l'ancienne lecture : t09 redonne ses notes publiées.

Une porte complète prend une heure et demie sur le PC, ou deux à trois minutes et moins de 0,1 $ [estimé] sur un GPU A10 chez Modal
(`porte.py`). Les deux calculs ne donnent pas exactement les mêmes cartes : le GPU lit en précision réduite. Sur huit cas comparés, quatre
sont identiques et `lego`, `sneakers` et `s10` diffèrent (accord de 0,85 à 0,90), avec des ARI proches (0,325 contre 0,358 pour `lego`). Les
notes de ce document viennent du GPU. Une lecture se décrit dans un fichier JSON :

```powershell
modal run modal_app.py::porte --nom essai --lectures lectures.json   # {"final": {"poids": ["t13"], "cotes": [176], "deux_temps": true}}
modal volume get affinite-contexte portes/essai/final runs/portes/essai/
uv run python -m affinite_contexte.noter_porte runs/portes/essai/final
```

Banque de vrais modèles 3D : `modal run modal_app.py::banque`, ou `python -m affinite_contexte.maillages` sans Modal. Autre dispositif :
`python -m affinite_contexte.diligent_mv`.

Quatre options servent aux expériences et ne font pas partie de la méthode retenue : la lecture grise (E009), la moyenne
de plusieurs réseaux (E011, E019), une seule partition pour toutes les poses d'un objet (`fusion.py`, E016) et la mise à
l'écart des cellules d'arête (E018).

Une porte complète peut se répartir sur plusieurs machines sans GPU avec `--part i/n` (`prediction.py`). Sur Modal, la
fonction `sans_gpu` de `modal_app.py` lance n'importe quel module de la méthode sur huit cœurs.

## Entraînement sur Vulcan

Tout est dans [`VULCAN.md`](VULCAN.md) : que lancer, avec quelles commandes, et quand s'arrêter. En bref, pas de long entraînement d'un
seul bloc. Rien n'a encore tourné sur le cluster.

## Règles tenues par le code

- La prédiction tourne sous `GARDE_VERITE`, qui interdit toute lecture de `verite/`. Seul `notation.py` la lit.
- Les objets fermés (`garde.py`) ne peuvent pas être ouverts.
- Les cartes portent l'empreinte des poids et la règle de lecture. La notation refuse un dossier mélangé.
- Aucun objet du banc et aucun nombre de LED n'apparaissent dans la méthode. Seuls les objets de calibration (`rock` et
  les deux sphères) y sont nommés, pour le calage. `plan.py` ne liste que les cas à évaluer.
- Le contrôle de recoloration `exr_v1` est identique au bit près à celui de `methode/hybride-unifie`
  (`tests/test_recoloration.py`).
