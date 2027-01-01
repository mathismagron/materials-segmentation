# Méthode « affinités en contexte »

Segmentation par matériau d'un objet photographié sous plusieurs vues et plusieurs éclairages. Un réseau lit toute la
scène et prédit, pour chaque paire de cellules, si c'est le même matériau. La partition la plus vraisemblable donne les
matériaux et leur nombre. Le réseau n'a jamais vu d'image réelle ni de scène du banc : il s'entraîne sur des scènes 3D
de synthèse, calculées à la volée ou rendues d'avance par Blender.

Le problème est défini dans `PROJET.md`. Les idées de départ sont dans [`IDEES_RECHERCHE.md`](IDEES_RECHERCHE.md), le
suivi et les expériences dans [`TRACKER.md`](TRACKER.md).

## État

Au 2027-01-01 : piste en cours, non validée. Résumé de la dernière mission dans [`BILAN_NUIT6.md`](BILAN_NUIT6.md), détail dans le [suivi](TRACKER.md) (E230 à E256). Missions d'avant : [`BILAN_NUIT5.md`](BILAN_NUIT5.md), [`BILAN_NUIT4.md`](BILAN_NUIT4.md).

**Quelle version prendre :**

| Vos photos | Version | ARI mesuré |
|---|---|---|
| lampes du côté de la caméra, comme MARTINE ou Bonn | la chaîne figée, `chaine_p9zq`, décrite plus bas | 0,94 sur cinq vrais objets, contre 0,91 pour G5 |
| lampes tout autour de l'objet | `chaine_G5` : un réseau physique qui lit les lampes une à une (D1c), une tête visuelle (P9), un seuil propre à chaque objet | 0,72 sur cinq vrais objets, contre 0,40 pour la figée |
| chaussures de synthèse, ou vitesse | `chaine_G4` | 0,946 sur douze chaussures scellées, contre 0,915 |
| une vraie chaussure, si ses photos peuvent être montrées à un modèle fermé. À confirmer, une seule la juge | `chaine_G6o` : G5 et l'avis plafonné d'Opus sur les pièces | `sneakers` 0,838 et 0,820, contre 0,745. Objets sans sens 0,974. `moka_pot` y perd : 0,807 |

**Ses limites** : aucune chaussure n'a zéro faute. Un métal poli et brossé reste coupé. Une seule vraie chaussure juge, et c'est un objet de développement. G6o dépend d'un modèle fermé, et aucun modèle ouvert ne le remplace encore sur les chaussures (E255, E256). Suite : [`VULCAN.md`](VULCAN.md) et [`OLATVERSE.md`](OLATVERSE.md).

**Lire un objet** : `bash labo/reel/chaine.sh <objet> labo/reel/chaine_<version>.env <jeu>:<tier>:<poses>:<objet>`. Trois variables à donner : `S` (dossier de travail), `P` (python de la méthode), `W` (poids : `reseaux/D1c.pt`, `reseaux/M1.pt`, `fines/P9.pt`, `trame/`, `regles.json`, dans `nuit6-e230` sur le dépôt de données). G4, G5 et G6o demandent d'avoir lu `chaine_G` avant, avec `GARDER=pieces`. G6o s'arrête une fois ses planches écrites, dans `<version>/vlm/t0` à `t2` : faire répondre le modèle à chaque `consigne.txt`, ranger ses réponses dans `<version>/vlm/opus/t<k>.json`, relancer la même commande. Détail : [`labo/reel/reponses_opus/LISEZMOI.md`](labo/reel/reponses_opus/LISEZMOI.md).

### La chaîne figée du 31 décembre

**`chaine_p9zq`.** Trois réseaux physiques (t13, M1, N115) et la moyenne de cinq têtes sur DINOv3, dont deux lisent au pixel et ont vu de vrais tissus en plusieurs coloris (P9, P9b). L'objet est découpé en une centaine de pièces, réunies d'après la somme des avis et la trame lue dans le relief. Deux règles sans apprentissage : un décor se recolle quand les reflets sont les mêmes, et deux métaux se séparent par la couleur de leur reflet au pic. Une seule carte 3D par objet, niveau -0,6. Poids, réglages et empreintes : `nuit5-e111/chaine_figee/` sur le dépôt de données.

| ARI de la carte 3D | t13 | chaîne du 29 décembre (E140) | chaîne du 30 décembre | **conseillée** |
|---|---|---|---|---|
| **dix scènes neuves (`dev3`), lues une fois** | 0,926 | 0,894 | 0,937 | **0,942** |
| dont ses quatre chaussures | 0,865 | 0,796 | 0,873 | **0,881** |
| `obj_18`, autre dispositif, lu une fois | **0,608** | -0,018 | -0,013 | -0,011 |
| `sneakers`, zone de contrôle (non aveugle) | 0,539 | 0,567 | 0,650 | **0,806** |
| `sneakers`, zone de réglage (0,745 relue le 1er janvier) | 0,509 | 0,561 | 0,655 | **0,766** |
| 17 objets de développement, chaîne rejouée de bout en bout | 0,843 | 0,909 | 0,936 | 0,923 |

La dernière colonne vient de la chaîne livrée, rejouée des photos à la carte (E226). En développement, elle semblait faire 0,958 : la lanterne et `moka_pot` ne se reproduisent pas. Le gain sur t13 et E140 est établi sur les scènes neuves, celui sur la chaîne du 30 décembre ne l'est pas (+0,005, de -0,004 à +0,014).

![lego](figures/nuit5_lego.jpg)

*`lego`, vraies photos jamais lues par la chaîne : une vingtaine de couleurs d'un même plastique dans un seul groupe, les briques transparentes dans un autre. Photos : MARTINE, CC BY 4.0.*

**Ce qui marche** : un même plastique en vingt couleurs, un décor multicolore sur une assiette, un cuir en rouge et noir, douze matières sur quatorze de `sneakers` restées entières.

**Ses limites** : **elle ne tient pas sur un autre appareil** (`obj_18` d'OpenIllumination, comme le hasard, quand t13 seul fait 0,61). La cause est connue, pas encore réparée (E225) : des lampes placées derrière l'objet, que nos réseaux n'ont presque jamais vues, et des têtes qui disent trop facilement « même matière ». Aucune vraie chaussure jamais vue ne l'a jugée. 3,9 % de la surface des objets de développement reste mal rangée à coup sûr. Deux plastiques du même ivoire, l'un brillant et l'autre satiné, se confondent quand aucune photo ne montre leur reflet. Une matière plissée ou à deux finitions se coupe parfois. Les contours sont justes à un demi-millimètre près dans quatre cas sur cinq. Le veto qui sépare deux métaux coupe parfois un émail coloré : la lanterne faisait 0,98 en développement, elle fait 0,54 rejouée à neuf (E226). Des photos deux fois moins fines coûtent 0,13 à `sneakers`, deux fois plus fines ne lui apportent rien (0,779, E223). La chaîne repose sur un modèle pré-entraîné (question Q13 du socle), et deux têtes ont appris sur des matières mesurées réservées à la recherche.

**Lire un objet neuf** : `bash labo/reel/chaine.sh <objet> labo/reel/chaine_p9zq.env <jeu>:<tier>:<poses>:<objet>`, sur une carte NVIDIA, environ dix minutes à 24 poses sur une L40S. **Laisser toutes les poses de l'objet sur le disque**, même si l'on n'en lit que huit : chaque vue choisit ses voisines parmi elles (E226).

**Refaire la tête P9 ailleurs** : [`REFAIRE_P9.md`](REFAIRE_P9.md).

**Lancer les tests** : `W=runs M=runs PYTHONPATH=.:../donnees python -m pytest -q tests` (W et M : dossiers de travail que `labo.commun` demande, même vides).

Ce qui suit date des missions d'avant et ne donne plus la version conseillée.

Une mission de recherche sur une carte L40S louée (24 et 25 décembre, fiches E045 à E075) a refait la lecture, l'architecture et les données d'entraînement. Résumé dans [`BILAN.md`](BILAN.md), détail dans le [suivi](TRACKER.md), faits utiles aux autres méthodes dans
[`DECOUVERTES.md`](DECOUVERTES.md).

**Nouveau simulateur, 2026-12-26** (fiches E076 à E084, résumé dans [`SIMULATEUR.md`](SIMULATEUR.md)). Un traceur sur carte graphique remplace Blender pour fabriquer les scènes d'entraînement, 6,6 fois plus vite, avec 16 familles de scènes, 105 familles de reliefs et d'états, 476 vraies textures et des chaussures.
Deux réseaux entraînés sur ses seules scènes, N et N2, font 0,911 et 0,874 sur `dev2` (96 poses, décalage de la règle, photos ordinaires), et 0,915 ensemble, contre 0,857 pour l'ancien simulateur seul et 0,902 pour R1 et R2. Ils commencent à découper `sneakers`, où tous les autres ne voyaient presque qu'une matière. L'avantage n'est pas encore
établi : le second réseau manque de peu le seuil fixé d'avance, et aucune annotation sûre ne juge les vraies photos. **Version conseillée alors : la moyenne de N et N2** (`--poids N.pt,N2.pt --lecture cadres`, décalage 0, poids dans `simulateur-e076/poids/` sur le dépôt de données), sauf pour `moka_pot`, où t13 reste plus propre. Le tableau
ci-dessous date de la mission d'avant.

| Juge | version d'avant (t13, une taille) | **t13, trois tailles** (E045) | **version finale** (R1 et R2) |
|---|---|---|---|
| Objets neufs, `dev2`, 96 poses de 12 objets | pas lu | 0,803 | **0,932** |
| Objets neufs, `dev2`, 36 cas | pas lu | 0,778 | **0,919** |
| Récipients jumeaux, paires justes | pas lu | 0,15 (47 paires) | **0,50** (103 paires) |
| Validation, 42 cas, scènes réalistes à d'autres poses, notée une fois | 0,763 | **0,789** | 0,752 |
| S_synth, vieux banc, photos habituelles | 0,853 | **0,879** | 0,659 |
| S_synth, vieux banc, photos par reflets | pas lu | **0,923** | 0,741 |
| Accord entre poses sur `moka_pot`, sans annotation | pas lu | **0,85** | 0,33 |
| **Verdict gelé 2**, 24 cas de huit scènes neuves, noté une fois : ARI, K exacts | 0,818, 10 | pas lu | **0,850, 15** |

**Aucune version ne gagne partout.** La version finale est nettement meilleure sur des objets de synthèse neufs, et elle avance un peu sur le verdict gelé (+0,031, de +0,010 à +0,059). t13 lu à trois tailles reste devant sur le vieux banc et sur les vraies photos, et légèrement sur la validation. Au groupe de choisir selon l'usage : la version finale pour des objets de synthèse
variés, **t13 en lecture E045 avec les photos par reflets pour de vraies photos**.

**Ce qui marche** : le même plastique en six couleurs, deux bois séparés par la laque, une porcelaine décorée qui reste entière, les clous d'un sac, les pièces fines grâce aux tuiles, une carte unique pour toute la surface (`labo/surface.py`).

**Ce qui ne marche pas** :

- le bol `s07` : juste ou réuni selon la graine et les photos
- les cadres fins de `s11` et la face peinte de `s09`, perdus par la recette finale
- `moka_pot` : à trois poses sur sept, la poignée noire et l'aluminium se réunissent. La même recette sans tuiles (réseau Tl, E074) n'échoue qu'à une pose, c'est la piste à suivre pour les vraies photos. Les annotations de `moka_pot` et de `sneakers` sont elles-mêmes douteuses, regarder les [cartes](figures/vraies_photos_gpu.png) plutôt que les scores
- deux métaux que seule la teinte sépare, comme le cuivre et le nickel de `d06`
- le nombre de matières, juste dans une petite moitié des cas

![Objets neufs](figures/objets_neufs.png)

*De gauche à droite : photo, vérité, t13 à trois tailles, réseau sans scène tracée, L2, version finale. Modèles 3D : voir `dev2/README_donnees.md`.*

Les notes d'avant le 2026-12-25 (S = 0,715 pour t13, 0,580 pour t09, verdict gelé de neuf scènes à 0,959) viennent d'une extraction qui avait un défaut d'axe du support (E049). Elles restent dans le suivi.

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
formes, caméras, nombre et place des LED, matériaux, usure, micro-relief, imprimés et recolorations au hasard.

La version finale de la mission GPU ajoute trois étages, dans `labo/` :

- **des scènes rendues par Cycles** (`labo/trace/`) : mêmes formes et mêmes matières que le simulateur, vrais modèles 3D, une image par LED, puis la vraie extraction
- **un réseau à plusieurs cadres** (`labo/multi.py`) : l'objet entier et des tuiles à pleine résolution passent ensemble dans le transformeur, reliés par leur place en 3D. Entraînement par `labo/apprendre.py`
- **la lecture** (`labo/refs.py`, `labo/gpu.py`) : huit photos, choisies par leurs reflets (`labo/photos.py`), moyenne des log-cotes de deux réseaux, puis la même décision en deux temps

Le nouveau simulateur est dans `labo/sim2/` : `traceur.py` (la lumière), `mesurer.py` (l'extraction sur la carte), `matieres.py` (la règle de vérité), `usine.py` (les scènes), `produire.py` (les lots). Il lui faut une carte NVIDIA et le groupe de dépendances `simulateur` :

```bash
uv sync --group simulateur
python -m labo.sim2.produire ~/s/lot --graines 3000-3099 --refs 4 --coeurs 12     # OMP_NUM_THREADS=1
python -m labo.apprendre runs/<nom> --depart t13.pt --globales 8 --pas_total 18500 --lot 12 --chauffe 500 --p_recolore 0.25 --p_aveugle 0.12 --teinte --blanc 0.12 --sobre --plan 0.2,0.45,0.2,0.15 --traces ~/s/lot/rasters --part_trace 1.0
```

## Installation et commandes

Depuis `methode-affinite-contexte/`, avec `MATERIALS_SEG_DATA` défini :

```powershell
uv sync
uv run pytest
uv run python -m affinite_contexte.extraction martine moka_pot d8 --poses 0
uv run python -m affinite_contexte.prediction --poids runs/<nom>/dernier.pt --sortie runs/<nom>/pred
uv run python -m affinite_contexte.notation runs/<nom>/pred
```

Lire un objet avec la version finale (poids `R1.pt` et `R2.pt`, voir plus bas), puis réunir ses poses en une seule carte de la surface :

```powershell
uv run python -m labo.refs runs/refs --lot martine:d8:0,10,20,30,40,50,60:moka_pot --rangs 0 --regle reflet
uv run python -m labo.gpu runs/lecture --vues_de runs/refs --lot tout --poids R1.pt,R2.pt --lecture cadres --garder --decalages 0.5,1.0
uv run python -m labo.surface runs/lecture runs/refs runs/surface
```

La partition de surface se lit au décalage 0,5, le seul mesuré (E069). La version pour de vraies photos se lit avec `--poids t13.pt --lecture e045`, au décalage 0,5. Compter 2 à 5 minutes par pose sur le processeur du PC, 3 secondes sur une L40S. Les poids sont sur le dépôt de données du groupe, dans `poids/affinite-contexte/` : `t13/`, `R1/`, `R2/`, `Tl/` (lecture `e045`, décalage 1,5). Les commandes
d'entraînement sont dans le suivi, « Commandes et commits de la mission GPU ».

Entraînement et évaluation complète sur Modal, pour l'ancienne chaîne :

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

Sans `--cote` ni `--decision`, un fichier de poids garde l'ancienne lecture. t09 redonne ses cartes publiées sur les anciens caches, vérifié sur trois cas le 2026-12-25. Les caches refaits avec le bon axe (E049) donnent des notes un peu différentes.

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
