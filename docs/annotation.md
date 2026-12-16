# Annotation des matériaux des objets réels

Proposition du 2026-12-14, à valider par la demande de fusion qui l'apporte. Le format des labels et leur publication
sont décrits dans `docs/donnees-partagees.md`. La définition d'un matériau est celle de `PROJET.md` (P1), qui fait foi.

## But

- Une vérité terrain des matériaux pour quelques objets de MARTINE, faite une seule fois, relue, publiée et la même
  pour tout le groupe.
- Des chiffres sur du réel, à côté de ceux du banc de synthèse, avec les métriques de `PROJET.md` (« Évaluation »).
- Une mesure de l'accord entre deux annotateurs, qui dit jusqu'où les chiffres d'une méthode ont un sens.

## Pourquoi annoter le maillage, et pas chaque image

- Une étiquette par face du maillage scanné donne, par projection, les cartes des 84 vues à toutes les résolutions.
  Annoter image par image demanderait 84 annotations par résolution, qui ne seraient pas cohérentes entre elles.
- La vérité est directement en 3D, ce qui sert au palier visé (P7).
- Mais on peint en 2D, sur les photos. Certaines frontières ne se voient que sous certaines LED : les matières
  blanches de `sneakers`, par exemple. Peindre directement le maillage dans Blender ferait rater ces frontières.

## Brouillons locaux du 2026-12-14

Branche `feat/donnees-partagees`, travail commun aux méthodes. Les six maillages retenus pour l'annotation
ont une étiquette par face. Les deux sphères de calibration ont des masques par vue. Ces hypothèses restent
à relire et ne constituent pas une référence validée. Les données restent hors dépôt.

| Objet | Résolution du brouillon | Faces | Étiquettes proposées et points à contrôler |
|---|---|---:|---|
| `rock` | d8 | 16 406 212 | 1, galet mat |
| Sphères `lambertian` et `specular` | d1 | sans maillage | 1 par sphère, vérifier le contact avec le support |
| `moka_pot` | d8 | 16 470 244 | 3, corps métallique, poignée et bouton, soupape jaune. Contrôler la charnière et la bague |
| `plate` | d8 | 65 893 342 | 1, émail commun à tous les motifs. Dessous à confirmer |
| `sneakers` | d4 | 28 020 517 | 10 hypothèses de trames ou finitions. Vérifier les lacets, la languette, les renforts, le talon et les regroupements possibles |
| `lego` | d8 | 10 638 422 | 2, plastique opaque et transparent. Contrôler les bords des pièces transparentes |
| `straw_hat` | d8 | 31 601 679 | 2, tressage et ruban. Vérifier les liserés |

Les photos d4 de `sneakers` montrent aussi des parties vertes, jaunes et noires. La mention « toutes blanches »
du socle est à revoir. Les trames et les reflets restent les critères de séparation. Pour `lego`, le tableau
suit la règle de cette proposition sur les transparents. Le groupe doit encore clarifier la mention « un seul
groupe » du socle avant toute évaluation.

### Reproduire et corriger

Depuis `donnees/`, avec les objets de [MARTINE 4.0](https://doi.org/10.7910/DVN/2BEPEH) déjà téléchargés
et `MATERIALS_SEG_DATA` défini, choisir les noms à recalculer. La première commande réécrit les brouillons.
Les deux suivantes permettent de contrôler puis de peindre une copie dans un dossier distinct.

```
uv run python -m donnees.preannotation_objets rock plate lego moka_pot straw_hat sneakers lambertian specular
uv run python -m donnees controle sneakers preannotation --tier d4 --poses 0 8 20 24 44 56 64 68
uv run --extra peinture python -m donnees annoter sneakers relecture --tier d4 --poses 0 8 20 24 44 56 64 68 --depuis-3d preannotation
```

- Sous `martine/<objet>/verite/annotation/preannotation/`, lire `materiaux.json` pour la légende et les doutes.
  Les identifiants de `materiau_faces.npy` suivent cette légende. Sur les objets traités par vote,
  `faces_eloignees.npy` indique les centres éloignés de plus de trois tailles de pixel des échantillons.
  Pour les règles appliquées directement au maillage ou aux points de référence, ce tableau est faux partout.
- `--depuis-3d preannotation` charge les faces de la source et reprend sa légende. Les poses déjà peintes
  dans le dossier cible gardent la priorité. Pour corriger, utiliser un nom distinct comme `relecture`.
  Sans nom après `--depuis-3d`, on reprend ses propres faces comme auparavant. Avant `relever`, enregistrer
  assez de poses pour couvrir l'objet, car cette commande recalcule tout le maillage depuis la peinture.
  Une correction guidée ne compte pas comme seconde annotation indépendante.
- Les sphères sont à part sous `martine/calibration/spheres/<nom>/verite/annotation/preannotation/d1/view_XX.png`.
  Les masques convertis donnent 0 pour le fond et 1 pour la sphère. Les 20 vues de chaque
  sphère ont été comparées à `sphere.json`. Le débordement extérieur maximal estimé est de 3,57 pixels
  pour la mate et 4,01 pour la brillante. Ce contrôle géométrique ne garantit pas la précision du bord.

### Contrôles et limites

Le premier essai sur la cafetière (commit `9e55b40`) confondait les reflets du plastique avec l'aluminium.
La coupe du scan selon l'axe du fond et le profil de la poignée remplace ce classement. Les limites en mm
sont propres à ce scan. Sur le chapeau, la trame du ruban diffère du tressage. Sa chromaticité aide à tracer
ses limites sur 15 vues. Sur la chaussure, huit vues d4 sont tracées par polygones. Les dos de triangles et
les incidences rasantes sont écartés du vote. Les paramètres et tracés sont dans `donnees/donnees/surfaces.py` depuis la racine.

Contrôle visuel local sur 20 poses par objet, 21 pour le chapeau et la chaussure, avec les LED 2, 11, 20 et 27.
La commande `controle` utilise le maximum sur les 30 LED. Les 169 030 416 faces portent toutes une étiquette
de leur légende. Cela vérifie la couverture, sans mesurer la justesse des matériaux. Sur `sneakers`, 3,90 %
des faces sont éloignées des échantillons. En pose 68, 10,76 % des pixels du masque n'ont aucune intersection.
En pose 56, environ 8,77 % touchent un dos de triangle. La projection ordinaire montre alors la matière
de la paroi opposée. Examiner ces zones avant d'utiliser cet objet pour mesurer les performances.

Suite du 2026-12-14, à la charge du groupe. Relire les hypothèses, faire les annotations indépendantes prévues
pour `moka_pot` et `sneakers`, puis décider des regroupements avant de finaliser et de publier.


## Règles d'annotation

Elles appliquent P1. En cas de désaccord, `PROJET.md` gagne.

- Deux zones sont du même matériau si elles réagissent de la même façon à la lumière (reflets, rugosité, caractère
  métallique), quelle que soit leur couleur diffuse.
- Un motif imprimé ou une peinture de même finition ne change pas le matériau. C'est de la couleur.
- Un relief fin différent (trame d'un tissu contre caoutchouc lisse) fait deux matériaux, même si aucun ne brille.
- Deux métaux dont le reflet a une couleur différente font deux matériaux.
- Une rugosité qui varie dans l'espace, comme les veines du bois, reste un seul matériau.
- Une partie transparente ou translucide est un matériau à part entière.
- On annote d'après ce qu'on voit sous les LED, pas d'après ce qu'on sait de l'objet. Une différence qu'on soupçonne
  sans la voir dans aucune image n'est pas séparée : elle est notée dans les doutes de `materiaux.json`.
- Tout cas douteux est noté dans `materiaux.json` et tranché par le groupe, jamais par l'annotateur seul.

## Procédure

1. **Choisir les vues.** 6 à 10 poses qui, ensemble, voient le plus de surface. La commande `vues` les choisit de
   façon gloutonne sur des voxels de 2 mm. L'annotateur peut en ajouter.
2. **Peindre en 2D.** Pour chaque vue choisie, un masque par matériau, en regardant l'objet sous plusieurs LED : image
   de chaque LED (curseur), maximum, minimum et écart sur les 30 LED. Les reflets se voient mieux ainsi que sur une
   seule image. Un outil d'aide à la segmentation (clics avec SAM, par exemple) pourra servir, à condition que chaque
   masque soit vérifié à l'œil. Cela ne tranche pas Q13, qui porte sur les méthodes.
3. **Passer en 3D.** Chaque pixel peint donne un point du maillage avec son étiquette. Chaque face reçoit le vote des
   5 points peints les plus proches de son centre. Une face à plus de 3 tailles de pixel du point peint le plus proche
   n'est vue par aucune vue peinte : son étiquette vient de ses voisines, et elle est notée dans
   `faces_eloignees.npy`.
4. **Contrôler.** Projeter les étiquettes sur au moins 20 des 84 poses, superposées aux images. Corriger en peignant
   une nouvelle vue, ou en repartant des étiquettes projetées (`--depuis-3d`), puis recommencer l'étape 3.
5. **Relire.** Un second membre du groupe relit toutes les poses de contrôle et signe dans `materiaux.json`.
6. **Mesurer l'accord.** Sur `moka_pot` et `sneakers`, deux annotateurs travaillent séparément, de l'étape 1 à
   l'étape 4. On compare leurs étiquettes avec les métriques de l'évaluation (mIoU après appariement, ARI). Une
   méthode ne peut pas faire mieux que cet accord. Les deux annotations sont ensuite fusionnées.
7. **Publier.** Projection sur toutes les poses et toutes les résolutions téléchargées, archive `verite.tar`, envoi sur
   le dépôt Hugging Face, nouvelle étiquette de version (`docs/donnees-partagees.md`).

## Atelier de peinture et revue des désaccords (2026-12-14)

Remplace napari pour peindre, jugé trop peu intuitif par le premier relecteur. L'atelier tourne dans le navigateur, sans
dépendance de plus. La correction d'une pré-annotation se fait en deux temps, et le second n'est pas automatique.

**1. Peindre quelques vues.** Depuis `donnees/`, avec `MATERIALS_SEG_DATA` défini :

```
uv run python -m donnees peindre moka_pot alice --depuis preannotation --poses 50 1 69 21
```

Sans `--poses`, l'atelier prend les 4 poses qui voient le plus de surface. Avec `--depuis`, chaque pose s'ouvre sur la
projection de la pré-annotation, à corriger. Outils, comme dans un logiciel de retouche :

- `B` pinceau, `E` gomme (« sans avis »), `L` lasso polygonal (un clic par sommet, `Entrée` ou double-clic ferme),
  `O` lasso libre, `G` pot de peinture (remplace une zone d'un seul tenant), `I` pipette, `H` ou `Espace` main
- `1` à `9` ou clic dans la liste : matériau. Un champ ajoute un matériau à la suite de la légende
- molette : zoom, `0` : ajuster, `V` : maximum, minimum, écart (reflets) ou une LED, `←` `→` : LED suivante
- panneau de calques, chacun avec un œil et une opacité : trait en cours (à 0 % pour peindre sans voir le trait, seul
  le contour du pinceau reste), étiquettes (contours seulement, ou pâlir ce que l'annotateur n'a pas touché),
  pré-annotation d'origine en lecture seule, image 2 avec un mode de fusion (normal, superposition claire, produit,
  différence...) et image de base avec luminosité et contraste. Chaque image se choisit parmi maximum, minimum, écart
  et une LED
- `C` contours seulement, `X` étiquettes, `R` pré-annotation d'origine
- `Ctrl+Z` et `Ctrl+Y`, `Ctrl+S`, `Page suiv.` et `Page préc.` (enregistrent la pose)

Chaque pose donne `pose_KK.png` (étiquettes) et `pose_KK_touche.png` (pixels peints ou gommés par l'annotateur, par
opposition aux pixels de la pré-annotation laissés tels quels).

**2. Revue, par un relecteur.** La peinture n'est pas parfaite et la pré-annotation non plus. Personne ne les fusionne
à l'aveugle : un relecteur (un membre du groupe, ou Claude à sa demande) regarde chaque désaccord et décide.

```
uv run python -m donnees revue-preparer moka_pot alice --depuis preannotation
uv run python -m donnees revue-vignette moka_pot alice 50-3
uv run python -m donnees revue-appliquer moka_pot alice
```

- `revue-preparer` découpe, dans chaque vue peinte, les pixels où peinture et pré-annotation diffèrent en régions
  numérotées (`50-3` : région 3 de la pose 50). Il écrit sous `annotation/alice/revue/` une planche par pose (photo,
  pré-annotation, peinture, régions détourées) et `decisions.json`, où chaque région attend une décision.
- `revue-vignette` agrandit une région sous le maximum, le minimum et l'écart des LED.
- Le relecteur remplit pour chaque région `decision` (`peinture`, `preannotation` ou le nom d'un matériau), `portee`
  (`locale` : les faces vues par la région, `zone` : toute la zone d'un seul tenant de la pré-annotation qui la
  contient, sans franchir d'arête vive, de changement d'apparence ni de surface que la peinture confirme) et `raison`.
- `revue-appliquer` part de la pré-annotation, n'y change que ce que les décisions demandent, et écrit
  `alice_revu`. Il refuse tant qu'une région n'a pas de décision.
- Champ facultatif `distance_max_mm` : ne garde que les faces proches d'une partie déjà de ce matériau. À mettre sur
  les déplacements de frontière. Sans lui, les pixels d'une région qui débordent d'une petite pièce touchent la
  surface derrière elle et y créent des îlots, visibles depuis d'autres poses (cas de la soupape de `moka_pot`).

Revue de `moka_pot` (2026-12-14) : peinture de xelema sur les poses 1, 21 et 50, en partant de `preannotation`, revue
par Claude. La peinture était d'accord avec la pré-annotation à 99,7 %. 7 régions de désaccord, toutes des frontières
de quelques pixels :

| Région | Peinture contre pré-annotation | Décision | Raison |
|---|---|---|---|
| 01-1, 21-1, 21-2 | aluminium contre plastique | peinture, 1 mm | bas de la charnière, brillant : du métal |
| 01-2 | plastique contre aluminium | peinture, 1 mm | à droite de la charnière, texture sombre et rugueuse de la poignée |
| 21-3, 50-2 | laiton contre aluminium | peinture, 1 mm | bord jaune de la soupape, que la pré-annotation décalait |
| 50-1 | plastique contre aluminium | pré-annotation | la bande couvre le bord de la charnière, avec des reflets de métal poli |

Résultat `xelema_revu` : 0,13 % de l'aire change. Accord avec la peinture : 99,91 %, 99,86 % et 99,71 % sur les poses
1, 21 et 50. Contrôle sur les poses 29, 34 et 77, non peintes : cohérent. Une première application sans limite de
distance laissait des stries de laiton à droite de la soupape, d'où `distance_max_mm`.

Finalisé en d8 et publié le 2026-12-14 : `finaliser moka_pot xelema_revu --tiers d8 --relecteur claude`, puis
`martine/moka_pot/verite.tar` sur le dépôt Hugging Face (206 fichiers, 106 Mo, avec la pré-annotation, la peinture et
les décisions), étiquette `labels-v1`. Archive retéléchargée et comparée à la copie locale : identique. 0,03 % des
pixels du masque ne sont pas couverts par le maillage. Doutes notés dans `materiaux.json` : le bouton du couvercle
(rangé en plastique noir), la bague du milieu et la charnière (rangées en aluminium, peut-être de l'acier). Le
relecteur est Claude, pas un second membre du groupe comme le prévoit la procédure.

Revue de `sneakers` (2026-12-14) : peinture de xelema sur les poses 8 et 26, en d4. La V4 (`donnees/SNEAKERS.md`)
a été calculée à partir de ces deux poses, donc la comparaison ne vaut pas validation indépendante. xelema a choisi
de garder la V4 telle quelle, sauf gros problème. `revue-preparer sneakers xelema --depuis preannotation_v4 --tier d4`
donne un accord de 98,87 % en pose 8 et de 99,43 % en pose 26, sur 100 régions et 20 392 pixels. Les deux plus
grandes régions (15 075 pixels) sont l'intérieur de la chaussure, peint en doublure, où le scan n'a pas de face.
Les autres sont des liserés de 300 pixels au plus. Contrôle à l'œil des poses 0, 44, 56 et 68, non peintes : pas
d'erreur visible, hors des trous du scan à l'intérieur. Aucune décision de revue n'a donc été appliquée.

Gros problème trouvé, dans `finaliser` et pas dans la V4 : la projection ne tenait pas compte de `ignorer_dos`. Un
rayon qui traverse un trou du scan touche le dos de la paroi opposée et en aurait pris la matière. Corrigé le
2026-12-14 : `finaliser` lit `ignorer_dos` dans la légende de l'annotateur, et ces pixels restent à 255. Les objets
déjà publiés n'ont pas ce réglage et ne changent pas. Les estimations 2D de la V4 dans ces trous restent sous
`annotation/preannotation_v4/complements/`, hors de la vérité.

Finalisé en d4 le 2026-12-14 : `finaliser sneakers preannotation_v4 --tiers d4 --relecteur claude`, en 3 min 20 s.
84 cartes, 16 matières actives sur les faces et les points de vérité. 4,63 % des pixels du masque restent non
couverts (255), surtout l'intérieur de la chaussure. Publié le même jour : `martine/sneakers/verite.tar` (0,32 Go)
et la copie de MARTINE en d4, étiquette `labels-v3`. Archives retéléchargées et comparées à la copie locale :
identiques.

Relecture de `plate` et `straw_hat` : xelema confirme le 2026-12-16 que les deux préannotations du 2026-12-14 ont été
relues et sont correctes. Aucune correction. Dans leur `materiaux.json` : version 1, relecteur xelema, doutes gardés
(dessous de l'assiette jamais vu, couture et liserés du ruban rangés avec le tissu). Publié le même jour, commit
`b91ce88a` du dépôt Hugging Face, étiquette `labels-v4`. Avant la modification, les deux archives reconstruites depuis
la copie locale avaient la même taille que celles du dépôt. Comme pour `moka_pot`, un seul relecteur : l'accord entre
deux annotateurs n'est pas mesuré sur ces objets.

Essais du 2026-12-14 :

- Atelier, dans le navigateur intégré, sur `s03_croisement` : lasso polygonal, pinceau, annulation, enregistrement,
  changement d'image et de pose.
- Revue sur `s03_croisement`, pré-annotation faussée exprès (une zone de 17 % de l'aire et 25 taches de 4 mm), 3 vues
  corrigées : 45 régions. Décisions écrites à la main, `zone` pour les trois grandes régions et `locale` pour les
  taches. mIoU 0,708 avant, 1,000 après, sur les pixels purs des 84 poses. Une première version de `zone`, qui
  franchissait les surfaces confirmées par la peinture, donnait 0,512 : d'où la règle ci-dessus.
- Revue sur `moka_pot` (16 millions de faces), une vue et une région simulée : préparation en 18 s, application en
  25 s. La mesure de l'apparence sur les 84 poses prend environ 2 min la première fois, puis reste en cache sous
  `MATERIALS_SEG_DATA/.donnees/cache/`.

## Outil napari (première version)

Paquet `donnees/` (`docs/donnees-partagees.md`), avec ses dépendances de peinture : `uv sync --extra peinture` depuis
`donnees/`. Interface sur napari. Commandes, depuis `donnees/`, pour un annotateur `alice` :

```
uv run python -m donnees assurer martine moka_pot --tiers d8
uv run python -m donnees vues moka_pot -n 8
uv run python -m donnees annoter moka_pot alice --poses 42 72 17 52 20 61 77 34 --materiaux metal plastique_noir
uv run python -m donnees relever moka_pot alice
uv run python -m donnees controle moka_pot alice
uv run python -m donnees annoter moka_pot alice --poses 5 30 --depuis-3d
uv run python -m donnees accord moka_pot alice --autre bob
uv run python -m donnees finaliser moka_pot alice --tiers d8 d4 --relecteur bob
uv run python -m donnees publier martine moka_pot --quoi verite
uv run python -m donnees uniforme rock regle galet_mat
```

- `annoter` ouvre une pose à la fois, recadrée sur le masque. Calques : `leds` (une LED par position du curseur),
  `maximum`, `minimum`, `ecart`, `masque` (contour de l'objet), `materiaux` (la peinture). Le numéro du matériau se
  choisit avec `-` et `=`, ou dans le champ « label » des réglages du calque `materiaux`. Les chiffres changent d'outil
  (napari 0.10) : 2 pinceau, 3 polygone, 4 remplissage, 1 gomme, 6 déplacement. La légende des numéros est dans le
  panneau de droite. Page suivante et Page précédente changent de pose. Chaque coup de pinceau enregistre la pose. Le
  contraste se règle dans les réglages du calque d'image.
- `controle` écrit des superpositions dans `annotation/<annotateur>/controle/<tier>/` : matériaux en couleur,
  frontières en blanc, pixels du masque sans maillage en magenta. Ce dossier n'est pas publié.
- `finaliser` écrit `materiaux.json` avec la part du masque non couverte par le maillage, pour chaque résolution.
- `accord` sans `--autre` compare un annotateur à la vérité déjà écrite.

## Validation de l'outil (2026-12-14)

- **Sur le banc de synthèse, vérité exacte.** Scène `s03_croisement` (3 matériaux sur 3 couleurs qui se croisent). On
  prend comme « peinture » les vraies cartes du banc sur les 8 poses choisies par `vues` (42, 72, 17, 52, 20, 61, 77,
  34), puis `relever` et `accord`. Résultat : mIoU 1,00 et ARI 1,00 sur les 5,3 millions de pixels purs des 84 poses.
  Par face, 98,7 % de l'aire a la bonne étiquette : les écarts sont aux frontières et sur les 10,7 % de surface
  qu'aucune des 8 vues ne voit. Les 8 vues couvrent 75 % des voxels vus par l'ensemble des 84 poses. La projection
  retrouve exactement les cartes du banc, ce qui valide les conventions de caméra.
- **Sur `rock`, réel.** `uniforme` puis `finaliser` en d8 : 39 s pour les 84 poses, sur un maillage de 16,4 millions de
  faces. 0,017 % des pixels du masque ne sont pas couverts par le maillage. Sur les poses 0, 20, 40, 60 et 83, moins
  de 0,01 % de pixels hors du masque sont couverts par le maillage. Le recalage du maillage sur les images est donc
  bon au pixel près en d8.
- **Interface.** Essai sans fenêtre : chargement des calques, peinture, changement de pose, enregistrement en pleine
  taille et relecture. Elle n'a pas encore servi à une vraie annotation, et son affichage n'a été vu que sur les
  images de calques.
- Tests unitaires : `uv run pytest` dans `donnees/`.

## Limites connues

- **Alignement du maillage et des images.** Mesuré bon en d8 sur `rock` (section précédente). À revérifier en d4, et
  sur un objet brillant.
- **Frontières.** Une erreur d'un ou deux pixels y est inévitable. `purete.png` permet d'évaluer seulement les pixels
  purs, comme sur le banc.
- **Zones jamais vues.** Environ 0,36 % de la surface de `lego` n'est vue dans aucune pose (`docs/martine.md`). Leurs
  étiquettes viennent des voisines et ne comptent pas dans l'évaluation 2D.
- **Pixels sans maillage.** Un pixel du masque de l'objet que le maillage ne couvre pas reçoit 255 et sort de
  l'évaluation.

## Points à trancher

- L'outil de peinture 2D. napari a été jugé peu intuitif. L'atelier dans le navigateur le remplace, à valider après
  une première vraie annotation.
- La propagation aux faces qu'aucune vue peinte ne voit se fait au plus proche voisin dans l'espace. Elle peut
  traverser une paroi mince. Une propagation le long de la surface serait plus juste.
- Le nombre de poses de contrôle (20 proposées) et le seuil d'accord entre annotateurs jugé suffisant.
- La règle pour une différence de matériau soupçonnée mais invisible dans les images (proposition plus haut : ne pas
  la séparer, la noter).
