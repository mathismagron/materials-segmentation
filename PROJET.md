# Segmentation des matériaux sous éclairages multiples

BE de Problèmes inverses pour le 3D (PBI 3D), 3SN Image et Multimédia, INP-ENSEEIHT, 2026-2027.

**Socle du projet.** Ce document dit ce qui est acté et commun à toutes les méthodes : le problème, les entrées, la
sortie, la définition d'un matériau, les données, l'évaluation, les contraintes. **Il fait foi** : en cas de désaccord
avec un autre document, une note ou un échange, c'est lui qui compte. Il change rarement, et seulement par une demande
de fusion relue (règles dans `AGENTS.md`).

- Ce qui dépend d'une méthode n'est pas ici. Chaque méthode a son dossier `methode-<nom>/`, avec son propre suivi
  (`TRACKER.md`) : voir « Méthodes ».
- Ce qui n'est pas encore tranché est rangé à part, dans « Points du socle encore ouverts ». Rien d'ouvert n'est
  présenté comme acté.
- Les identifiants P1 à P8 (choix) et Q2 à Q17 (questions) sont ceux du socle. Les identifiants S (questions
  scientifiques) et E (expériences) appartiennent au suivi d'une méthode.

Dépôt partagé : https://github.com/mathismagron/materials-segmentation.

## Problématique (délimitée le 2026-12-11)

Peut-on segmenter un objet par matériau à partir de ses seules images sous plusieurs éclairages, d'abord sur une vue,
puis sur plusieurs vues, là où une segmentation par la couleur échoue ?

C'est un sujet de recherche : il n'existe pas de segmentation de référence des objets réels, et l'objectif est de faire
mieux que les solutions existantes (segmentation par la couleur, méthodes de l'état de l'art).

Cadre fixé avec les encadrants le 2026-12-11 :

- Entrée : uniquement les photos multi-vues et multi-éclairages et un modèle 3D de l'objet.
- L'albédo peut être estimé à partir de ces entrées et utilisé à toute étape de la segmentation.
  Le protocole de comparaison part des mêmes données pour toutes les méthodes (Q2).
  Il ne fournit pas de cartes externes de rugosité ou de métallicité.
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
- Un modèle 3D de l'objet (P2). La façon de l'obtenir et de s'en servir n'est pas tranchée (Q10, point ouvert). En
  attendant : le maillage scanné de MARTINE et le maillage exact du jeu de synthèse.

### Sortie

- Une carte de segmentation abstraite : « matériau 1, matériau 2... », une étiquette par pixel de la vue traitée, puis
  par point de la surface.
- Pas de nom de matériau (bois, verre, métal), et pas de propriétés physiques à associer à chaque zone pour l'instant.
  Une carte abstraite suffit (réponse de l'encadrant).
- Tout point reçoit un matériau, même quand la méthode hésite. Pas de zone « incertaine » ni « hors modèle » laissée
  sans étiquette (réponse des encadrants du 2026-12-12, Q16). Une méthode peut fournir en plus une carte de confiance,
  mais elle ne remplace pas l'étiquette.

### Ce qu'est un matériau

Un matériau n'est pas défini par sa couleur : deux matériaux de même couleur doivent être séparés. Définition retenue
(P1) : **deux points sont du même matériau s'ils réagissent de la même façon à l'éclairage** (reflets, rugosité,
caractère métallique), **quelle que soit leur couleur**. Un même matériau en deux couleurs fait un seul matériau,
confirmé par l'encadrant.

Conséquences pour toute méthode :

- **l'albédo peut servir à toute décision** si cela améliore la segmentation par matériau.
  On peut s'en servir pour découper, comparer, fusionner ou séparer des régions et estimer le nombre de matériaux.
  Par exemple, la couleur peut aider à retrouver la poignée et le bouton d'une cafetière. La méthode doit aussi
  reconnaître un même plastique en plusieurs couleurs et séparer deux matériaux de même couleur.
- s'appuyer sur des caractéristiques physiques : spécularité, rugosité, caractère métallique. Elles sont estimées ou
  encodées par la méthode elle-même à partir des images, jamais tirées de cartes externes
- ni classement par étiquettes (bois, verre, métal), ni simple regroupement de zones visuellement semblables

Définitions écartées :

- l'identité visuelle (même réflectance, même couleur, même texture), celle de Materialistic (SIGGRAPH 2023) et de SAMa
  (3DV 2026) : un plastique en deux couleurs y ferait deux matériaux. C'est aussi celle que proposait le document de
  Mathis du 2026-12-11, remplacée par la nôtre
- la catégorie (métal, plastique, bois), trop grossière

Le relief fin de la surface compte aussi (choix du groupe du 2026-12-11, confirmé par les encadrants le 2026-12-12).
Un tissu et un caoutchouc de même couleur sont deux matériaux, même si aucun des deux ne brille. La trame d'un tissu
réagit à l'éclairage : ses petits ombrages changent quand la LED change. Un motif imprimé, lui, ne change pas avec la
LED : c'est de la couleur, il ne compte pas. Cas réel : `sneakers`, faite de plusieurs matières surtout blanches. Une
décision point par point ne suffit donc pas : le relief fin se lit sur un petit voisinage.

Précisions des encadrants du 2026-12-12 :

- **Deux métaux de couleurs différentes sont deux matériaux**, même à rugosité égale : l'or poli et l'acier poli ne
  font pas un seul matériau (Q14). Un métal n'a pas de couleur diffuse, sa couleur est celle de son reflet. Pour un
  métal, la couleur du reflet fait donc partie du matériau. La couleur diffuse peut aider à identifier les
  matériaux. Une variation de cette couleur seule ne change pas la matière à annoter.
- **Une rugosité qui varie dans l'espace ne fait pas plusieurs matériaux.** Les veines du bois, par exemple, restent
  un seul matériau (Q15). Une méthode doit savoir regrouper ces variations. Aucune solution n'est encore proposée.
- **L'écart minimal entre deux matériaux** (de combien deux brillances doivent différer pour faire deux matériaux)
  n'est pas fixé. Il est à mesurer : on cherche le plus petit écart que les données permettent de séparer
  correctement (Q15, point ouvert).

### Choix qui délimitent le problème

- **P1. Définition d'un matériau** : même comportement sous l'éclairage, couleur diffuse libre.
  Le relief fin et la couleur du reflet d'un métal comptent. Une rugosité qui varie dans l'espace reste un
  seul matériau (précisions des encadrants du 2026-12-12). L'utilisation de l'albédo est libre à toutes les
  étapes de la méthode (rectification de Mathis du 2026-12-15).
- **P2. Géométrie** : un modèle 3D de l'objet est donné. En pratique, il serait approximatif, comme celui qu'une
  reconstruction multi-vues multi-éclairages fournirait. **Point ouvert** (Q10) : comment l'obtenir et à quoi il
  sert. En attendant, maillage scanné de MARTINE et maillage exact du synthétique.
- **P3. Éclairage** : les LED sont calibrées et connues (position, intensité, anisotropie), comme dans MARTINE.
- **P4. Nombre de matériaux** : toujours estimé par la méthode, jamais donné.
- **P5. Matériaux hors périmètre** : aucun au départ. Les transparents et les translucides sont inclus, mais à risque :
  l'encadrant prévient qu'ils seront sûrement difficiles. On les exclut si c'est trop compliqué. MARTINE contient des
  objets transparents (`glass`, `jam_pot`, `lego`, `paw_pad`).
- **P6. Nature de la méthode** : hors du socle. Le projet peut porter plusieurs méthodes, chacune dans son dossier
  (voir « Méthodes »). Aucune n'est validée. Le 2026-12-12, les encadrants ont choisi de garder l'ajustement physique
  comme une piste, sur sa branche, sans la valider sur `main` pour l'instant.
- **P7. Support de la sortie** : d'abord les pixels d'une vue sous toutes ses LED, puis des étiquettes par point du
  maillage.
- **P8. Indépendance au dispositif** (exigence du groupe du 2026-12-11) : une méthode doit fonctionner sur n'importe
  quel jeu multi-vues et multi-éclairages calibré, quelle que soit la disposition des lumières. MARTINE n'est que le
  jeu de développement. Conséquences :
  - rien dans une méthode ne dépend du nombre ou de la position des LED. Les mesures sont exprimées en angles par
    rapport à la surface, les lumières lointaines sont un cas particulier
  - une part apprise s'entraîne sur des dispositifs tirés au hasard, pas sur le seul dôme de MARTINE
  - les seuils qui dépendent du dispositif se recalculent pour chaque jeu
  - à démontrer sur un second jeu au dispositif différent (OpenIllumination, DiLiGenT-MV ou LUCES-MV)
  - limite connue : il faut des lumières calibrées

### Ce qui rend le problème difficile

Sous une LED, l'intensité d'un pixel dépend du matériau, mais aussi :

- de l'orientation de la surface par rapport à la LED et à la caméra
- des ombres propres, des ombres portées et des inter-réflexions
- de la distance à la LED, qui est proche : atténuation en 1/d², direction d'éclairage qui varie sur l'objet
- des reflets, qui n'apparaissent que pour certaines LED et certaines vues

Une méthode doit séparer ce qui vient du matériau de ce qui vient de la géométrie et de l'éclairage. Le rapport d'état
de l'art sur le problème (`docs/etat-de-l-art/segmentation-materiaux-multi-eclairage.md`) montre qu'aucune méthode
publiée ne fait exactement cela, ni ne mesure la séparation de deux matériaux de même couleur.

## Méthodes

Une méthode est une réponse complète au problème, de la lecture des images à la carte de matériaux. Chacune vit sur sa
branche et dans son dossier, avec son suivi, ses documents et son code. Elle rejoint `main` par une demande de fusion
qui n'apporte que son dossier. Tant qu'une méthode n'est pas fusionnée, son dossier ne se trouve que sur sa branche.

| Dossier | Branche | Principe | État |
|---|---|---|---|
| `methode-ajustement-physique/` | `methode/ajustement-physique` | Mesures de chaque point de surface sur toutes ses vues. Ajustement physique par objet : quelques lobes de reflet partagés, couleur de chaque point éliminée par le calcul. Un encodeur appris par point est prévu en complément | Au 2026-12-12 : piste en cours, non validée (choix des encadrants du 2026-12-12). Chaîne de mesures vérifiée sur trois objets, séparation montrée en simulation seulement |
| `methode-reseau-voisinage/` | `methode/reseau-voisinage` | Réseau de voisinage multi-échelles (`Shared-PyrStencil-Multicut`) entraîné sur micro-simulateur GPU 2,5D, garde d'albédo et Multicut | Au 2026-12-20 : V1 arrêtée, résultat négatif documenté en évaluation gelée (E004, E005, tag `reseau-voisinage-v1-arret`) |

Le détail, les résultats et les réserves de chaque méthode sont dans son dossier, jamais ici.

## Données et leur rôle

### Synthèse Blender : développement

- Les méthodes se développent sur des données de synthèse : vérité terrain exacte, et cas pièges fabriqués à volonté
  (même couleur et matériaux différents, même matériau en plusieurs couleurs).
- Les images doivent ressembler énormément à MARTINE pour les matériaux, sur des formes aléatoires : la forme de
  l'objet importe peu, en principe. Si elle s'avère importer, on utilisera des objets réalistes (Objaverse ou
  équivalent).
- Scène piège proposée par l'encadrant : un objet découpé en 3 zones de couleur et en 3 zones de matériau, les deux
  découpages se croisant de sorte que chaque matériau s'étende sur 2 couleurs. Une segmentation par la couleur et une
  segmentation par le matériau y donnent des cartes différentes. On mesure si la méthode retrouve les matériaux
  lorsque les changements de couleur et de matériau coïncident seulement en partie.
- Le jeu de synthèse doit être calibré sur MARTINE pour être au plus près des entrées réelles :
  - le dispositif : dôme de 30 LED calibrées, 84 poses, caméra, résolution, exposition, bruit
  - la physique des matériaux : plages réalistes de réflectance, matériaux courants des objets réels
- Savoir-faire Blender (réglages de Cycles, une image par LED en un seul rendu, vérité terrain, conventions de caméra,
  pièges) et sources d'objets 3D : `docs/generation-blender.md`. Cahier des charges et code du banc de synthèse :
  `docs/banc-synthese.md` et `banc-synthese/`. Sources de matériaux : le rapport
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
  visée, ce qui limite les reflets visibles dans une seule vue.
- Deux sphères de calibration, une mate (60,5 mm) et une brillante (60,2 mm), sont fournies avec 20 vues × 30 LED et
  leur géométrie. Ce sont deux objets réels à matériau connu, utiles pour un premier test.
- Conventions de repères, modèle des LED, images à écarter et pièges relevés sur les données : `docs/martine.md`.
- Les méthodes multi-éclairages évaluées par MARTINE partent des normales de Uni MS-PS, sans la calibration des LED.
- Images EXR 16 bits linéaires, sans distorsion, avec masques. Pour la MVPS : 31 Go en d8 (1 196 × 797) pour les
  28 objets, soit environ 1,1 Go par objet, et 113 Go en d4.
- Caméras AliceVision (`sfm.json`). Maillage de vérité terrain scanné à 0,05 mm (Artec Spider) ou par scanner CT,
  dans le repère des caméras à `diag(1, -1, -1)` près.
- Pas d'étiquettes de matériau. Le jeu donne seulement des masques de propriétés peints sur les points de vérité
  terrain (lambertien, spéculaire, transparent, sans texture, structure fine). Quelques objets sont annotés à la
  main, une seule fois pour tout le groupe, sur le maillage scanné, puis publiés (Q11). Objets, règles et procédure :
  `docs/annotation.md`.
- Rôles :
  - calibrer le jeu de synthèse (LED, caméra, apparence réelle des matériaux)
  - à la fin, appliquer une méthode, vérifier à l'œil que la segmentation est cohérente, et chiffrer sur les quelques
    objets annotés
- Si MARTINE n'a pas assez d'objets à plusieurs matériaux (Q12, point ouvert), on testera aussi sur d'autres jeux,
  comme OpenIllumination (64 objets, 70 vues, éclairages calibrés, masques d'objet seulement).

### Dispositif des encadrants (non utilisé)

126 poses × 16 LED. Le projet part sur les données de MARTINE (30 LED) à la place (Q7). Il n'existe pas de
segmentation de référence de leurs objets (Q3).

### Autres jeux

DiLiGenT et DiLiGenT-MV (lumières lointaines), LUCES et LUCES-MV (LED proches), OpenIllumination, et le jeu
multi-éclairages de Murmann et al. 2019 (le seul avec des étiquettes de matériau denses, mais sur une vue, en scènes
d'intérieur et en classes sémantiques). Détails dans le rapport d'état de l'art sur le problème.

### Stockage et partage des données

Détail, chiffres et sources : `docs/donnees-partagees.md`.

- MARTINE vient de sa version figée 4.0 sur Harvard Dataverse. Les objets et les résolutions qui servent au groupe sont
  aussi copiés sur le dépôt Hugging Face, qui est la source par défaut. Dataverse reste la source de secours, et celle
  des objets qui n'y sont pas.
- Le paquet commun `donnees/` télécharge ce qui manque au moment où une méthode en a besoin, et publie sur le dépôt
  Hugging Face.
- Un dépôt de données public sur Hugging Face porte ce qui est à nous : le banc de synthèse, en une archive par scène
  et par résolution, et les labels des objets réels. Ces labels sont des données dérivées de MARTINE, publiées sous sa
  licence CC BY 4.0, avec attribution.
- Chaque membre garde un cache local sous `MATERIALS_SEG_DATA`, rempli à la demande par le code et vidable sans
  risque. Sur le cluster, le téléchargement se fait sur le nœud de connexion.
- Résolutions : d8 et d4, d2 sur quelques objets et scènes, pas de d1.
- Les labels des objets réels ont le format de la vérité du banc : une étiquette par face du maillage, une par point
  de référence, et des cartes par vue calculées par projection. Ils sont versionnés, et une fiche d'expérience cite
  la version utilisée.

## Évaluation

Acté :

- Les chiffres se mesurent surtout sur le jeu de synthèse, qui a une vérité terrain exacte, et sur quelques objets
  réels annotés à la main (Q11). Sur le reste de MARTINE, on vérifie à l'œil que la segmentation est cohérente.
- Objets réels de test, dans cet ordre (décision du 2026-12-12) : `rock` comme référence mate d'une seule matière,
  les deux sphères de calibration, `moka_pot`, `plate`, `sneakers`, et `lego` en dernier. « Un seul groupe » sur
  `lego` ne prouve rien seul : une méthode qui ne sépare rien l'obtient aussi.
- Références à battre par toute méthode : la sortie constante (« un seul groupe » partout, qui obtient ARI = 0 sur le
  multi-matériaux et 1 sur l'homogène), la même chaîne appliquée à la couleur seule (image toutes LED ou couleur
  moyenne), une signature écrite à la main, SAMa, et les autres méthodes de l'état de l'art qu'on saura reproduire.

Métriques proposées par le groupe, pas encore validées par les encadrants (point ouvert) :

- Les étiquettes d'une méthode non supervisée sont arbitraires : appariement hongrois entre groupes et matériaux,
  puis mIoU (et mIoU symétrique, divisée par `max(K_prédit, K_vrai)`). Sur un objet homogène (`K_vrai = 1`), le mIoU
  hongrois vaut environ 1 quelle que soit la prédiction et ne valide pas la séparation.
- ARI et NMI, insensibles à la permutation des étiquettes, pour juger la sur-segmentation et la sous-segmentation.
  L'ARI se lit toujours conjointement avec le nombre de groupes prédit `K`.
- F-score sur les frontières entre matériaux, calculé sur tous les pixels annotés (`0 < étiquette < 255`) sans filtrer
  par le masque de pureté 3 × 3 (qui efface les transitions adjacentes). Sur un objet sans frontière interne vraie, le
  F-score est non applicable (`NaN`) et l'on rapporte la densité de fausses frontières (`donnees.evaluation.f1_frontieres`).
- Écart entre le nombre de matériaux estimé et le vrai.
- En 3D : les mêmes mesures sur des points de la surface pondérés par l'aire.
- Cohérence multi-vues (accord des étiquettes d'un même point vu depuis plusieurs vues) : utile, et mesurable sans
  étiquettes, mais jamais seule, car un masque faux et stable obtient un bon score.

## DyNSR (pour plus tard)

- Code et article fournis par l'encadrant, **hors dépôt**. L'article est une copie de relecture confidentielle : il ne
  doit pas être déposé dans le dépôt, qui est public, ni diffusé, ni copié dans des requêtes en ligne.
- Rendu inverse à partir d'une seule image par vue, chacune sous son propre éclairage, auto-calibré (directionnel ou
  ponctuel proche). SDF neuronale, BRDF Disney ou Cook-Torrance (albédo, rugosité, métallicité), ombres portées.
- Lien avec le projet : une segmentation par matériau pourrait contraindre les paramètres de DyNSR par zone.

## Contraintes et outils

- Un PC Windows sans CUDA pour prototyper sur processeur, et le cluster Vulcan (Alliance, GPU L40S) pour les rendus et
  les entraînements : `docs/cluster.md`.
- **Calcul sobre** (précisé le 2026-12-19) : ordre de grandeur d'environ **10 à 20 jours-GPU** sur Vulcan (voire un peu
  plus). Il s'agit bien de jours-GPU cumulés et non de jours calendaires : comme on utilisera le cluster sur environ
  5 à 10 jours réels au maximum, il faudra répartir les tâches sur plusieurs GPU en parallèle. La limite reste
  toutefois floue, sans plafond précis ni net : on peut utiliser le cluster assez librement tant qu'on n'abuse pas
  (par exemple, 300 jours-GPU serait excessif). Vulcan n'impose pas de quota fixe : la priorité de nos tâches suit le
  partage équitable de l'allocation, et ce qu'on consomme fait baisser la priorité de tout le groupe de l'encadrant
  (`docs/cluster.md`, Q17). Cela exclut toujours de ré-entraîner un très gros modèle, tout en laissant de la marge
  pour les rendus et des entraînements de taille raisonnable.
- Blender 4.2.8 (version portable sur PC, module `blender/4.2.8` sur le cluster, même commit). Ne pas utiliser une
  autre version, Cycles change d'une version à l'autre.
- Python 3.13 et `uv`. Les scripts Blender tournent dans le Python de Blender, séparés de l'environnement `uv`.
- Les données restent hors dépôt (voir `AGENTS.md`). Sur le PC de développement actuel, elles sont dans
  `D:/materials-seg-data/` : MARTINE (`lego` en d4 et d8, `sneakers` en d4, `rock` et `moka_pot` en d8, calibration des
  LED, sphères de calibration et mire de couleur, 26 Go), 3DCoMPaT++, ABO, DTC, matériaux ambientCG. Le détail de ce
  qui est téléchargé, les conventions et les pièges de MARTINE sont dans `docs/martine.md`.
- Partage des données entre les membres et avec le cluster : `docs/donnees-partagees.md` (voir « Stockage et
  partage des données »).
- Téléchargements acceptés par les encadrants le 2026-12-12 : les maillages des autres objets de MARTINE et les BRDF
  mesurées MERL (1,3 Go). Faute de place, on ne les télécharge qu'au moment où une méthode en a besoin.

## Organisation du dépôt

Les règles complètes sont dans `AGENTS.md`.

- `main` contient le socle : ce document, `AGENTS.md`, `README.md` et `docs/`, la documentation commune à toutes
  les méthodes (données, outils, état de l'art du problème). On y fusionne rarement.
- Chaque méthode a une branche `methode/<nom>` et un dossier `methode-<nom>/`. Tout ce qui lui est propre y vit : son
  `TRACKER.md`, ses documents, son code. Le travail courant se fait sur des branches de tâche, fusionnées dans la
  branche de la méthode.
- Une méthode rejoint `main` par une demande de fusion qui n'apporte que son dossier. `main` peut ainsi porter
  plusieurs méthodes côte à côte.
- Une branche de méthode ne modifie pas le socle. Un changement du socle passe par sa propre demande de fusion vers
  `main`.
- Les anciennes branches `docs/etat-de-l-art-methode`, `feat/mesures-par-point` et `exp/E010-etape-b` sont reprises
  en entier dans la branche `methode/ajustement-physique`.
- Un ancien générateur de données de synthèse (V1 puis V2, abandonné le 2026-12-08) avait existé sur une branche
  locale `feat/generateur-synthetique`, aujourd'hui disparue (`docs/generation-blender.md`). Le générateur actif du
  banc de synthèse vit dans `banc-synthese/` (`docs/banc-synthese.md`).

## Décisions actées du socle

Chaque décision est datée, avec sa raison. Une décision qui en remplace une autre le dit. On ne supprime pas une
ancienne décision. Les décisions propres à une méthode sont dans son `TRACKER.md`.

| Date | Décision | Raison |
|---|---|---|
| 2026-12-04 | Données de synthèse avec Blender 4.2.8 (module du cluster, même version en portable sur le PC), Cycles, Principled BSDF en GGX simple, EXR linéaire, sans débruitage, sans échantillonnage adaptatif, sans écrêtage, graine par vue | Rendus reproductibles et photométrie non faussée |
| 2026-12-11 | Objectif recadré avec les encadrants : segmenter par matériau à partir des images multi-vues et multi-éclairages, et d'un modèle 3D, sans cartes de réflectance estimées au préalable. Remplace tous les caps précédents | Demande des encadrants |
| 2026-12-11 | Avant toute implémentation, délimiter la problématique (P1 à P7) et analyser l'état de l'art | Demande des encadrants et du groupe |
| 2026-12-11 | Développement sur un jeu de synthèse Blender qui ressemble au plus près à MARTINE pour les matériaux et le dispositif, sur des formes aléatoires | Vérité terrain exacte, cas pièges à volonté, entrées au plus près du réel. La forme importe peu en principe |
| 2026-12-11 | DyNSR mis de côté. À terme, une méthode qui fonctionne pourra y être intégrée | Demande des encadrants |
| 2026-12-11 | Délimitation : un matériau est défini par son comportement sous l'éclairage, couleur libre (P1). LED calibrées (P3). Nombre de matériaux toujours estimé (P4). Sortie sur une vue, puis sur le maillage (P7). Aucun matériau exclu au départ, transparents et translucides inclus mais à risque (P5) | Choix du groupe, avec l'encadrant pour P5 |
| 2026-12-11 | Données réelles : MARTINE (30 LED), pas le dispositif des encadrants (126 poses, 16 LED). Entrées de la méthode : uniquement les photos (avec caméras et LED calibrées) et un modèle 3D | Réponses de l'encadrant (Q2, Q7) |
| 2026-12-11 | Un même matériau en deux couleurs reste un seul matériau. Sortie : une carte abstraite (« matériau 1, matériau 2... »), sans noms ni propriétés. Réglages : 84 poses et 30 LED, comme MARTINE | Réponses de l'encadrant |
| 2026-12-11 | Scène piège du jeu de synthèse : 3 zones de couleur et 3 zones de matériau qui se croisent, chaque matériau sur 2 couleurs | Idée de l'encadrant : mesure directement si la méthode ignore l'albédo |
| 2026-12-11 | Tous les rendus Blender, leurs sorties et les scripts de rendu non commités supprimés. Restent les données sources et le savoir-faire écrit dans `docs/` | Repartir proprement sur la nouvelle problématique |
| 2026-12-11 | Alignement avec le document de Mathis (« Segmentation d'objets par matériaux : état de l'art et pipeline proposé »). On garde notre définition du matériau : l'albédo ne doit jouer aucun rôle, l'identité visuelle de SAMa et Materialistic est écartée | Choix du groupe |
| 2026-12-11 | Données : MARTINE et le jeu de synthèse Blender. OpenIllumination ou un autre jeu si MARTINE manque d'objets à plusieurs matériaux. Objaverse si la forme s'avère importer | Choix du groupe |
| 2026-12-11 | Annotation : quelques objets réels pourront être annotés à la main, sans que ce soit le gros du travail. Les chiffres viennent surtout du synthétique. Remplace « pas d'étiquettes pour MARTINE » | Choix du groupe |
| 2026-12-11 | Géométrie (P2, Q10) : pas encore tranchée. Provisoirement, maillage scanné de MARTINE et maillage exact du synthétique | Choix du groupe |
| 2026-12-11 | La documentation est versionnée dans le dépôt et fait foi. Remplace la décision du 2026-12-04 qui la gardait locale | Coordination du groupe : tout le monde a les mêmes informations |
| 2026-12-11 | Travail en branches, commits réguliers, revue avant fusion dans `main`, mise à jour de la doc dans la même branche que le travail (règles dans `AGENTS.md`) | Travail à plusieurs, humains et agents, sans perte d'information |
| 2026-12-11 | L'article de DyNSR (copie de relecture confidentielle) ne doit pas être dans le dépôt, qui est public | Confidentialité de la relecture |
| 2026-12-11 | Calcul sobre : environ 5 jours d'utilisation du cluster, nombre de L40S en parallèle à demander (Q17). Pas de ré-entraînement d'un gros modèle. Remplace « le réseau peut être gros, entraîné sur le cluster », décision de méthode du même jour | Le calcul est pris sur le quota de l'encadrant, à ne pas épuiser |
| 2026-12-11 | Le relief fin de la surface fait partie du matériau : un tissu et un caoutchouc de même couleur sont deux matériaux, même mats tous les deux. Un motif imprimé reste de la couleur et ne compte pas. Précise P1, **à confirmer avec les encadrants** (Q15) | Choix du groupe, à partir de `sneakers`, faite de plusieurs matières surtout blanches. Une définition limitée aux reflets les aurait réunies |
| 2026-12-11 | Indépendance au dispositif (P8) : une méthode doit fonctionner sur n'importe quel jeu multi-vues et multi-éclairages calibré, quelle que soit la disposition des lumières. À démontrer sur un second jeu | Exigence du groupe. MARTINE n'est que le jeu de développement |
| 2026-12-12 | Objets réels de test, dans cet ordre : `rock` (référence mate d'une seule matière), les deux sphères de calibration, `moka_pot`, `plate`, `sneakers`, puis `lego` en dernier, comme cas difficile. Remplace `lego` comme premier objet | Sur `lego`, le bon résultat est « un seul groupe », qu'une méthode qui ne sépare rien obtient aussi, et son plastique translucide sort du modèle |
| 2026-12-12 | Le dépôt sépare le socle et les méthodes. `main` porte le socle, chaque méthode a sa branche `methode/<nom>` et son dossier `methode-<nom>/`, avec son propre `TRACKER.md`. Le choix d'une méthode (P6) sort du socle. Précise la décision du 2026-12-11 sur le travail en branches | Demande d'un membre du groupe : `main` doit rester une référence sûre et stable, et le projet peut porter plusieurs méthodes |
| 2026-12-12 | Le relief fin fait partie du matériau : un tissu et un caoutchouc de même couleur sont deux matériaux. Confirme la décision du groupe du 2026-12-11 (Q15) | Réponse des encadrants |
| 2026-12-12 | Deux métaux de couleurs différentes et de même rugosité (or et acier polis) sont deux matériaux. Pour un métal, la couleur du reflet fait partie du matériau. Précise P1, qui disait « quelle que soit la couleur » (Q14) | Réponse des encadrants |
| 2026-12-12 | Une rugosité qui varie dans l'espace (veines du bois) reste un seul matériau. L'écart minimal entre deux matériaux n'est pas fixé, il est à mesurer (Q15) | Réponse des encadrants |
| 2026-12-12 | Tout point reçoit un matériau. Pas de zone « incertaine » ni « hors modèle » sans étiquette (Q16) | Réponse des encadrants |
| 2026-12-12 | L'ajustement physique reste une piste sur sa branche. `main` ne valide aucune méthode pour l'instant (P6) | Choix des encadrants |
| 2026-12-12 | Maillages des autres objets de MARTINE et BRDF MERL acceptés, téléchargés seulement au moment voulu | Réponse des encadrants. Place disque limitée |
| 2026-12-13 | Une branche de tâche se fusionne dans la branche de sa méthode sans demande de fusion. La demande de fusion relue ne reste obligatoire que vers `main`. Précise la décision du 2026-12-11 sur le travail en branches | Demande d'un membre du groupe |
| 2026-12-14 | Données partagées : un dépôt de données public sur Hugging Face porte le banc de synthèse et les labels des objets réels. MARTINE se télécharge depuis Harvard Dataverse, version 4.0 figée, sans être recopié. Le paquet `donnees/` fait les téléchargements à la demande. Chaque membre garde un cache local rempli à la demande (`docs/donnees-partagees.md`). Remplace, pour le banc, l'archivage sur Google Drive prévu dans `docs/banc-synthese.md` (branche `feat/banc-synthese`) | Place disque insuffisante, données identiques pour tous, accès depuis le cluster. Google Drive limite les requêtes et demande un accès OAuth à chacun |
| 2026-12-14 | Les éléments de MARTINE 4.0 utilisés par le groupe (images MVPS, maillages, calibration, docs) sont copiés sur le dépôt Hugging Face, source par défaut du paquet `donnees/`, avec Dataverse en secours. Remplace « sans être recopié » dans la décision précédente | Choix d'un membre du groupe : une seule source pour tout le groupe. Licence CC BY 4.0, attribution dans la fiche du jeu. Copies vérifiées contre les MD5 de Dataverse |
| 2026-12-14 | Résolutions : d8 et d4, d2 sur quelques objets et scènes, pas de d1 | MARTINE n'a pas de d1 en MVPS. Un rendu en d1 coûte 64 fois le d8 |
| 2026-12-14 | Annotation des objets réels : une seule fois, sur le maillage scanné, à partir de masques peints sur quelques vues. Les cartes par vue se calculent par projection. Format identique à la vérité du banc, publié et versionné (`docs/annotation.md`). Précise la décision du 2026-12-11 sur l'annotation (Q11) | Tout le groupe évalue sur la même vérité terrain. Une annotation 3D donne les 84 vues à toutes les résolutions |
| 2026-12-15 | P1. L'albédo peut intervenir à toute étape, y compris dans la décision finale. Remplace la restriction sur son usage dans la ligne du 2026-12-11 sur l'alignement avec le document de Mathis. Le contrôle par recoloration évalue la robustesse de la segmentation | Rectification de Mathis. La définition des classes à retrouver et le choix des indices pour les prédire sont deux questions distinctes |
| 2026-12-19 | Calcul sobre : ordre de grandeur de 10 à 20 jours-GPU sur Vulcan (voire un peu plus), répartis sur plusieurs GPU sur environ 5 à 10 jours réels au maximum. La limite reste floue, sans plafond net, avec pour seule règle de ne pas abuser (par exemple, 300 jours-GPU serait excessif). Remplace la décision du 2026-12-11 sur les 5 jours d'utilisation du cluster | Recadrage du budget de calcul en jours-GPU cumulés plutôt qu'en jours calendaires, tout en préservant la priorité de l'allocation de l'encadrant |

## Points du socle encore ouverts

Rien de ce qui suit n'est acté. Un point tranché passe dans le texte du socle et dans le tableau des décisions.

- **P2 et Q10. Modèle 3D.** Comment l'obtenir et à quoi il sert ? Options : garder le maillage scanné, reconstruire
  par stéréophotométrie multi-vues (Li 2020, RNb-NeuS2, SuperNormal, que les convertisseurs de MARTINE prennent en
  charge, ou DyNSR), ou dégrader le maillage (bruit, lissage, décimation). Pour le groupe.
- **Q5. Calcul.** Cluster Vulcan relevé le 2026-12-08 (`docs/cluster.md`) : environ 250 nœuds de 4 L40S 48 Go,
  home 50 Gio, scratch 5 Tio, Internet sur le nœud de connexion seulement, PyTorch 2.14.1 en roue. `blender/4.2.8` y
  voit la L40S en CUDA et en OptiX. Reste à mesurer le temps d'un rendu sur L40S.
- **Q6. Échéance, livrables** (rapport, soutenance, code) **et composition du groupe.** Pour les encadrants.
- **Q12. MARTINE a-t-il assez d'objets à plusieurs matériaux ?** Sinon, tester aussi sur OpenIllumination ou un autre
  jeu. Observé sur les images par un membre du groupe le 2026-12-11 : `lego` est fait presque d'un seul plastique, en
  de nombreuses couleurs, avec quelques briques transparentes. `sneakers` a beaucoup de matières différentes, surtout
  blanches, avec quelques parties vertes, jaunes et noires (`docs/annotation.md`). Chacun des deux pièges a donc un
  objet réel. Les objets retenus le 2026-12-12 d'après les vignettes du site sont téléchargés et annotés. Labels en
  version 1 au 2026-12-16 : `moka_pot` (aluminium, plastique noir, laiton), `plate` (une seule céramique émaillée sous
  un décor multicolore), `straw_hat` (tressage et ruban de tissu) et `sneakers` (16 matières). Trois objets
  labellisés ont donc plusieurs matériaux. Versions et statuts : `docs/donnees-partagees.md`. Les autres objets restent
  à regarder.
- **Q13. Peut-on utiliser un segmenteur d'images pré-entraîné pour découper une photo en régions ?** Question
  reformulée le 2026-12-12. L'usage de l'albédo est permis. La question porte sur l'emploi d'un modèle
  pré-entraîné. Un segmenteur d'images comme SAM 2 (Meta) découpe une photo en régions, sans savoir de quel
  matériau elles sont. Une méthode pourrait utiliser ces régions avant de décider leur matériau, par exemple
  sur une seule vue, où
  chaque pixel voit trop peu de reflets pour être décidé seul. Risque : SAM 2 regarde la photo, donc la couleur, et
  ses régions risquent de suivre les frontières de couleur plutôt que celles des matériaux. L'autre choix est un
  découpage simple en petites régions (superpixels), sans modèle appris. Est-ce autorisé ? Pour les encadrants.
- **Q15. Écart minimal entre deux matériaux.** Le relief fin et le cas du bois sont tranchés (décisions du
  2026-12-12). Reste à mesurer à partir de quel écart de brillance ou de relief deux zones se séparent correctement,
  et comment regrouper un matériau dont la rugosité varie dans l'espace. Pour les méthodes.
- **Q17. Calcul.** Les encadrants ne connaissent pas de quota chiffré. D'après la documentation de Vulcan, il n'y en
  a pas : la priorité suit le partage équitable (`docs/cluster.md`). L'ordre de grandeur retenu le 2026-12-19 est de
  10 à 20 jours-GPU (voire un peu plus), parallélisés sur plusieurs L40S sur 5 à 10 jours réels au maximum, sans
  plafond net mais sans abuser (300 jours-GPU serait trop). Reste à relever sur le cluster la part de l'allocation et
  ses éventuelles limites, avec les commandes données dans `docs/cluster.md`. Pour le groupe.
- **Métriques d'évaluation.** La liste de la section « Évaluation » est une proposition du groupe, à valider. Sur les
  objets annotés, faut-il n'évaluer que les pixels purs (`purete.png`), comme sur le banc ?
- **Code commun des données.** Où vivent le téléchargement automatique, l'outil d'annotation et la projection des
  labels ? Proposition : un dossier `donnees/` à la racine de `main`, avec son propre `pyproject.toml`, comme
  `banc-synthese/`. Aujourd'hui, le socle ne prévoit du code que dans les méthodes. Pour le groupe.
- **Dépôt Hugging Face.** Créé le 2026-12-14 sur le compte d'un membre (`Xelema/materials-segmentation`). Reste à
  décider quand le déplacer dans une organisation du groupe, pour que d'autres puissent publier, et à valider la
  licence du banc (CC BY 4.0 proposée). Pour le groupe.

Ce que chaque méthode apporte à ces questions (mesures, ordres de grandeur) est noté dans son `TRACKER.md`.

## Questions closes

- **Q2. Entrées.** Répondu le 2026-12-11 : uniquement les photos et le modèle 3D. Les caméras et la calibration des
  LED accompagnent les photos de MARTINE (P3).
- **Q3. Segmentation de référence des objets réels.** Répondu le 2026-12-11 : il n'y en a pas. C'est un sujet de
  recherche, l'objectif est de faire mieux que les solutions existantes.
- **Q7. Dispositif.** Répondu le 2026-12-11 : celui des encadrants a 126 poses et 16 LED, mais le projet part sur les
  données de MARTINE (30 LED).
- **Q9. Étiquettes de matériau de MARTINE.** Répondu le 2026-12-11 : l'encadrant n'en a pas (voir Q11).
- **Q11. Annotation.** Tranché le 2026-12-11 : on pourra annoter à la main quelques objets, mais ce n'est pas le gros
  du travail. Les chiffres viennent surtout du jeu de synthèse, et le reste de MARTINE sert à une vérification à
  l'œil.
- **Q14. Deux métaux de couleurs différentes.** Répondu le 2026-12-12 par les encadrants : l'or et l'acier polis, de
  même rugosité, sont deux matériaux. Pour un métal, la couleur du reflet fait partie du matériau.
- **Q16. Zones incertaines.** Répondu le 2026-12-12 par les encadrants : non. Tout point reçoit un matériau, même
  quand la méthode hésite.
