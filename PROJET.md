# Segmentation des matériaux sous éclairages multiples

BE de Problèmes inverses pour le 3D (PBI 3D), 3SN Image et Multimédia, INP-ENSEEIHT, 2026-2027.

Document de référence du groupe, versionné dans le dépôt. **Il fait foi** : en cas de désaccord avec un autre document,
une note ou un échange, c'est lui qui compte, et toute nouvelle décision y est reportée. Le suivi au jour le jour
(questions, décisions datées, journal, expériences, lectures) est dans `TRACKER.md`. Les règles de travail du groupe et
des agents sont dans `AGENTS.md`.

Dépôt partagé : https://github.com/mathismagron/materials-segmentation.

## Problématique (délimitée le 2026-12-11)

Peut-on segmenter un objet par matériau à partir de ses seules images sous plusieurs éclairages, d'abord sur une vue,
puis sur plusieurs vues, là où une segmentation par la couleur échoue ?

C'est un sujet de recherche : il n'existe pas de segmentation de référence des objets réels, et l'objectif est de faire
mieux que les solutions existantes (segmentation par la couleur, méthodes de l'état de l'art).

Cadre fixé avec les encadrants le 2026-12-11 :

- Entrée : uniquement les photos multi-vues et multi-éclairages et un modèle 3D de l'objet.
- Pas de cartes de réflectance estimées au préalable (albédo, rugosité, métallicité de DyNSR ou d'une autre méthode).
- Premier palier : segmenter une seule vue à partir de ses images sous les différentes LED. Palier visé : une
  segmentation spatiale en 3D, cohérente entre les vues.
- À terme, si une méthode fonctionne à peu près, l'intégrer dans DyNSR pour améliorer ses sorties.

Le sujet initial du BE (`Segmentation.pdf`, fourni par l'encadrant) partait des paramètres de réflectance estimés par
DyNSR. Le recadrage garde le but, séparer les matériaux là où la couleur échoue, mais part des images elles-mêmes.

### Entrées

Les données réelles du projet sont celles de MARTINE (Q7). Le nombre de poses et d'éclairages est à notre choix : on
reprend les réglages de MARTINE, 84 poses et 30 LED, pour les données réelles comme pour le jeu de synthèse. Pour
chaque objet :

- Par pose de caméra, une image linéaire (HDR) par LED allumée seule, 30 LED, plus une image toutes LED éteintes.
- Les caméras calibrées et le masque de l'objet, fournis avec les photos.
- Les LED calibrées (position, intensité, anisotropie) dans le repère de la caméra, fournies avec les photos (P3).
- Un modèle 3D de l'objet (P2). La façon de l'obtenir et de s'en servir n'est pas encore tranchée (Q10). Pour
  l'instant : le maillage scanné de MARTINE et le maillage exact du jeu de synthèse.

### Sortie

- Une carte de segmentation abstraite : « matériau 1, matériau 2... », une étiquette par pixel de la vue traitée, puis
  par point de la surface.
- Pas de nom de matériau (bois, verre, métal), et pas de propriétés physiques à associer à chaque zone pour l'instant.
  Une carte abstraite suffit (réponse de l'encadrant).

### Ce qu'est un matériau

Un matériau n'est pas défini par sa couleur : deux matériaux de même couleur doivent être séparés. Définition retenue
(P1) : **deux points sont du même matériau s'ils réagissent de la même façon à l'éclairage** (reflets, rugosité,
caractère métallique, relief fin de la surface), **quelle que soit leur couleur**. Un même matériau en deux couleurs
fait un seul matériau, confirmé par l'encadrant.

Précision du 2026-12-11, choix du groupe à confirmer avec les encadrants (Q15) : **le relief fin compte**. Un tissu
et un caoutchouc de même couleur sont deux matériaux, même si aucun des deux ne brille. La trame d'un tissu réagit à
l'éclairage : ses petits ombrages changent quand la LED change. Un motif imprimé, lui, ne change pas avec la LED :
c'est de la couleur, il ne compte pas. Cas réel : `sneakers`, faite de plusieurs matières toutes blanches.

Conséquences pour la méthode :

- **l'albédo (la couleur propre de la surface) ne doit jouer aucun rôle** dans la décision « même matériau ou non »
- s'appuyer sur des caractéristiques physiques : spécularité, rugosité, caractère métallique, relief fin. Elles sont
  estimées ou encodées par la méthode elle-même à partir des images, jamais tirées de cartes externes
- une décision point par point ne suffit donc pas : le relief fin se lit sur un petit voisinage
- ni classement par étiquettes (bois, verre, métal), ni simple regroupement de zones visuellement semblables

Définitions écartées :

- l'identité visuelle (même réflectance, même couleur, même texture), celle de Materialistic (SIGGRAPH 2023) et de SAMa
  (3DV 2026) : un plastique en deux couleurs y ferait deux matériaux. C'est aussi celle que proposait le document de
  Mathis du 2026-12-11, remplacée par la nôtre
- la catégorie (métal, plastique, bois), trop grossière

### Choix qui délimitent le problème

Suivis dans `TRACKER.md`.

- **P1. Définition d'un matériau** : même comportement sous l'éclairage, couleur libre. L'albédo ne joue aucun rôle.
  Le relief fin de la surface fait partie du comportement (précision du 2026-12-11).
- **P2. Géométrie** : un modèle 3D de l'objet est donné. En pratique, il serait approximatif, comme celui qu'une
  reconstruction multi-vues multi-éclairages fournirait. **Pas encore tranché** : comment l'obtenir (maillage scanné,
  reconstruction par stéréophotométrie multi-vues, maillage dégradé) et à quoi il sert dans la méthode (normales,
  visibilité, distances aux LED, report des étiquettes en 3D). Pour l'instant, maillage scanné de MARTINE et maillage
  exact du synthétique (Q10).
- **P3. Éclairage** : les LED sont calibrées et connues (position, intensité, anisotropie), comme dans MARTINE.
- **P4. Nombre de matériaux** : toujours estimé par la méthode, jamais donné.
- **P5. Matériaux hors périmètre** : aucun au départ. Les transparents et les translucides sont inclus, mais à risque :
  l'encadrant prévient qu'ils seront sûrement difficiles. On les exclut si c'est trop compliqué. MARTINE contient des
  objets transparents (`glass`, `jam_pot`, `lego`, `paw_pad`).
- **P6. Nature de la méthode** : **orientation hybride, à confirmer**. L'analyse approfondie de l'état de l'art est
  faite (`docs/etat-de-l-art/choix-de-la-methode.md`). Une proposition détaillée, en version 2 depuis le 2026-12-11,
  attend la validation du groupe et des encadrants : `docs/proposition-methode.md`.
  - Méthode principale proposée : un ajustement physique par objet sur le maillage. Quelques lobes de reflet
    partagés, une couleur diffuse libre par point, éliminée par le calcul et jamais utilisée pour décider. Le nombre
    de matériaux sort d'un test contre le bruit mesuré, avec un écart minimal entre matériaux réglé explicitement.
  - Part apprise proposée : un encodeur par point, sans modèle d'image, qui lit toutes les mesures d'un point sur
    toutes ses vues. Il est entraîné sur des mesures simulées avec la vraie géométrie du dôme, sans rendu. Il
    initialise l'ajustement physique et lui est comparé. C'est la suite de l'idée de départ (une signature de
    matériau apprise, indépendante de la couleur et de l'orientation).
  - Pas de gros modèle pré-entraîné au cœur de la méthode. La version 1 de la proposition (tronc DINOv3 gelé,
    attention sur l'axe lumière) a été abandonnée le 2026-12-11 après une relecture critique : sous un dôme fixé à la
    caméra, le signal est dans les mesures par point, pas dans les images. SAM 2 garde un rôle d'appoint au palier à
    une vue. Remplace « la taille du réseau n'est pas un frein ».
  - SAMa (3DV 2026) reste une référence à battre, plus une source d'inspiration : il lit une image et compte la
    couleur.
  - Écarté : un réseau supervisé qui sortirait directement des classes, mal adapté à P1 et P4.
- **P7. Support de la sortie** : d'abord les pixels d'une vue sous toutes ses LED, puis des étiquettes par point du
  maillage.
- **P8. Indépendance au dispositif** (exigence du 2026-12-11) : la méthode doit fonctionner sur n'importe quel jeu
  multi-vues et multi-éclairages calibré, quelle que soit la disposition des lumières. MARTINE n'est que le jeu de
  développement. Conséquences :
  - rien dans la méthode ne dépend du nombre ou de la position des LED. Les mesures sont exprimées en angles par
    rapport à la surface, les lumières lointaines sont un cas particulier
  - une part apprise s'entraîne sur des dispositifs tirés au hasard, pas sur le seul dôme de MARTINE
  - les seuils qui dépendent du dispositif (points identifiables) se recalculent pour chaque jeu
  - à démontrer sur un second jeu au dispositif différent (OpenIllumination, DiLiGenT-MV ou LUCES-MV)
  - limites connues : il faut des lumières calibrées, et le relief fin demande plusieurs lumières par vue

### Ce qui rend le problème difficile

Sous une LED, l'intensité d'un pixel dépend du matériau, mais aussi :

- de l'orientation de la surface par rapport à la LED et à la caméra
- des ombres propres, des ombres portées et des inter-réflexions
- de la distance à la LED, qui est proche : atténuation en 1/d², direction d'éclairage qui varie sur l'objet
- des reflets, qui n'apparaissent que pour certaines LED et certaines vues

Une méthode doit séparer ce qui vient du matériau de ce qui vient de la géométrie et de l'éclairage. Le premier rapport
d'état de l'art (`docs/etat-de-l-art/segmentation-materiaux-multi-eclairage.md`) montre qu'aucune méthode publiée ne fait
exactement cela, ni ne mesure la séparation de deux matériaux de même couleur.

## Démarche

1. Délimiter la problématique : fait le 2026-12-11 (P1 à P7), sauf la géométrie (Q10).
2. État de l'art : deux rapports sont faits (`docs/etat-de-l-art/`). Le second, du 2026-12-11, analyse en profondeur
   les méthodes sur lesquelles fonder la nôtre. Reste à valider la proposition de méthode
   (`docs/proposition-methode.md`).
3. Construire un jeu de synthèse Blender calibré sur MARTINE, pour mesurer avec une vérité terrain exacte. Dans la
   version 2 de la proposition, l'entraînement se fait sur des mesures simulées par formule, et Blender ne sert plus
   qu'à valider.
4. Méthode : orientation hybride (P6). La proposition part des mesures par point sur toutes les vues, le palier à une
   vue en est un cas réduit.
5. Appliquer la méthode à MARTINE, vérifier à l'œil que la segmentation est cohérente, et chiffrer sur quelques objets
   annotés à la main.

## Données et leur rôle

### Synthèse Blender : développement

- Les méthodes se développent sur des données de synthèse : vérité terrain exacte, et cas pièges fabriqués à volonté
  (même couleur et matériaux différents, même matériau en plusieurs couleurs).
- Les images doivent ressembler énormément à MARTINE pour les matériaux, sur des formes aléatoires : la forme de
  l'objet importe peu, en principe. Si elle s'avère importer, on utilisera des objets réalistes (Objaverse ou
  équivalent).
- Scène piège proposée par l'encadrant : un objet découpé en 3 zones de couleur et en 3 zones de matériau, les deux
  découpages se croisant de sorte que chaque matériau s'étende sur 2 couleurs. Une segmentation par la couleur et une
  segmentation par le matériau y donnent des cartes différentes, ce qui mesure directement si la méthode ignore l'albédo.
- Le jeu de synthèse doit être calibré sur MARTINE pour être au plus près des entrées réelles :
  - le dispositif : dôme de 30 LED calibrées, 84 poses, caméra, résolution, exposition, bruit
  - la physique des matériaux : plages réalistes de réflectance, matériaux courants des objets réels
- Savoir-faire Blender (réglages de Cycles, une image par LED en un seul rendu, vérité terrain, conventions de caméra,
  pièges) et sources d'objets 3D : `docs/generation-blender.md`. Sources de matériaux : le rapport
  `docs/etat-de-l-art/jeux-de-materiaux-pbr.md`.

### MARTINE : données réelles

https://github.com/martine-benchmark/martine-dataset (NeurIPS 2026, Datasets and Benchmarks), article
arXiv:2611.11602. Données CC BY 4.0, code MIT.

- 28 objets choisis pour leurs difficultés : transparence, reflets, absence de texture, structures fines.
- 84 poses sur une calotte sphérique (20° à 70° d'élévation), avec un bras robot et un plateau tournant.
- Stéréophotométrie multi-vues (MVPS) : un dôme de 30 LED, calibrées (position, axe, intensité, modèles isotrope et
  anisotrope) dans le repère de la caméra, en mm. Une image par pose et par LED, plus une image toutes LED éteintes par
  pose. Les LED 24 et 25 sont inutilisables aux 40 poses basses, et 128 autres images sont noires sur 19 objets
  (`docs/mvps_led_exclusions.json` du dépôt de MARTINE).
- Le dôme, de 85 cm de diamètre, est fixé à la caméra : les LED gardent la même position par rapport à elle à toutes
  les poses (article, section sur l'éclairage). Les directions d'éclairage restent donc groupées autour de l'axe de
  visée, ce qui limite les reflets visibles dans une seule vue (`docs/proposition-methode.md`).
- Deux sphères de calibration, une mate (60,5 mm) et une brillante (60,2 mm), sont fournies avec 20 vues × 30 LED et
  leur géométrie. Ce sont deux objets réels à matériau connu, utiles pour un premier test.
- Conventions de repères, modèle des LED, images à écarter et pièges relevés sur les données : `docs/martine.md`.
- Les méthodes multi-éclairages évaluées par MARTINE partent des normales de Uni MS-PS, sans la calibration des LED.
- Images EXR 16 bits linéaires, sans distorsion, avec masques. Pour la MVPS : 31 Go en d8 (1 196 × 797) pour les
  28 objets, soit environ 1,1 Go par objet, et 113 Go en d4.
- Caméras AliceVision (`sfm.json`). Maillage de vérité terrain scanné à 0,05 mm (Artec Spider) ou par scanner CT,
  dans le repère des caméras à `diag(1, -1, -1)` près.
- Pas d'étiquettes de matériau. Le jeu donne seulement des masques de propriétés peints sur les points de vérité
  terrain (lambertien, spéculaire, transparent, sans texture, structure fine). On pourra annoter à la main quelques
  objets, mais ce n'est pas le gros du travail (Q11).
- Rôles :
  - calibrer le jeu de synthèse (LED, caméra, apparence réelle des matériaux)
  - à la fin, appliquer la méthode, vérifier à l'œil que la segmentation est cohérente, et chiffrer sur les quelques
    objets annotés
- Si MARTINE n'a pas assez d'objets à plusieurs matériaux, on testera aussi sur d'autres jeux, comme OpenIllumination
  (64 objets, 70 vues, éclairages calibrés, masques d'objet seulement).

### Dispositif des encadrants (non utilisé)

126 poses × 16 LED. Le projet part sur les données de MARTINE (30 LED) à la place (Q7). Il n'existe pas de
segmentation de référence de leurs objets (Q3).

### Autres jeux

DiLiGenT et DiLiGenT-MV (lumières lointaines), LUCES et LUCES-MV (LED proches), OpenIllumination, et le jeu
multi-éclairages de Murmann et al. 2019 (le seul avec des étiquettes de matériau denses, mais sur une vue, en scènes
d'intérieur et en classes sémantiques). Détails dans le premier rapport d'état de l'art.

## Évaluation (proposition)

Les chiffres se mesurent surtout sur le jeu de synthèse, qui a une vérité terrain exacte, et sur les quelques objets
réels annotés à la main. Sur le reste de MARTINE, on vérifie à l'œil que la segmentation est cohérente.

- Les étiquettes d'une méthode non supervisée sont arbitraires : appariement hongrois entre groupes et matériaux,
  puis mIoU.
- ARI et NMI, insensibles à la permutation des étiquettes, pour juger la sur-segmentation et la sous-segmentation.
- F-score sur les frontières entre matériaux.
- Écart entre le nombre de matériaux estimé et le vrai.
- En 3D : les mêmes mesures sur des points de la surface pondérés par l'aire.
- Cohérence multi-vues (accord des étiquettes d'un même point vu depuis plusieurs vues) : utile, et mesurable sans
  étiquettes, mais jamais seule, car un masque faux et stable obtient un bon score.
- Objets réels de test, dans cet ordre (décision du 2026-12-12) : `rock` comme référence mate d'une seule matière,
  les deux sphères de calibration, `moka_pot`, `plate`, `sneakers`, et `lego` en dernier. « Un seul groupe » sur
  `lego` ne prouve rien seul : une méthode qui ne sépare rien l'obtient aussi.
- Références à battre : la même chaîne appliquée à la couleur seule (image toutes LED ou couleur moyenne), une
  signature écrite à la main, SAMa, et les autres méthodes de l'état de l'art qu'on saura reproduire.

## DyNSR (pour plus tard)

- Code et article fournis par l'encadrant, **hors dépôt**. L'article est une copie de relecture confidentielle : il ne
  doit pas être déposé dans le dépôt, qui est public, ni diffusé, ni copié dans des requêtes en ligne.
- Rendu inverse à partir d'une seule image par vue, chacune sous son propre éclairage, auto-calibré (directionnel ou
  ponctuel proche). SDF neuronale, BRDF Disney ou Cook-Torrance (albédo, rugosité, métallicité), ombres portées.
- Lien avec le projet : une segmentation par matériau pourrait contraindre les paramètres de DyNSR par zone.

## Contraintes et outils

- Un PC Windows sans CUDA pour prototyper sur processeur, et le cluster Vulcan (Alliance, GPU L40S) pour les rendus et
  les entraînements : `docs/cluster.md`.
- **Calcul sobre** (contrainte du 2026-12-11) : environ 5 jours d'utilisation du cluster, sur le quota de
  l'encadrant, sans en abuser. Le nombre de L40S utilisables en même temps reste à demander (Q17). La proposition de
  méthode (version 2) est dimensionnée pour environ 5 jours-GPU, rendu compris. Cela exclut de ré-entraîner un gros
  modèle.
- Blender 4.2.8 (version portable sur PC, module `blender/4.2.8` sur le cluster, même commit). Ne pas utiliser une
  autre version, Cycles change d'une version à l'autre.
- Python 3.13 et `uv`. Les scripts Blender tournent dans le Python de Blender, séparés de l'environnement `uv`.
- Les données restent hors dépôt (voir `AGENTS.md`). Sur le PC de développement actuel, elles sont dans
  `D:/materials-seg-data/` : MARTINE (`lego` en d4 et d8, `sneakers` en d4, `rock` et `moka_pot` en d8, calibration des
  LED, sphères de calibration et mire de couleur, 26 Go), 3DCoMPaT++, ABO, DTC, matériaux ambientCG. Le détail de ce qui est
  téléchargé, les conventions et les pièges de MARTINE sont dans `docs/martine.md`.

## Dépôt

- `main` : la documentation et le code validés. Le travail se fait en branches (règles dans `AGENTS.md`).
- Tant que les branches `docs/etat-de-l-art-methode` et `feat/mesures-par-point` ne sont pas fusionnées dans `main`,
  seuls `PROJET.md` et `TRACKER.md` y sont à jour. Les documents détaillés qu'ils citent
  (`docs/proposition-methode.md`, `docs/martine.md`, `docs/mesures-par-point.md`,
  `docs/etat-de-l-art/choix-de-la-methode.md`) et le code `matseg/` arriveront par demande de fusion.
- Un ancien générateur de données de synthèse (V1 puis V2, abandonné le 2026-12-08) existe sur une branche locale non
  poussée, `feat/generateur-synthetique`. Son savoir-faire est résumé dans `docs/generation-blender.md`.
- Premier code, du 2026-12-11 : `matseg/` rassemble les mesures par point d'un objet de MARTINE, vérifie la chaîne
  et fait l'étape A de la proposition (E007). `matseg/diffus.py` affine le modèle mat (E008). Description et format de la table : `docs/mesures-par-point.md`.
- Depuis le 2026-12-12 : `matseg/ajustement.py` et `matseg/etape_b.py`, l'ajustement à couleur éliminée de la
  proposition, essayé en simulation sur `rock` (E010). P6 reste à confirmer.
- Le code sera réorganisé quand la méthode sera choisie.
