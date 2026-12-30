# Données partagées : stockage, téléchargement, labels

Proposition du 2026-12-14, à valider par la demande de fusion qui l'apporte. Rien de ce qui suit n'est encore en
place. Les faits mesurés et les faits tirés d'une source sont signalés, le reste est une proposition ou une estimation.

## Le problème

- Les données ne tiennent plus sur un disque de PC. Sur le PC de développement, le 2026-12-14 : 26 Go de MARTINE,
  28 Go de banc de synthèse en d8, et 50 Go libres sur 932 Go (mesuré).
- Chaque membre du groupe refait les mêmes téléchargements et les mêmes rendus, sans garantie d'avoir les mêmes
  fichiers.
- Les objets réels n'ont pas de vérité terrain des matériaux. Les chiffres ne viennent que du banc de synthèse.

## Principe

- **MARTINE** vient de sa version figée 4.0 sur Harvard Dataverse. Depuis le 2026-12-14, les éléments utilisés par le
  groupe en sont aussi copiés sur le dépôt Hugging Face, source par défaut (section « Copie de MARTINE »). Dataverse
  reste la source de secours.
- **Un dépôt de données public sur Hugging Face** porte ce qui est à nous : le banc de synthèse et les labels des
  objets réels de MARTINE.
- **Chaque membre garde un cache local** sous `MATERIALS_SEG_DATA`, avec la même arborescence qu'aujourd'hui. Le code
  télécharge ce qui manque au moment où il en a besoin. Le cache se vide sans risque, tout se retélécharge.
- **Sur le cluster Vulcan**, les nœuds de calcul n'ont pas Internet (`docs/cluster.md`). Le téléchargement se lance
  sur le nœud de connexion, avec `MATERIALS_SEG_DATA` sur scratch, avant de soumettre la tâche.

Pourquoi pas une lecture directe sur le réseau, sans cache : une méthode lit environ 2 600 images EXR par objet en d8.
Sur le réseau, chaque fichier coûte une requête et un délai. Le cluster n'y aurait de toute façon pas accès.

Pourquoi pas Google Drive : bon pour archiver, pas pour un jeu de travail partagé. Chaque fichier passe par l'API
avec ses limites de requêtes, l'envoi est plafonné à 750 Go par jour, et chaque membre doit configurer un accès OAuth.

## Résolutions retenues

d8 et d4 pour tout ce qui sert, d2 sur quelques objets et quelques scènes. Pas de d1.

| | d8 | d4 | d2 | d1 |
|---|---|---|---|---|
| MARTINE MVPS, par objet (moyenne) | 1,1 Go | 4 Go | 15 Go | n'existe pas |
| MARTINE MVPS, 28 objets (README de MARTINE) | 31 Go | 113 Go | 427 Go | n'existe pas |
| Banc de synthèse, 12 scènes, sans les rendus bruts (estimé) | 10 Go | 40 Go | 160 Go | 640 Go |

- MARTINE n'a pas de d1 en MVPS. Le d1 n'existe que pour la MVS, sous une seule lumière (README de MARTINE).
- Le banc rend directement à la résolution voulue. Chaque pas d8, d4, d2, d1 multiplie par 4 la place et le temps de
  rendu. Le d1 coûterait 64 fois le d8, sans image réelle à laquelle le comparer.
- Le d4 est utile pour les reflets nets : en d8, un reflet saturé est dilué dans 64 pixels d'origine
  (`docs/martine.md`).
- Estimation du banc : sur `s07_bol` en d8 (mesuré), 0,67 Go d'images `mvps/`, 1,5 Go de rendu brut
  (`verite/brut/`) et environ 0,1 Go de vérité. Le reste du tableau multiplie par 4 à chaque pas.

## MARTINE : téléchargement et licence

Source : README du dépôt https://github.com/martine-benchmark/martine-dataset, lu le 2026-12-14.

- Les données sont sur Harvard Dataverse (doi:10.7910/DVN/2BEPEH), en archives TAR.
- Le script `scripts/download_data.py` du dépôt de MARTINE (bibliothèque standard de Python seulement) télécharge,
  vérifie les MD5, décompresse et reprend un téléchargement coupé. Exemple :
  `python scripts/download_data.py --objects rock --mvps --groundtruth --tiers d4 --out <MATERIALS_SEG_DATA>/martine`.
- Options utiles : `--dry-run` pour connaître la taille avant de télécharger, `--subset_poses` pour une partie des
  poses en d2, `--calibration` pour les LED et les sphères.
- Le paquet `donnees/` n'exécute pas ce script. Il lit le catalogue de la version 4.0 du jeu sur Dataverse
  (508 fichiers, relevé le 2026-12-14) et télécharge les mêmes archives, nommées `<objet>_<modalité>_<tier>_partNNNN.tar`
  et rangées par élément (`rock/mvps/d8`, `rock/gt`, `calibration/lights`). Leurs chemins partent de la racine du jeu.
  Figer la version garde les mêmes données pour tout le groupe, même si MARTINE publie une version 5.

Licence : CC BY 4.0 pour les données. Elle permet de redistribuer et de modifier les données, à condition de :

- citer les auteurs, l'article (arXiv:2611.11602) et le DOI des données
- donner le lien vers la licence (https://creativecommons.org/licenses/by/4.0/)
- dire ce qui a été modifié
- ne pas laisser croire que les auteurs de MARTINE approuvent notre travail

Nos labels des objets de MARTINE sont des données dérivées. Ils peuvent être publiés à ces conditions. On ne
publie pas les images de MARTINE telles quelles, puisque leur script les télécharge. Si une version transformée sert
à tout le groupe (recadrée, compressée), elle peut être publiée sur notre dépôt, avec la même attribution.

## Copie de MARTINE sur le dépôt Hugging Face

Décision du 2026-12-14 (`PROJET.md`) : les éléments de MARTINE 4.0 utilisés par le groupe sont copiés sur le dépôt, pour
une seule source commune. Une archive par élément de Dataverse, au même nom : `martine/<élément>.tar`, par exemple
`martine/rock/mvps/d8.tar`, `martine/rock/gt.tar`, `martine/calibration/lights.tar`, `martine/docs.tar`. Les chemins
partent de la racine du jeu, comme sur Dataverse. Les images MVS (une seule lumière) ne sont pas copiées.

- Envoi : `uv run python -m donnees copier-martine` copie tous les éléments présents en local et saute ceux déjà sur
  le dépôt. Les dossiers `verite/` (labels, pré-annotations) n'entrent jamais dans ces copies : les labels ont leurs
  propres archives.
- Téléchargement : `assurer` cherche d'abord `martine/<élément>.tar` sur le dépôt, puis Dataverse si l'élément n'y
  est pas ou si le dépôt ne répond pas. `MATSEG_MARTINE_SOURCE=dataverse` ou `huggingface` impose une source. Le
  marqueur de chaque élément dit d'où il vient.
- Vérification avant l'envoi, le 2026-12-14 : les éléments téléchargés à la main avant le paquet ont gardé les reçus
  du script de MARTINE (`martine/.archives/*.done`), avec le MD5 de chaque archive et de chaque fichier. Les 23 archives
  ont le MD5 du catalogue de la version 4.0, et les fichiers sur le disque ont tous leur MD5 d'origine. Les éléments
  téléchargés par le paquet (`plate`, `straw_hat`) ont été vérifiés au téléchargement.
- Sur le dépôt au 2026-12-14 : 18 archives, 34,7 Go. Les objets labellisés : `lego` (gt, d8, d4), `moka_pot`,
  `plate`, `rock` et `straw_hat` (gt, d8), `sneakers` (gt, d4). Plus `docs`, la calibration des LED, la mire et les
  deux sphères de calibration.
- Essai du 2026-12-14 : `assurer martine rock --tiers d8` avec `MATSEG_MARTINE_SOURCE=huggingface`, dans une racine
  vide. 2,2 Go en 38 s, extraction comprise (Dataverse : environ 40 Mo/s). Les 2 960 fichiers (docs, calibration, gt,
  images d8, labels) sont identiques aux originaux.
- Essai du même jour sur `sneakers` : envoi de 10,2 Go en 3 min 55 s. Le débit de l'envoi monte au fil du transfert,
  d'environ 11 Mo/s au début à 49 Mo/s mesurés sur la carte réseau. Retéléchargement dans une racine vide avec
  `HF_XET_HIGH_PERFORMANCE=1` (plus de connexions en parallèle) : 9,5 Go en 2 min, extraction comprise. Le paquet
  active ce réglage par défaut depuis. Les 3 911
  fichiers sont identiques aux originaux. Les dossiers `controle/` des pré-annotations ne sont pas dans les archives.

## Le dépôt Hugging Face

Dépôt de données public : https://huggingface.co/datasets/Xelema/materials-segmentation, créé le 2026-12-14 sur le
compte d'un membre du groupe. Seul ce compte peut y publier. Quand d'autres membres devront publier (labels), il sera
déplacé vers une organisation Hugging Face du groupe, qui garde l'historique. Il suffira alors de changer
`DEPOT_DEFAUT` dans `donnees/donnees/hub.py`. Chaque membre a son compte et son jeton (`HF_TOKEN`), jamais écrits dans
le dépôt de code. La fiche du jeu sur Hugging Face donne les licences et l'attribution de MARTINE.

Contenu au 2026-12-14 : `README.md`, `synthetic/commun.tar` et, pour les 12 scènes du banc, `d8.tar` et
`verite.tar`, soit 25 archives et 9,6 Go (vérifié sur le dépôt). Labels des objets réels, étiquettes `labels-v6`
du 2026-12-26, `labels-v7` et `labels-v8` du 2026-12-30 (`docs/annotation.md`) :

| Objet | Résolutions | Version | Statut |
|---|---|---|---|
| `moka_pot` | d8 | 2 | proposition par zones, relue et validée par un membre du groupe. Avec zones incertaines, paires et variante |
| `sneakers` | d4 | 2 | proposition par zones, relue et validée par un membre du groupe. Avec zones incertaines, paires et quatre variantes. La version 1 reste à l'étiquette `labels-v5` |
| `minotaur` (Bonn) | d8 | 1 | proposition par zones, relue et validée par un membre du groupe. Avec zones incertaines et paires |
| `buddha` (Bonn) | d8 | 1 | proposition par zones, relue et validée par un membre du groupe. Avec zones incertaines et paires |
| `obj_13_mushroom` (OpenIllumination) | d8 | 1 | proposition par zones, relue et validée par un membre du groupe. Avec zones incertaines, paires et une variante |
| `obj_05_hedgehog` (OpenIllumination) | d8 | 1 | proposition par zones, relue et validée par un membre du groupe. Avec zones incertaines et paires |
| `obj_04_dolphin` (OpenIllumination, une baleine) | d8 | 1 | proposition par zones, relue et validée par un membre du groupe. Avec zones incertaines, paires et deux variantes |
| `lego` | d8, d4 | 0 | préannotation automatique non relue |
| `plate` | d8 | 1 | préannotation automatique relue par un membre du groupe, gardée sans correction |
| `rock` | d8 | 0 | préannotation automatique non relue |
| `straw_hat` | d8 | 1 | préannotation automatique relue par un membre du groupe, gardée sans correction |

Une version 0 n'est pas une vérité terrain : à relire avant d'en tirer des chiffres. Chaque archive a été
retéléchargée et comparée à la copie locale : identique.

Depuis le 2026-12-15, la fiche du jeu montre quatre vignettes (`images/` du dépôt) : une vue sous 4 des 30 LED, puis
ses labels. Exemples : `s03_croisement` (avec la carte de la couleur, pour montrer que les labels ne la suivent pas),
`sneakers` (pose 8), `lego` et `s07_bol`. Elles se refont avec `uv run python -m donnees vignettes --sortie <dossier>`
(`donnees/donnees/vignettes.py`, liste `EXEMPLES`), puis s'envoient dans `images/` du dépôt.

Organisation proposée :

```
synthetic/
├── calibration.tar, docs.tar, sources.tar
└── <scene>/
    ├── <tier>.tar        mvps/<tier>/ et gt/ de la scène
    └── verite.tar        verite/ sans brut/, avec les cartes par vue de chaque résolution rendue
verdict-affinite/         lot de test à part, avec sa fiche README.md
├── commun.tar
└── <scene>/
    ├── d8.tar            images, masques, caméras et maillage, sans étiquette
    └── verite.tar        la réponse
martine/
└── <objet>/
    └── verite.tar        labels de l'objet (format plus bas)
bonn2011/                 objets de Bonn, avec leur fiche README.md et une licence à part
└── <objet>/
    ├── calibration.tar   objet.json (caméras recalées, lampes) et masques, sans étiquette
    └── verite.tar        labels de l'objet
openillumination/         objets d'OpenIllumination, avec leur fiche README.md
└── <objet>/
    ├── calibration.tar   objet.json (caméras recalées, lampes) et masques, sans étiquette
    └── verite.tar        labels de l'objet
openillumination-rnbneus2/maillages/   maillages que nous avons reconstruits
LICENSE.md, README.md     licences, attribution de MARTINE, version du banc et des labels
```

- **Une archive par scène et par résolution.** Le banc en d8 compte 105 002 fichiers, dont 99 792 EXR (mesuré).
  Hugging Face recommande moins de 100 000 fichiers par dépôt et limite à 10 000 fichiers par dossier. Un compte
  gratuit a droit à 5 000 téléchargements de fichiers par tranche de 5 minutes. Un seul objet de MARTINE en
  fichiers séparés, environ 2 700 fichiers en d8, en prendrait plus de la moitié. Source : https://huggingface.co/docs/hub/storage-limits et
  https://huggingface.co/docs/hub/rate-limits, lues le 2026-12-14.
- **Les rendus bruts du banc (`verite/brut/`) ne sont pas publiés.** Ils font 70 % de la place et `docs/banc-synthese.md`
  les dit supprimables, un rendu les refait.
- **Stockage public** : sans plafond chiffré pour un compte gratuit (« best effort » d'après Hugging Face), avec la
  demande d'en faire un usage utile à d'autres. Le volume estimé, de 50 à 200 Go, reste raisonnable. Le privé gratuit
  est limité à 100 Go.
- **Volume téléchargé** : Hugging Face annonce un quota par compte, dont le montant n'est pas publié pour un compte
  gratuit (non vérifié). La consommation se lit sur https://huggingface.co/settings/downloads.
- **Versions** : le dépôt est versionné comme du git. Chaque publication de labels reçoit une étiquette (`labels-v1`,
  `labels-v2`...). Une fiche d'expérience cite la révision du dépôt de données utilisée, comme elle cite le commit du
  code.
- **Envoi** : `hf upload` ou `upload_folder`, qui découpe les gros envois en plusieurs commits.

## Téléchargement automatique : le paquet `donnees/`

Code commun à toutes les méthodes, dans `donnees/` à la racine, avec son propre environnement (`pyproject.toml`).
Sa place dans le socle reste à valider (« Points à trancher »).

Une fonction, `assurer(jeu, objet, tier)`, appelée par le code de chaque méthode avant de lire un objet :

- pour `martine` : télécharge depuis Dataverse les archives qui manquent (images MVPS de la résolution, vérité terrain,
  calibration des LED), vérifie leur MD5, les extrait, puis prend les labels sur Hugging Face s'ils existent. Les deux
  fichiers de `docs/` de MARTINE viennent de son dépôt GitHub, à un commit fixé
- pour le banc (`jeu` = nom de son dossier, `synthetic` ou `synthetic-cluster`) : télécharge et extrait
  `synthetic/commun.tar`, `synthetic/<scene>/<tier>.tar` et `synthetic/<scene>/verite.tar`
- ne fait rien si les fichiers sont déjà là. Les données téléchargées avant ce paquet sont reconnues et gardées
- écrit sous `MATERIALS_SEG_DATA/<jeu>/`, dans l'arborescence actuelle, si bien que le reste du code ne change pas
- reprend une archive coupée, et refait une extraction interrompue
- note dans `MATERIALS_SEG_DATA/.donnees/marqueurs/` la source de chaque élément (version de Dataverse ou commit du
  dépôt Hugging Face) et la liste exacte des fichiers écrits

`vider` ne supprime que les fichiers listés dans ces marqueurs. Une donnée locale (rendu brut, fichier ajouté à la
main, donnée téléchargée avant le paquet) n'est jamais supprimée.

Mode d'emploi, depuis `donnees/` :

```
uv sync
uv run python -m donnees assurer martine rock moka_pot --tiers d8 d4
uv run python -m donnees assurer synthetic s07_bol --tiers d8
uv run python -m donnees spheres
uv run python -m donnees etat
uv run python -m donnees vider martine rock
uv run python -m donnees publier synthetic-cluster --quoi commun d8 verite
uv run python -m donnees publier martine moka_pot --quoi verite
uv run python -m donnees assurer bonn2011 minotaur buddha
uv run python -m donnees publier bonn2011 minotaur buddha --quoi calibration verite
uv run python -m donnees assurer openillumination obj_13_mushroom
uv run python -m donnees publier openillumination obj_13_mushroom --quoi calibration verite
uv run python -m donnees vignettes --sortie vignettes
```

Depuis le code d'une méthode : ajouter le paquet à son environnement (`uv add --editable ../donnees` depuis le
dossier de la méthode), puis `from donnees import assurer` et `assurer("martine", "rock", "d8")` avant de lire.

Variables d'environnement :

| Variable | Rôle |
|---|---|
| `MATERIALS_SEG_DATA` | racine des données, comme avant |
| `MATSEG_HF_DEPOT` | autre dépôt Hugging Face (`organisation/nom`) que celui de `donnees/donnees/hub.py`, pour un essai |
| `MATSEG_HF_REVISION` | branche, étiquette ou commit du dépôt à lire, `main` par défaut. Une étiquette (`labels-v1`) fige les données d'une expérience |
| `HF_TOKEN` | jeton Hugging Face, ou `hf auth login` une fois. Obligatoire pour publier. Pour lire, il relève les limites de requêtes |
| `HF_XET_HIGH_PERFORMANCE` | plus de connexions en parallèle pour les transferts. Mis à `1` par le paquet depuis le 2026-12-14, `0` pour le désactiver |

Sur le cluster : lancer `assurer` sur le nœud de connexion, avec `MATERIALS_SEG_DATA` sur scratch, puis soumettre la
tâche.

Mesuré le 2026-12-14 sur `s07_bol` en d8 : l'archive des images et du maillage fait 0,71 Go (2 691 fichiers), celle de
la vérité 0,10 Go (513 fichiers), contre 2,2 Go sur le disque avec les rendus bruts. Empaquetage en 4 s.

Essais de bout en bout du 2026-12-14, sur le PC de développement :

| Essai | Volume | Durée | Résultat |
|---|---|---|---|
| `assurer martine rock --tiers d8` depuis Dataverse, dans une racine vide | 2,1 Go | 1 min, environ 40 Mo/s | 2 786 fichiers identiques octet pour octet à la copie existante. `charger_scene("rock")` les lit |
| `publier synthetic-cluster s07_bol --quoi commun d8 verite` | 0,82 Go | 1 min 30, environ 9 Mo/s en envoi | 3 commits sur le dépôt |
| `assurer synthetic s07_bol --tiers d8` depuis Hugging Face, dans une racine vide | 0,82 Go | 30 s, extraction comprise | 3 212 fichiers identiques à l'original, rendus bruts exclus. `charger_scene("s07_bol", jeu="synthetic")` les lit |
| Second appel de `assurer` | | immédiat | rien n'est retéléchargé |
| `vider martine rock` | | | 2 780 fichiers supprimés, calibration et docs partagées gardées |

## Lot de test `verdict-affinite` (2026-12-24)

Neuf scènes de synthèse neuves (`v01_corne` à `v09_jeu`), en d8 et à 8 poses, faites pour une seule notation finale de la
méthode `affinite-contexte`. **Elles ne font pas partie du banc de développement.** Rien ne s'entraîne ni ne se règle dessus.

- **Où** : dossier `verdict-affinite/` du dépôt Hugging Face, à côté de `synthetic/` et jamais dedans. En local,
  `MATERIALS_SEG_DATA/verdict-affinite/`. Volume : 0,94 Go, dont 0,30 Go de vérité.
- **Contenu, règles d'usage et limites** : la fiche du lot,
  https://huggingface.co/datasets/Xelema/materials-segmentation/blob/main/verdict-affinite/README.md.
- **Code et empreintes** : `methode-affinite-contexte/verdict/`, sur la branche `methode/affinite-contexte`.
- **Télécharger les images sans la réponse** :
  `uv run python -m donnees assurer verdict-affinite v01_corne --sans-verite`. Sans cette option, la vérité vient aussi.
- **Statut** : déjà lu par `affinite-contexte`, donc inutilisable pour départager ses prochaines versions. Neuf pour une
  méthode qui ne l'a jamais lu, à condition de figer la version avant de noter, une seule fois.

`LOTS_A_PART` (`donnees/donnees/paquets.py`) liste les jeux rangés ainsi. Un jeu absent de cette liste est publié dans
`synthetic/`, et son `commun.tar` y remplacerait celui du banc.

## Objets de Bonn (2026-12-26)

`minotaur` et `buddha` viennent de la base « OBJECTS 2011 » de l'université de Bonn (`docs/autres-jeux.md`).

- **Licence à part.** Les auteurs permettent d'utiliser, de modifier et de redistribuer leurs données pour la recherche et l'enseignement, en
  citant la base de l'université de Bonn. Un usage commercial demande leur accord (page
  https://cg.cs.uni-bonn.de/data/btfdbb-btf-database-bonn-and-measurement-lab, lue le 2026-12-26). Nos labels de ces objets suivent les mêmes
  conditions, pas la CC BY 4.0 du reste du dépôt. Les auteurs demandent aussi d'éviter tout usage offensant de `buddha`, objet religieux.
- **Ni leurs photos ni leur maillage ne sont sur notre dépôt.** Le dépôt porte les labels et la calibration recalée. `assurer bonn2011 minotaur` les
  télécharge, puis donne la commande qui prend les photos chez leurs auteurs. Cette commande garde la calibration recalée et les masques déjà
  présents, donc les cartes tombent sur les mêmes pixels. Vérifié le 2026-12-26 dans une racine vide, en y remettant les photos déjà prises :
  calibration, masques et maillage refaits sont identiques à ceux de l'annotation.

## Objets d'OpenIllumination (2026-12-30)

Photos du jeu OpenIllumination (NeurIPS 2023), maillages reconstruits par nous, labels du groupe (`docs/autres-jeux.md`, `docs/annotation.md`).

- **Licence** : CC BY 4.0, pour les photos comme pour nos maillages et nos labels, avec attribution aux auteurs du jeu.
- **`assurer openillumination <objet>`** prend la calibration recalée et les labels sur notre dépôt, puis les photos chez les auteurs et le maillage chez nous. Les photos sont recadrées de
  la même façon, donc les cartes tombent sur les mêmes pixels.
- **Deux façons de lire les labels sur la surface.** `materiau_faces.npy` et `zone_faces.npy` suivent `maillage.ply`, le maillage publié dont chaque face est coupée en seize
  (`openillumination.raffiner`). `materiau_faces_maillage_publie.npy` donne une étiquette par face du maillage publié tel quel, la plus fréquente parmi ses seize morceaux : plus
  simple, mais juste à 1 mm près seulement.
- **Pour une chaîne qui lit déjà ces objets** par la commande `libre` de `methode-affinite-contexte` : mêmes vues, mêmes cadres, mêmes pixels, donc les cartes `d8/pose_KK/materiau.png`
  se comparent directement. La pose `KK` est le rang de la vue (A1 = 0, D6 = 21).
- **`obj_04_dolphin` a en plus `deformation.npz`** dans son archive de calibration : un petit décalage par endroit de chaque photo (`docs/autres-jeux.md`). Les cartes par vue en tiennent
  déjà compte et suivent les photos. Qui les compare à une segmentation faite sur les photos n'a rien à changer.
- **Objets de preuve** : `obj_16_friends_cup` et `obj_18_fabric_hat`. Seuls leurs photos et leur maillage sont publics. `publier` refuse leur vérité.

## Format des labels des objets réels

Le même que la vérité du banc de synthèse (`docs/banc-synthese.md`), pour qu'une évaluation lise les deux de la même façon. Après décompression :

```
martine/<objet>/verite/
├── materiaux.json        liste des matériaux, annotateurs, relecteur, date, version, doutes
├── materiau_faces.npy    uint8, une étiquette par face de gt/gt.ply
├── materiau_pcd.npy      uint8, une étiquette par point de gt/gt_pcd.npy
├── annotation/           masques 2D peints à la main, sources des étiquettes 3D
└── <tier>/pose_KK/materiau.png, purete.png
```

- Étiquettes : 0 pour le fond et le plateau, `k` pour le matériau `k`, à partir de 1, comme dans le banc. 255 pour un
  pixel du masque de l'objet que le maillage ne couvre pas : il est exclu de l'évaluation.
- Un objet annoté avec incertitude a en plus `zone_faces.npy`, `zone_pcd.npy`, `paires.json`, `fiche.md` et une carte `zone.png`
  par vue. Ses zones incertaines valent aussi 255 dans les étiquettes, et `zone.png` les distingue des pixels sans maillage.
  Format : `docs/annotation.md`, « Annotation avec incertitude ».
- `materiau.png` et `purete.png` se calculent par projection du maillage étiqueté, au centre de chaque pixel, avec les
  caméras de `sfm.json` et la convention `W = diag(1, −1, −1)` (`docs/martine.md`). Ils ne sont jamais peints à la
  main. Une seule annotation 3D donne donc les cartes des 84 vues à toutes les résolutions.
- `purete.png` : 1 si les 3 × 3 pixels voisins ont le même matériau, comme dans le banc.
- `materiaux.json` ne donne pas de paramètres physiques, inconnus pour un objet réel. Chaque matériau a un nom
  descriptif et une description de ce qui le distingue sous les LED.
- Les étiquettes par point (`materiau_pcd.npy`) se reportent depuis les faces par la face la plus proche :
  `gt_pcd.npy` vient d'un maillage un peu différent de `gt.ply` (`docs/martine.md`).
- Rangement des cartes par vue : par résolution (`<tier>/pose_KK/`), parce que MARTINE en a plusieurs. Les scènes
  réalistes du banc en d4 (`s09_relief`, `s10_sneaker`, `s11_camera_cinema`, `s12_montre`, `s13_moulin_cafe`,
  `s14_polaroid`, `s15_tore_croisement`) suivent ce rangement. Les 12 scènes d8 publiées avant gardent
  `verite/pose_KK/` (`verite_par_tier` absent de leur `scene.json`). Les scènes réalistes qui contiennent du verre
  (`s11`, `s12`, `s14`) ajoutent aussi `materiau_sous_verre.png` dans chaque `verite/d4/pose_KK/` (premier matériau
  non vitré le long du rayon droit, voir les réserves physiques dans `docs/banc-synthese.md`).

Comment produire ces labels : `docs/annotation.md`.

## Scènes réalistes du banc (2026-12-19, complété le 2026-12-20)

- Publiées depuis le nœud de connexion de Vulcan par `banc-synthese/cluster/lancer.sh` : `synthetic/<scene>/d4.tar`
  (images, masques, `sfm.json`, `gt/`) et `synthetic/<scene>/verite.tar`, plus `synthetic/commun.tar` (sources du
  banc avec le bruit en d4, exclusions des 12 scènes d8 et des nouvelles).
- Volume estimé : environ 3 Go d'images par scène en d4. La vérité est plus lourde sur `s09` (8 millions de faces) et
  `s10` (19 millions de faces) à cause du maillage exact déplacé, et plus légère sur `s11` à `s14` (76 000 à 271 000
  faces).
- Attribution à reporter sur la fiche du jeu sur Hugging Face (tous sous licence CC BY 4.0, fiches `.licence.json`
  générées par `banc/sources_3d.py`) :
  - `s10_sneaker` : « BlueHills » de tr3vix (Objaverse / Sketchfab)
  - `s11_camera_cinema` : « 1930's Movie Camera » (Objaverse `9310aa5c...` / Sketchfab)
  - `s12_montre` : « ChronographWatch » de Darmstadt Graphics Group GmbH d'après graphiccompressor (Khronos
    `glTF-Sample-Assets`)
  - `s13_moulin_cafe` : « Coffee Grinder, PBR » (Objaverse `2aff2683...` / Sketchfab)
  - `s14_polaroid` : « Polaroid Camera » (Objaverse `920ad62f...` / Sketchfab)
  - Les cartes de hauteur Poly Haven de `s10` sont en CC0.

## Points à trancher

- Où vit le code commun (`assurer`, outil d'annotation, projection des labels). Proposition, déjà suivie par cette
  branche : un dossier `donnees/` à la racine de `main`, avec son propre `pyproject.toml`, comme `banc-synthese/`.
  Aujourd'hui, le socle ne prévoit du code que dans les méthodes.
- Quand passer le dépôt dans une organisation Hugging Face du groupe, et qui en est membre.
- La licence du banc de synthèse. Proposition : CC BY 4.0, comme MARTINE.
- Les objets et les scènes à passer en d2.
