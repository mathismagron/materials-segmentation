# Tracker de recherche

Versionné dans le dépôt. Questions ouvertes, décisions datées, journal, expériences, lectures. L'état de référence du
projet est dans `PROJET.md`, les règles de travail dans `AGENTS.md`.

Règles :

- une entrée de journal par séance de travail, avec qui a travaillé et sur quelle branche
- une fiche par expérience, avec son identifiant (E007, E008...), la commande, le commit et le chemin de ses sorties
  dans `runs/`
- chaque décision est datée, avec sa raison. Une décision qui en remplace une autre le dit
- une question tranchée est cochée et renvoie à la décision ou à l'expérience qui la tranche

## Questions ouvertes

### Délimitation de la problématique

Le détail est dans `PROJET.md`, section « Choix qui délimitent le problème ».

- [x] P1. Définition d'un matériau. Tranché le 2026-12-11 : même comportement sous l'éclairage, couleur libre.
  L'albédo ne joue aucun rôle.
- [ ] P2. Géométrie. Un modèle 3D est donné, mais la façon de l'obtenir et de s'en servir n'est pas tranchée (Q10).
- [x] P3. Éclairage. Tranché le 2026-12-11 : LED calibrées et connues.
- [x] P4. Nombre de matériaux. Tranché le 2026-12-11 : toujours estimé.
- [x] P5. Matériaux hors périmètre. Tranché le 2026-12-11 avec l'encadrant : aucun au départ. Transparents et
  translucides inclus mais à risque, exclus si c'est trop compliqué.
- [ ] P6. Nature de la méthode. Orientation hybride (signature de matériau apprise sur synthétique, puis regroupement
  non supervisé par objet). L'analyse approfondie de l'état de l'art est faite le 2026-12-11
  (`docs/etat-de-l-art/choix-de-la-methode.md`). Une proposition détaillée, en version 2, attend la validation du
  groupe et des encadrants : `docs/proposition-methode.md`. Ajustement physique par objet comme méthode principale,
  encodeur appris par point comme part apprise, sans gros modèle d'image au cœur.
- [x] P7. Support de la sortie. Tranché le 2026-12-11 : une vue d'abord, puis le maillage.

### Pour les encadrants

- [x] Q2. Entrées de la méthode. Répondu le 2026-12-11 : uniquement les photos et le modèle 3D. Les caméras et la
  calibration des LED accompagnent les photos de MARTINE (P3).
- [x] Q3. Segmentation de référence des objets réels. Répondu le 2026-12-11 : il n'y en a pas. C'est un sujet de
  recherche, l'objectif est de faire mieux que les solutions existantes.
- [ ] Q5. Calcul. Cluster Vulcan relevé le 2026-12-08 (`docs/cluster.md`) : environ 250 nœuds de 4 L40S 48 Go,
  home 50 Gio, scratch 5 Tio, Internet sur le nœud de connexion seulement, PyTorch 2.14.1 en roue. `blender/4.2.8` y
  voit la L40S en CUDA et en OptiX. Reste à mesurer le temps d'un rendu sur L40S.
- [ ] Q6. Échéance, livrables (rapport, soutenance, code) et composition du groupe.
- [x] Q7. Dispositif. Répondu le 2026-12-11 : celui des encadrants a 126 poses et 16 LED, mais le projet part sur les
  données de MARTINE (30 LED).
- [x] Q9. Étiquettes de matériau de MARTINE. Répondu le 2026-12-11 : l'encadrant n'en a pas (voir Q11).
- [ ] Q13. Un modèle pré-entraîné est-il compatible avec « pas de cartes de réflectance estimées au préalable » ?
  Dans la version 2 de la proposition, il ne reste que SAM 2, pour proposer des régions au palier à une vue. Il ne
  produit que des contours, aucune carte de réflectance.
- [ ] Q14. Deux métaux de couleurs différentes et de même rugosité (or et acier polis) font-ils un seul matériau ?
  P1 dit oui, à confirmer.
- [ ] Q15. À partir de quel écart de brillance deux zones sont-elles deux matériaux ? Et un matériau dont la rugosité
  varie dans l'espace (veines du bois, rouille partielle) fait-il un ou plusieurs matériaux ? La version 2 de la
  proposition en fait un réglage explicite, l'écart minimal entre deux matériaux. Tranché en partie par le groupe le
  2026-12-11, à confirmer avec les encadrants : un tissu et un caoutchouc de même couleur sont deux matériaux, le
  relief fin compte. Restent un seul matériau : deux surfaces lisses et mates de couleurs différentes, que seule la
  couleur distingue.
- [ ] Q16. Sur une seule vue, un point qui ne montre aucun reflet peut rester indécidable. Une sortie avec des zones
  « incertaines » est-elle acceptable pour le premier palier ?
- [ ] Q17. Combien de L40S en même temps, et pendant combien de jours, peut-on utiliser sur le quota de l'encadrant ?
  La version 2 de la proposition demande environ 5 jours-GPU, rendu compris. Une ou deux cartes suffisent.

### Pour le groupe

- [ ] Q10. Modèle 3D. Comment l'obtenir et à quoi il sert dans la méthode ? Pour l'instant, maillage scanné de MARTINE
  et maillage exact du synthétique. Options : garder le maillage scanné, reconstruire par stéréophotométrie
  multi-vues (Li 2020, RNb-NeuS2, SuperNormal, que les convertisseurs de MARTINE prennent en charge, ou DyNSR), ou
  dégrader le maillage (bruit, lissage, décimation). À trancher quand l'usage du maillage dans la méthode sera connu.
- [x] Q11. Étiquettes de matériau de MARTINE. Tranché le 2026-12-11 : on pourra annoter à la main quelques objets, mais
  ce n'est pas le gros du travail. Les chiffres viennent surtout du jeu de synthèse, et le reste de MARTINE sert à une
  vérification à l'œil.
- [ ] Q12. MARTINE a-t-il assez d'objets à plusieurs matériaux ? Sinon, tester aussi sur OpenIllumination ou un autre
  jeu. Observé sur les images par un membre du groupe le 2026-12-11 : `lego` est fait presque d'un seul plastique, en
  de nombreuses couleurs, avec quelques briques transparentes. `sneakers` a beaucoup de matières différentes, toutes
  blanches. Chacun des deux pièges a donc un objet réel : « un matériau, plusieurs couleurs » pour `lego`, « même
  couleur, matériaux différents » pour `sneakers`. Des matières mates qui ne diffèrent que par leur relief fin
  (tissu, caoutchouc) doivent être séparées : décision du 2026-12-11, voir Q15. Objets retenus le 2026-12-12 d'après
  les vignettes du site, à confirmer sur les images : `moka_pot` (métal et plastique noir, téléchargé), `plate`
  (céramique émaillée multicolore) et `straw_hat` (paille et ruban de tissu), non téléchargés. Les autres objets
  restent à regarder.
- [ ] Q18. Définition des points « identifiables », proposée par E007 et à figer avec les critères de réussite avant
  l'étape B. Toutes vues : au moins 2 mesures valides à moins de 10° du reflet et au moins 30 à plus de 20° (71 % de
  la surface de `lego`). Une vue : au moins 1 mesure valide à moins de 10° (7 % des points d'une vue en moyenne).
  Le seuil de 10° convient-il, ou faut-il le lier à la rugosité visée ?

### Scientifiques, à trancher par l'expérience

- [ ] S1. Descripteur par pixel : le vecteur des intensités sous les LED (« lumitexel »), brut, normalisé par sa norme,
  en logarithme, en rapports entre LED ? Comment le rendre totalement insensible à l'albédo tout en gardant la
  spécularité, la rugosité et le caractère métallique ?
- [ ] S2. Séparer le matériau de la géométrie : invariants photométriques, normales estimées par stéréophotométrie puis
  résidu non lambertien, ou modèle de BRDF ajusté par pixel ?
- [ ] S3. Regroupement et nombre de matériaux : k-means, mélange de gaussiennes, regroupement spectral (règle de
  l'eigengap), HDBSCAN, processus de Dirichlet, critère BIC.
- [ ] S4. Régularisation spatiale : coupe de graphe sur les pixels ou sur le maillage, superpixels. Une frontière de
  matériau suit souvent une arête ou un changement de normale.
- [ ] S5. Passage en 3D : segmenter chaque vue puis fusionner sur le maillage, ou regrouper directement les observations
  de chaque point de surface sur toutes les vues et toutes les LED ? Comment étiqueter les zones jamais vues
  (propagation sur le maillage ou en UV) ?
- [ ] S6. Apport du multi-vues par rapport à une seule vue : chaque point est vu sous plus d'angles, sa réflectance est
  donc mieux échantillonnée.
- [ ] S7. LED proches : atténuation en 1/d², anisotropie d'émission, direction qui varie sur l'objet. Faut-il compenser
  avec la calibration avant tout regroupement ?
- [ ] S8. Que garder de SAMa et des méthodes de sélection de matériaux apprises, sachant qu'elles utilisent la couleur
  et une seule lumière par vue ?
- [ ] S9. La forme des objets du jeu de synthèse importe-t-elle ? Si oui, passer à des objets réalistes (Objaverse).
- [ ] S10. Quelle part de la surface montre un reflet dans une vue, et dans N vues, avec le dôme de MARTINE ? Deux
  rugosités de même couleur sont-elles séparables selon le nombre de LED et de vues ? Aucune courbe publiée trouvée.
  Première moitié mesurée sur `lego` le 2026-12-11 (E007) : une mesure à moins de 10° du reflet pour 7 % des points
  d'une vue en moyenne, et pour 86 % de la surface avec les 84 vues. Reste la séparabilité de deux rugosités, à
  l'étape B.
- [ ] S11. L'apprentissage apporte-t-il quelque chose de plus qu'un ajustement physique ? Comparer l'encodeur appris
  par point et l'ajustement physique par objet, sur une vue, sur toutes les vues, et sur des familles de BRDF que
  l'encodeur n'a jamais vues. Remplace la comparaison avec un tronc DINOv3 gelé, abandonnée avec la version 1.
- [ ] S12. Les matériaux réels suivent-ils le modèle de l'ajustement (reflet GGX, diffus de Lambert à rugueux) ?
  Regarder le résidu sur les sphères de calibration de MARTINE, puis sur `lego`.
- [ ] S15. Deux vraies matières lisses et mates, par exemple un plastique et un caoutchouc, donnent-elles des
  mesures distinctes sous ce dôme, une fois la couleur éliminée ? À tester sur les BRDF mesurées de MERL avant
  d'entraîner quoi que ce soit (étape C bis de la proposition). Un réseau ne peut pas séparer ce que les mesures
  confondent.
- [ ] S14. Le relief fin sépare-t-il les matières mates ? Sur `sneakers`, le tissu et le caoutchouc ont-ils des
  reliefs distincts à l'échelle d'un pixel en d4 ? Le maillage scanné contient-il déjà ce relief ? Étape A bis de
  la proposition.
- [x] S13. L'exposition est-elle la même à toutes les poses et pour toutes les LED d'un objet de MARTINE ? Oui pour
  `lego` et `sneakers`, vérifié le 2026-12-11 : ouverture, sensibilité (100 ISO) et temps de pose identiques sur
  les 2 520 images de chacun, et entre les deux objets (lu dans `sfm.json`). Les intensités des LED sont relatives,
  à une échelle commune près.

Le second rapport et `docs/proposition-methode.md` donnent une réponse provisoire à S1 à S8. Elle reste à confirmer
par les étapes A à H de la proposition.

## Décisions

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
| 2026-12-11 | Méthode (P6) : orientation hybride à confirmer après l'analyse de l'état de l'art. SAMa peut inspirer la méthode et sert de référence à battre. Le réseau peut être gros, entraîné sur le cluster | Choix du groupe. Remplace la décision « petit réseau » prise plus tôt le même jour |
| 2026-12-11 | Données : MARTINE et le jeu de synthèse Blender. OpenIllumination ou un autre jeu si MARTINE manque d'objets à plusieurs matériaux. Objaverse si la forme s'avère importer | Choix du groupe |
| 2026-12-11 | Annotation : quelques objets réels pourront être annotés à la main, sans que ce soit le gros du travail. Les chiffres viennent surtout du synthétique. Remplace « pas d'étiquettes pour MARTINE » | Choix du groupe |
| 2026-12-11 | Géométrie (P2, Q10) : pas encore tranchée. Provisoirement, maillage scanné de MARTINE et maillage exact du synthétique | Choix du groupe |
| 2026-12-11 | La documentation (`PROJET.md`, `TRACKER.md`, `AGENTS.md`, `CLAUDE.md`, `docs/`) est versionnée dans le dépôt et fait foi. Remplace la décision du 2026-12-04 qui la gardait locale | Coordination du groupe : tout le monde a les mêmes informations |
| 2026-12-11 | Travail en branches, commits réguliers, revue avant fusion dans `main`, mise à jour de la doc dans la même branche que le travail (règles dans `AGENTS.md`) | Travail à plusieurs, humains et agents, sans perte d'information |
| 2026-12-11 | L'article de DyNSR (copie de relecture confidentielle) ne doit pas être dans le dépôt, qui est public | Confidentialité de la relecture |
| 2026-12-11 | Calcul sobre : environ 5 jours d'utilisation du cluster, nombre de L40S en parallèle à demander (Q17). Pas de ré-entraînement d'un gros modèle. Remplace « le réseau peut être gros, entraîné sur le cluster » du même jour | Le calcul est pris sur le quota de l'encadrant, à ne pas épuiser |
| 2026-12-11 | Le relief fin de la surface fait partie du matériau : un tissu et un caoutchouc de même couleur sont deux matériaux, même mats tous les deux. Un motif imprimé reste de la couleur et ne compte pas. Précise P1, à confirmer avec les encadrants (Q15) | Choix du groupe, à partir de `sneakers`, faite de plusieurs matières toutes blanches. Une définition limitée aux reflets les aurait réunies |
| 2026-12-11 | Indépendance au dispositif (P8) : la méthode doit fonctionner sur n'importe quel jeu multi-vues et multi-éclairages calibré, quelle que soit la disposition des lumières. L'encodeur appris s'entraîne sur des dispositifs tirés au hasard. À démontrer sur un second jeu | Exigence du groupe. MARTINE n'est que le jeu de développement |
| 2026-12-11 | Proposition de méthode réécrite (version 2) : ajustement physique par objet comme méthode principale, encodeur appris par point comme part apprise, sans gros modèle d'image au cœur. La version 1 (tronc DINOv3 gelé, attention sur l'axe lumière) est abandonnée. La version 2 reste à valider par le groupe et les encadrants, P6 n'est pas tranché | Relecture critique : sous un dôme fixé à la caméra, le signal est dans les mesures d'un point sur toutes ses vues, pas dans les images. Chances de bons résultats jugées meilleures, pour moins de calcul |
| 2026-12-12 | Objets réels de test, dans cet ordre : `rock` (référence mate d'une seule matière), les deux sphères de calibration, `moka_pot`, `plate`, `sneakers`, puis `lego` en dernier, comme cas difficile. Remplace `lego` comme premier objet | Sur `lego`, le bon résultat est « un seul groupe », qu'une méthode qui ne sépare rien obtient aussi, et son plastique translucide sort du modèle |

## Journal

### Avant le 2026-12-11 (résumé)

- 2026-12-04 et 2026-12-05 : générateur de données de synthèse V1 puis V2 (formes procédurales, 3DCoMPaT++, ABO), sur une
  branche locale non poussée (`feat/generateur-synthetique`), abandonné le 2026-12-08.
- 2026-12-08 : rendu Blender validé sur de vraies photos reflex DTC (E005), première scène de matériaux ambientCG sous
  16 LED avec vérité terrain contrôlée (E006), recherche sur les jeux de matériaux, cluster Vulcan relevé et testé.

### 2026-12-11 Recadrage avec les encadrants

- Nouvel objectif : segmenter par matériau sans cartes de réflectance pré-estimées, à partir des seules images
  multi-vues et multi-éclairages, et d'un modèle 3D. Une vue sous plusieurs LED est un premier palier, la 3D est visée.
- Jeu réel : MARTINE (https://github.com/martine-benchmark/martine-dataset), vérifié en ligne : 28 objets, 84 poses,
  dôme de 30 LED calibrées dans le repère de la caméra, EXR linéaires, maillages scannés, pas d'étiquettes de matériau.
  L'objet `lego` est déjà téléchargé (d8, vérité terrain) sur le PC de développement.
- Code et article de DyNSR reçus de l'encadrant, gardés hors dépôt. L'article est une copie de relecture confidentielle.
- Premier rapport sur l'état de l'art : `docs/etat-de-l-art/segmentation-materiaux-multi-eclairage.md`. Conclusions :
  - aucune méthode publiée ne segmente par matériau à partir de piles sous LED proches, ni ne mesure la séparation de
    deux matériaux de même couleur
  - chez les méthodes à matériaux de base (Lensch, Goldman, Hertzmann et Seitz, Nam), la segmentation est un
    sous-produit de l'estimation de la réflectance, avec un nombre de matériaux fixé à la main et aucun chiffre publié
  - le seul levier physique identifié pour séparer deux matériaux de même couleur : décrire la façon dont l'intensité
    varie avec l'éclairage, dans le repère local de la surface, après correction des LED proches. Plusieurs méthodes
    initialisent par la couleur, ce qu'il faut éviter
  - les réseaux disponibles (stéréophotométrie universelle, segmenteurs d'images) ne sont ni faits pour des LED
    proches ni testés pour cette tâche
  - en 3D, la pratique courante est de voter sur les faces du maillage (visibilité, angle de vue), puis de lisser par
    champ de Markov
  - aucun jeu réel multi-vues n'a d'étiquettes de matériau
- Ménage : rendus Blender, planches de `runs/`, ancienne documentation et scripts de rendu non commités supprimés. Les
  données téléchargées sont gardées.
- Délimitation faite avec l'encadrant (réponses reportées dans les questions et les décisions) :
  - un même matériau en deux couleurs fait un seul matériau
  - utiliser surtout des caractéristiques physiques, ni étiquettes de classe ni zones visuelles
  - nombre de poses et de LED à notre choix, on reprend MARTINE (84 et 30)
  - une carte de segmentation abstraite suffit pour l'instant
  - pour le jeu de synthèse, une scène où 3 couleurs et 3 matériaux se croisent
  - pas de segmentation de référence des objets réels, sujet de recherche
- Lecture du document de Mathis du 2026-12-11 (PDF à la racine du dépôt). Divergences tranchées par le groupe :
  - définition du matériau : la nôtre, sans albédo (le document retenait l'identité visuelle)
  - méthode : orientation hybride à confirmer, SAMa comme inspiration possible et référence, gros réseau possible
  - données : MARTINE et synthétique Blender (le document prévoyait nos propres captures, OpenIllumination et
    Objaverse). OpenIllumination en secours, Objaverse si la forme importe
  - annotation : quelques objets à la main, pas le gros du travail (le document la jugeait indispensable)
  - géométrie : pas encore tranchée (le document proposait la stéréophotométrie multi-vues de Li 2020)
  - palier par vue d'abord (le document allait directement en 3D)
  - idées du document reprises : regroupement par HDBSCAN ou spectral (eigengap), propagation des étiquettes aux zones
    cachées, cohérence multi-vues jamais seule, limites de SAMa (segmentation gloutonne, éclairage non exploité)
  - faits du document à corriger : OpenIllumination n'a 142 éclairages OLAT que pour 20 de ses 64 objets, Murmann 2019
    a des étiquettes de matériau denses (vue unique), et le code de SAMa semble publié depuis mars 2026 (à vérifier)
- Documentation rendue commune : versionnée dans le dépôt, règles de travail dans `AGENTS.md`, poussée sur la branche
  `docs/documentation-commune` avec une demande de fusion. Le `README.md` renvoie vers elle.
- `docs/recherches.md` retiré de la doc commune : c'était surtout l'historique de l'approche abandonnée. Le tableau
  des sources d'objets 3D et leurs pièges sont passés dans `docs/generation-blender.md`.
- L'article confidentiel de DyNSR, un temps présent dans le dépôt public, en a été retiré le 2026-12-11, historique
  compris (vérifié sur `origin/main`).

### 2026-12-11 État de l'art approfondi et proposition de méthode

- Auteur : xelema, avec un agent. Branche : `docs/etat-de-l-art-methode`.
- Second rapport d'état de l'art : `docs/etat-de-l-art/choix-de-la-methode.md`. Six recherches en ligne (encodeurs
  multi-éclairages, similarité de matériaux, modèles de fondation, signature par point, regroupement et passage en
  3D, travaux les plus proches), relues en partie. Vérifié à la main le 2026-12-11 : licence et contenu du dépôt de
  LINO-UniPS, licence de DINOv3, existence du dépôt de SAMa, description du dôme dans l'article de MARTINE.
- Conclusions qui pèsent sur la méthode :
  - aucun travail équivalent trouvé. La nouveauté tient dans la combinaison et dans l'évaluation, chaque brique a un
    précédent
  - une signature par pixel sur une seule vue ne suffit pas : sans reflet visible, mat et brillant se confondent. Il
    faut partager l'information entre pixels et entre vues, et sortir une confiance
  - diviser par l'intensité du pixel ne retire pas la couleur. L'indépendance à l'albédo doit être apprise, par
    échange de la couleur diffuse entre rendus d'une même scène
  - l'attention sur l'axe lumière existe (LINO-UniPS, GeoUniPS), mais seulement pour estimer des normales
  - les modèles de similarité de matériaux (Materialistic, SAMa, DuMaS, Φeat, MatSeg) lisent une image et comptent
    la couleur comme partie du matériau
- Deux travaux proches manqués par le premier rapport : Khawaja et al. 2024 (regroupement sans étiquettes de profils
  sous dôme, en patrimoine) et Lee et al. 2021 (réseau supervisé sur les 25 éclairages de Murmann, 8 classes).
- Corrections du premier rapport :
  - le code, les poids et les données de SAMa sont publics depuis mars 2026, sous licence de recherche non commerciale
  - le mode automatique de SAMa ne sème ses clics sur les couleurs que dans la première version de l'article
  - les chiffres de Φeat ont changé entre versions : 72,0 contre 59,7 pour DINOv3 dans la version 2, qui fait foi
- Proposition de méthode rédigée, à valider : `docs/proposition-methode.md`. Elle ne change pas l'état de référence
  tant qu'elle n'est pas validée. Nouvelles questions pour les encadrants : Q13 à Q17.
- Proposition redimensionnée le même jour pour un calcul sobre. Une première version comptait 50 à 300 jours-GPU,
  jugés beaucoup trop. Le socle tient maintenant en 8 jours-GPU, rendu compris : tronc DINOv3 gelé du début à la
  fin, décodeur par point pré-entraîné sur des mesures simulées sans rendu, jeu de synthèse d'environ 1 000 objets,
  quatre ablations au plus. Sortent du socle : l'affinage du tronc, la reprise de LINO-UniPS, la fusion apprise.
- Relecture critique de la proposition par un agent indépendant, le même jour. Elle la remet en cause, et l'auteur
  partage ses conclusions. Résumé en tête de `docs/proposition-methode.md`. Points principaux : le tronc DINOv3 et
  les blocs sur l'axe lumière n'apportent presque rien (sur `lego`, l'objet ne couvre que 4,9 % de l'image en d8,
  mesuré), les vues doivent être mises en commun au niveau des mesures brutes, l'indépendance à la couleur a une
  limite physique, et il manque un ajustement physique par objet, qui serait la référence la plus forte.
  Conception recommandée : ajustement physique par objet, encodeur appris par point sans tronc d'image, régions
  pour le palier à une vue, pour 4 à 6 jours-GPU.
- Décision de réécrire la proposition, prise le même jour (voir les décisions). La version 2 est dans
  `docs/proposition-methode.md` : ajustement physique par objet où la couleur de chaque point est éliminée par le
  calcul, encodeur appris par point entraîné sur des mesures simulées avec la vraie géométrie du dôme, mise en
  commun par régions au palier à une vue, sorties « incertain » et « hors modèle », environ 5 jours-GPU. Elle
  propose aussi des critères de réussite chiffrés, à figer avant de lancer. Elle reste à valider.
- Erreurs de fait corrigées dans la proposition : DINOv3 n'est pas en tête pour le matériau (RADIOv3 et PE Spatial
  font mieux sur le banc de Φeat), le résidu d'alignement de 1,22 pixel vaut 0,15 pixel en d8, et le diffus du
  Principled BSDF de Blender 4.2 est lambertien (rugosité du diffus ajoutée en 4.3, vérifié).
- Données ajoutées sur le PC de développement : `lego` en d4, `sneakers` en d4 avec sa vérité terrain, la calibration
  des LED, les deux sphères de calibration, la mire de couleur et `mvps_led_exclusions.json`. 21,5 Go en tout. Tout
  ce qu'il faut pour les étapes A, B et C de la proposition est là. Fiche écrite : `docs/martine.md` (contenu,
  conventions de repères, modèle des LED, pièges, usage de chaque élément).
- Relevé sur ces données : un point est vu dans 39 vues sur 84 en médiane, sur `lego` comme sur `sneakers`. Les
  masques de propriétés diffèrent d'un objet à l'autre (`specular` et `transparent` pour `lego`, `lambertian` et
  `excluded` pour `sneakers`). La mire de couleur ne peut pas servir de référence pour la couleur des LED. Les
  sphères n'existent qu'en pleine résolution et leur repère n'est pas en mm.
- Premières mesures sur la calibration des LED (S10, à compléter à l'étape A) : trois anneaux de 10 LED à environ
  18°, 32° et 44° de l'axe de visée pour un objet à 700 mm. Dans une vue, un reflet net n'est visible que près de
  l'une des 30 bissectrices, à 9°, 16° ou 22° de la direction de vue, soit au plus 15 % des pixels d'une sphère.
- Écart apparent dans la documentation de MARTINE, levé : les LED 24 et 25 sont noires à 30 poses environ selon le
  README de la calibration, et à écarter à 40 poses selon `DATA_FORMAT.md`, qui compte aussi une zone de transition
  où elles sont faiblement allumées. On suit la liste de 40 poses de `mvps_led_exclusions.json`.
- Précision de P1 par le groupe, à partir des objets réels : `lego` est fait presque d'un seul plastique en de
  nombreuses couleurs, `sneakers` de plusieurs matières toutes blanches. Un tissu et un caoutchouc de même couleur
  doivent être deux matériaux : le relief fin fait partie du matériau, un motif imprimé non (voir les décisions).
  Conséquence pour la proposition : une section « Relief fin » est ajoutée. Une normale par pixel, par
  stéréophotométrie sur les 30 LED, comparée à la normale lisse du maillage, puis décrite sur un petit voisinage.
  Nouvelle étape A bis et nouvelle question S14. Ce n'est qu'une conception, rien n'est mesuré.
- Question du groupe : un réseau bien entraîné pourrait-il séparer un plastique mat et un caoutchouc mat lisses ?
  Réponse retenue : seulement si leurs mesures diffèrent au-delà du bruit, et seulement s'il a appris sur de vraies
  matières. Test préalable ajouté à la proposition (étape C bis, S15), sur les BRDF mesurées de MERL.
- Session de code lancée sur la branche `feat/mesures-par-point`, partie de cette branche, dans un worktree à part
  (`materials-segmentation-mesures`) : mesures par point sur `lego`, vérification de la chaîne, étape A.
- Reste à faire : valider la proposition, puis lancer ses étapes A, B et C, qui ne demandent ni rendu massif ni
  entraînement. La calibration des LED de MARTINE (`calibration/lights/`) n'est pas encore téléchargée.

### 2026-12-11 Mesures par point et étape A (E007)

- Auteur : xelema, avec un agent. Branche : `feat/mesures-par-point`, partie de `docs/etat-de-l-art-methode`.
- Premier code du dépôt : `matseg/` (mesures par point, vérification, étape A), `tests/`, `pyproject.toml` géré
  par `uv`, `.gitignore`. Description et format de la table dans `docs/mesures-par-point.md`.
- Table des mesures de `lego` construite en d8 : 50 000 points, 84 poses, 30 LED, 1 932 908 observations, 3,3 Go
  hors dépôt, en 1 min 46 s sur processeur.
- Chaîne vérifiée (E007) : la bonne convention gagne nettement contre l'absence du retournement `W` et contre un
  décalage des LED d'un cran. Le modèle isotrope et l'image noire ne se départagent pas sur `lego`, ce qui
  s'explique (objet au centre du dôme, image noire à 0,7 % du signal).
- Étape A faite sur `lego` (E007) : couverture du reflet selon le nombre de vues, lien avec la rugosité GGX,
  bruit des images noires, définition proposée des points identifiables (Q18).
- Écarts relevés avec la doc :
  - `docs/proposition-methode.md` disait que l'angle entre la lumière et la vue ne dépasse pas 45°. Mesuré sur
    `lego` : jusqu'à 52°, 48° au centile 95. Phrase corrigée.
  - Le README de la calibration place les LED à environ 0,75 m des objets. Mesuré sur `lego` : 628 mm en médiane.
    Précisé dans `docs/martine.md`.
  - `docs/martine.md` complété : structure de `sfm.json`, lecture des EXR, saturation, zones de `lego` hors masques.
  - La proposition annonce environ 1 200 mesures par point. Mesuré : 1 160 au total, dont 903 valides en médiane.
    Elle juge les ombres portées surtout cachées à la caméra. Mesuré : 8,6 % des mesures des points visibles sont
    dans une ombre portée, et 15,0 % ont `n·l ≤ 0`. Ces deux phrases ne sont pas modifiées.
- Reste à faire : valider Q18, étape B (ajustement physique en simulation), puis étape C. La table n'existe que
  pour `lego` en d8.

### 2026-12-12 Modèle mat amélioré (E008)

- Auteur : xelema, avec un agent. Branche : `feat/mesures-par-point`.
- `rock` et `moka_pot` téléchargés en d8 avec leur vérité terrain (4,4 Go). `rock` sert de référence mate,
  `moka_pot` servira à l'étape C (deux matières opaques de teintes proches).
- `lego` jugé mauvais premier objet : son bon résultat est « un seul groupe », qu'une méthode qui ne sépare rien
  obtient aussi, et son plastique sort du modèle. Il passe en dernier, comme cas difficile.
- Nouveau module `matseg/diffus.py` : diffus rugueux et normale affinée par point. Fiche E008.
- Reste à faire : même contrôle sur les zones mates de `sneakers` et sur la sphère mate, puis étape B.
- Branche `docs/etat-de-l-art-methode` fusionnée dans cette branche. Les deux conflits de ce tracker sont résolus
  en gardant les deux versions. Doc complétée : ordre des objets de test, `rock` et `moka_pot` dans
  `docs/martine.md`, phrase fausse sur les ombres portées corrigée dans la proposition.
- `PROJET.md` et `TRACKER.md` publiés sur `main` à la demande d'un membre du groupe, sans demande de fusion. Le reste
  (documents détaillés, code) attend sur les branches.

## Expériences

Les sorties de E001 à E006 ont été supprimées le 2026-12-11. Ce qu'elles ont appris sur Blender est dans
`docs/generation-blender.md`.

| ID | Date | Question visée | Résultat en une ligne |
|---|---|---|---|
| E001 | 2026-12-04 | Le générateur V1 produit-il des scènes correctes, à quel coût ? | chaîne correcte, bruit par LED 9,5 % en médiane à 128 échantillons |
| E002 | 2026-12-05 | Les modèles ABO sont-ils réalistes et étiquetables ? | réalistes, mais un seul matériau glTF par modèle |
| E003 | 2026-12-05 | 3DCoMPaT++ donne-t-il des objets étiquetés rendables ? | étiquettes exactes par partie, métallicité des données à corriger |
| E004 | 2026-12-05 | Le générateur V2 tient-il sur les vraies données ? | oui, mais générateur abandonné ensuite |
| E005 | 2026-12-08 | Un objet DTC rendu dans Blender ressemble-t-il à sa vraie photo ? | oui, écart moyen 0,05 en sRGB, rendu un peu plus doux que la photo |
| E006 | 2026-12-08 | Une scène sous 16 LED donne-t-elle des images et une vérité terrain justes ? | oui, étiquettes projetées justes à 100 %, 25 s par pose, bruit par LED 4,6 % à 1 024 échantillons |
| E007 | 2026-12-11 | La chaîne des mesures par point est-elle juste, et quelle part de la surface de `lego` a une mesure près du reflet ? | chaîne validée contre 5 conventions fausses. À moins de 10° du reflet : 7 % des points d'une vue, 86 % de la surface en 84 vues |
| E008 | 2026-12-12 | D'où vient l'écart au modèle mat, et un meilleur modèle le réduit-il ? | sur `rock`, l'écart médian passe de 0,136 à 0,071 avec un diffus rugueux et une normale affinée par point. Plancher à 0,060 |
| E009 | 2026-12-12 | Les chiffres de l'étape A tiennent-ils de d8 à d4 sur `lego`, et que valent-ils sur `sneakers` ? | en cours |

Gabarit d'une fiche :

```
### E000. Titre court
- Question ou hypothèse :
- Auteur et branche :
- Données :
- Méthode et paramètres (commande exacte, commit) :
- Métriques :
- Sorties : runs/E000_.../
- Résultats :
- Conclusion et suite :
```

### E007. Mesures par point sur `lego` et ce que le dôme permet de distinguer (étape A)

- Question ou hypothèse : la chaîne des mesures par point est-elle juste (repères, ordre des LED, éclairement) ?
  Puis, avec la géométrie seule, quelle part de la surface a une mesure près du reflet, dans une vue et dans N vues
  (S10) ?
- Auteur et branche : xelema, avec un agent. `feat/mesures-par-point`.
- Données : MARTINE, `lego/mvps/d8` (84 poses × 30 LED, 1 196 × 797), `lego/gt` (`gt.ply`, `gt_pcd.npy`, masques
  `specular` et `transparent`, compte de visibilité), `calibration/lights/anisotropic.json` et `isotropic.json`,
  `docs/mvps_led_exclusions.json`.
- Méthode et paramètres : commit `5781eb0`, variable `MATERIALS_SEG_DATA` définie, processeur seul, 4 minutes en
  tout.

  ```
  uv run python -m matseg.mesures --objet lego --tier d8 --points 50000
  uv run python -m matseg.verification
  uv run python -m matseg.dome
  uv run pytest
  ```

  50 000 points tirés uniformément en aire sur `gt.ply` (graine 0), normales lissées sur 0,25 mm de rayon. Une
  mesure est valide si le point est visible, hors ombre portée, avec `n·l > 0`, sous une LED non écartée. Détail de
  la chaîne et format de la table : `docs/mesures-par-point.md`.
- Métriques : résidu relatif et corrélation d'un ajustement mat par point, erreur de normale par stéréophotométrie
  mate, et les mêmes chiffres avec une convention fausse à la fois. Puis part des points ayant au moins une mesure
  valide dont la bissectrice lumière-vue est à moins de θ de la normale.
- Sorties : `runs/E007_dome/` (`verification.json`, `planche_mat.png`, `dome.json`, `dome_couverture.png`,
  `dome_distributions.png`). Table des mesures : `MATERIALS_SEG_DATA/derived/mesures/lego_d8_50000/`, 3,3 Go.
- Résultats, tous mesurés sauf mention contraire :
  - **La chaîne est validée.** 1 932 908 observations (point, pose), 39 vues par point en médiane, comme le compte
    de MARTINE. Contre-épreuves sur 5 000 points et 12 poses :

    | Convention | Résidu mat médian | Erreur de normale médiane |
    |---|---|---|
    | Référence | 0,210 | 8,5° |
    | Sans le retournement `W` | 0,653 | 31,6° |
    | LED décalées de +1 ou de −1 dans leur anneau | 0,403 et 0,404 | 31,9° et 31,4° |
    | Modèle de LED isotrope | 0,210 | 8,5° |
    | Sans soustraire l'image noire | 0,209 | 8,4° |

    Le retournement `W` et l'ordre des LED gagnent nettement. Le modèle isotrope et l'image noire ne se départagent
    pas sur `lego` : l'objet est au centre du dôme, les deux éclairements ne diffèrent que de 1,4 % (dispersion), et
    l'image noire vaut 0,7 % du signal médian. Sur les briques opaques lisses (zone `specular`, 45,6 % des points),
    le résidu mat médian est de 0,165 et l'erreur de normale de 4,1°. Sur la zone `transparent`, 0,674 et 33,3°.
    Les ombres portées prédites sont justes : la mesure y vaut 5 % de la prédiction mate en médiane. Tableau complet
    dans `docs/mesures-par-point.md`.
  - **Mesures.** 74,4 % des mesures des points visibles sont valides, 15,0 % ont `n·l ≤ 0`, 8,6 % sont dans une
    ombre portée, 3,2 % viennent d'une LED à écarter. Un point a 903 mesures valides en médiane (318 à 1 350 entre
    les centiles 5 et 95). Les LED sont à 628 mm des points en médiane (557 à 690).
  - **Part de la surface ayant au moins une mesure valide à moins de θ du reflet.** Sous-ensembles de vues tirés
    au hasard, 200 tirages, rapportés à toute la surface.

    | Vues | θ = 2° | 5° | 10° | 15° | 20° |
    |---|---|---|---|---|---|
    | 1 vue, parmi les points de la vue (moyenne des 84 vues) | 0,3 % | 2,1 % | 7,1 % | 13,7 % | 22,3 % |
    | 1 | 0,1 % | 0,9 % | 3,2 % | 6,5 % | 10,1 % |
    | 2 | 0,3 % | 1,8 % | 6,0 % | 11,7 % | 19,1 % |
    | 4 | 0,5 % | 3,1 % | 10,3 % | 20,5 % | 33,8 % |
    | 8 | 1,1 % | 6,8 % | 22,7 % | 39,5 % | 56,0 % |
    | 16 | 2,1 % | 12,3 % | 37,9 % | 58,6 % | 76,2 % |
    | 84 | 7,8 % | 37,2 % | 86,1 % | 93,1 % | 95,3 % |

    D'une vue à l'autre, la part à moins de 10° va de 0,7 % à 51 %. Avec les 84 vues, 71,2 % des points ont au
    moins 2 mesures à moins de 10°, et 57,6 % au moins 3. À moins de 5°, 15,8 % en ont au moins 2.
  - **Lien avec la rugosité.** Le lobe GGX tombe à la moitié de son pic quand l'angle entre la normale et la
    bissectrice vaut `θ½`, avec `tan θ½ = α √((√2 − 1) / (1 − √2 α²))`, soit environ 36,9° × α pour α petit.
    Formule dérivée de `D(θ) = α² / (π (cos²θ (α² − 1) + 1)²)` et vérifiée numériquement à 0,001° près (test
    automatique). `θ½` vaut 3,7° pour α = 0,1, 7,5° pour 0,2, 11,7° pour 0,3 et 21,8° pour 0,5. Dans l'autre
    sens, les seuils de 2°, 5°, 10°, 15° et 20° correspondent à α = 0,054, 0,134, 0,26, 0,37 et 0,47 (rugosité de
    Blender 0,23, 0,37, 0,51, 0,61 et 0,68).
  - **Distributions.** Seules 0,54 % des mesures valides sont à moins de 10° du reflet, et 3,4 % à moins de 20°
    (médiane 53°). L'angle entre la lumière et la bissectrice se groupe autour de 9°, 16° et 22°, un paquet par
    anneau, avec un maximum de 26,0°. L'angle entre la lumière et la vue atteint donc 52°, et 48° au centile 95.
  - **Bruit.** Dans le masque, en d8, l'image noire vaut 1,8e-4, 3,5e-5 et 9,2e-5 en R, V et B, soit 0,7 % du
    signal valide médian (0,014). Son bruit, estimé sur les différences entre pixels voisins, vaut 2,7e-5 en
    niveau de gris. Le signal valide vaut 34, 525 et 2 280 fois ce bruit aux centiles 5, 50 et 95. Le bruit au
    niveau du signal n'est pas mesurable avec une seule prise par LED. Borne haute très large, par les différences
    entre pixels voisins d'images éclairées : 3,9 %, texture et ombrage compris.
  - **Force du reflet, par le calcul** (supposition : plastique à F0 = 0,04, lumière à 32° de la vue). Le pic du
    reflet GGX vaut 5,4 % du diffus d'un blanc d'albédo 0,8 et 1,07 fois celui d'un noir d'albédo 0,04 pour
    α = 0,5. Pour α = 0,1, il vaut 1,35 fois le diffus du blanc. Le calcul simple de la proposition est confirmé.
    Un reflet à 5 % du diffus d'un point clair vaut encore une centaine de fois le bruit de l'image noire.
  - **Définition proposée des points identifiables** (Q18). Toutes vues : au moins 2 mesures valides à moins de
    10° du reflet, et au moins 30 à plus de 20° pour fixer la couleur. Cela fait 71,2 % de la surface de `lego`,
    79,4 % de la zone `specular` et 55,7 % de la zone `transparent`. La seconde condition est remplie par 99,1 %
    des points. Une vue : au moins 1 mesure valide à moins de 10° parmi les 30 LED, soit 7,1 % des points de la vue
    en moyenne. À 10°, un lobe GGX est encore à plus de la moitié de son pic pour α ≥ 0,26, et à plus du dixième
    pour α ≥ 0,12.
- Conclusion et suite :
  - Le socle des mesures par point est prêt pour les étapes B et C. Un test automatique garde la chaîne.
  - Les vues comptent bien plus que les LED, ce que la proposition annonçait. Sur une vue, 93 % des points n'ont
    aucune mesure à moins de 10° du reflet. La mise en commun par régions y est indispensable, et la part
    identifiable dépend beaucoup de la vue.
  - Avec les 84 vues, un matériau assez rugueux (α ≥ 0,26) est vu dans son lobe sur 86 % de la surface. Un matériau
    très brillant (α < 0,1) ne l'est que sur 8 % à 37 % des points : son lobe ne peut s'estimer qu'en partageant
    les mesures entre points, ce que fait l'ajustement à lobes partagés.
  - Le bruit du capteur n'est pas le facteur limitant. L'écart au modèle mat l'est : résidu de 0,17 sur les briques
    opaques. L'étape B doit donc simuler un écart de modèle (diffus non lambertien, erreur de normale de quelques
    degrés), pas seulement un bruit additif.
  - Non vérifié : le modèle anisotrope des LED sur un objet excentré, le niveau de saturation (la résolution d1
    n'est pas téléchargée), le bruit au niveau du signal, l'écart de 1° entre le repère de la calibration et celui
    de l'objet, la nature des 43 % de points de `lego` hors des deux masques (résidu mat de 0,30). Un seul objet,
    en d8.
  - Suite : figer la définition des points identifiables (Q18), puis étape B sur la table existante, en remplaçant
    les valeurs mesurées par des valeurs simulées aux mêmes angles.

### E008. Modèle mat amélioré : diffus rugueux et normale affinée, sur `rock` et `lego`

- Question ou hypothèse : E007 laissait un écart au modèle mat de 0,165 sur les briques lisses de `lego`. Vient-il
  de l'objet ou de la chaîne ? Un meilleur modèle du mat le réduit-il ?
- Auteur et branche : xelema, avec un agent. `feat/mesures-par-point`.
- Données : MARTINE, `rock/mvps/d8` et `rock/gt` (téléchargés le 2026-12-11 avec `moka_pot`, 4,4 Go), `lego/mvps/d8`.
  `rock` est un galet gris, mat, d'une seule matière, entièrement dans le masque `lambertian`.
- Méthode et paramètres : code de `matseg/diffus.py`, commit `7e690e9`. Processeur seul, environ 6 minutes par objet.

  ```
  uv run python -m matseg.mesures --objet rock --tier d8 --points 50000
  uv run python -m matseg.verification --objet rock --tier d8 --points 50000 --sortie runs/E008_rock
  uv run python -m matseg.diffus --objet rock
  uv run python -m matseg.diffus --objet lego
  ```

  10 000 points tirés dans la table. Deux ajouts au modèle de Lambert : un diffus rugueux d'Oren-Nayar, de rugosité
  `sigma` commune à l'objet et choisie parmi 6 valeurs, et une normale par point, recalculée par stéréophotométrie
  sur toutes les vues du point, hors reflet.
- Métriques : résidu relatif par point (comme E007), écart entre normale affinée et normale du maillage, écart
  entre les normales affinées sur deux moitiés de vues indépendantes, gain mesure sur prédiction par LED.
- Sorties : `runs/E008_rock/verification.json`, `runs/E008_diffus/diffus_rock.json` et `diffus_lego.json`.
- Résultats, tous mesurés :
  - **La chaîne est confirmée sur un second objet.** Sur `rock`, l'erreur de normale médiane est de 5,9° avec la
    bonne convention, 60° sans le retournement `W`, 32,6° avec les LED décalées d'un cran.
  - **Résidu médian, hors reflet.**

    | Modèle | `rock` | `lego` |
    |---|---|---|
    | Lambert, normale du maillage (E007) | 0,136 | 0,223 |
    | Diffus rugueux, normale du maillage | 0,108 | 0,223 |
    | Lambert, normale affinée | 0,092 | 0,187 |
    | Diffus rugueux, normale affinée | 0,071 | 0,187 |
    | Idem, avec une échelle libre par vue (plancher) | 0,060 | 0,162 |

  - **Le diffus de `rock` est rugueux, celui de `lego` ne l'est pas.** Meilleur `sigma` : 0,2 pour `rock`, 0 pour
    `lego`. Avec un diffus de Lambert, `rock` paraît 16 % trop clair en vue rasante et 5 % trop sombre de face.
  - **La normale du maillage est trop lisse.** La normale affinée s'en écarte de 5,5° en médiane sur `rock` et de
    6,3° sur `lego`. Elle est reproductible : deux moitiés de vues indépendantes donnent la même à 0,6° près sur
    `rock`, à 1,9° sur `lego`.
  - **Gain par LED.** Avec Lambert et la normale du maillage, il varie de 6 % d'une LED à l'autre, avec le même
    motif sur les deux objets (corrélation 0,93). Avec le modèle amélioré, il ne varie plus que de 2,8 % sur `rock`
    et le motif commun disparaît presque (corrélation 0,36 au sein des anneaux). L'anneau extérieur reste 3 % trop
    sombre sur `rock`, 6 % sur `lego`.
  - **Ombres portées sur `rock`.** 3,8 % des mesures. 92 % d'entre elles ont `n·l` inférieur à 0,2 : ce sont des
    lumières rasantes. Le rapport de 1,09 relevé d'abord portait sur les rares autres, il n'indique pas un défaut.
- Conclusion et suite :
  - L'écart de E007 venait du modèle, pas d'un défaut de la chaîne. Sur un vrai mat, le modèle amélioré explique
    les mesures à 7 % près, pour un plancher de 6 %.
  - Supposition, non vérifiée : le motif commun aux deux objets vient d'une petite inclinaison systématique, comme
    le décalage d'environ 1° du repère de la calibration, ou la lumière renvoyée par le plateau. La normale
    affinée l'absorbe.
  - Le résidu de `lego` reste élevé (0,187). Il mélange des briques opaques, des zones transparentes et des
    creux entre picots. Ce n'est pas un objet pour valider un modèle mat.
  - Pour l'ajustement physique (étape B) : prévoir un diffus rugueux par matériau et une normale par point. Une
    normale libre peut aussi absorber un reflet décalé : elle est calculée hors reflet, et c'est à surveiller.
  - Pas de correction des gains des LED : ce qui reste est faible et peu commun aux deux objets.

### E009. Étape A selon la résolution et l'objet : `lego` en d8 et d4, `sneakers` en d4

- Question ou hypothèse : les chiffres de l'étape A (E007, `lego` en d8) tiennent-ils quand on passe en d4, là où
  le pixel fait 0,25 mm au lieu de 0,5 mm ? Que valent-ils sur `sneakers`, objet à formes courbes et à plusieurs
  matières, qui n'existe qu'en d4 ? Hypothèse : la géométrie change peu avec la résolution, et un objet courbe a
  une couverture du reflet plus régulière d'une vue à l'autre qu'un objet à faces planes.
- Auteur et branche : xelema, avec un agent. `feat/mesures-par-point`.
- Résultats : en cours.

## Bibliographie

Références à vérifier avant usage. Cocher une fois lue, avec une ligne de résumé. Le premier rapport d'état de l'art
(`docs/etat-de-l-art/segmentation-materiaux-multi-eclairage.md`) donne les liens et le contexte de chacune.

À lire en premier (choix du rapport du 2026-12-11) :

- [ ] Lensch et al., *Image-based reconstruction of spatial appearance and geometric detail*, ACM TOG 2003.
  Lumitexels normalisés par la distance à la source, regroupés par split-recluster-fit en matériaux de base. Base
  transposable à MARTINE avec le maillage de vérité terrain.
- [ ] Hertzmann et Seitz, *Example-based photometric stereo*, PAMI 2005. Regroupement explicite qui sépare l'ombrage
  du matériau, et ses échecs sur les variations lisses d'albédo.
- [ ] Nayar et Bolle, *Reflectance based object recognition*, IJCV 1996. Rapport de réflectance entre points voisins,
  invariant à l'éclairage, utile comme terme de contraste d'une régularisation.
- [ ] Wang et al., *Material classification using BRDF slices*, CVPR 2009. Descripteur en harmoniques hémisphériques
  dans le repère local de la surface, la preuve que les lumières multiples aident à segmenter.
- [ ] Quéau et al., *LED-based photometric stereo: modeling, calibration and numerical solution*, JMIV 2018. Modèle
  d'atténuation et d'anisotropie des LED, à appliquer avant de comparer des profils.
- [ ] Schmitt et al., *On joint estimation of pose, geometry and svBRDF from a handheld scanner*, CVPR 2020. Regroupement
  différentiable avec choix du nombre de matériaux et régularisation de matériau. Code public.
- [ ] Zhong et al., *VQ-NeRF*, IEEE TVCG 2023. Matériaux discrets cohérents entre vues, nombre de matériaux choisi par
  abandon de codes.
- [ ] Bruneau, Brument et al., *Martine*, NeurIPS 2026. Calibration, pièges des LED, nature des masques de propriétés.

Sélection de matériaux apprise et segmentation 3D :

- [ ] Fischer et al., *SAMa: material-aware 3D selection and segmentation*, 3DV 2026. Similarité de matériau par SAM2
  affiné, remontée en 3D. Source d'inspiration et référence à battre.
- [ ] Sharma et al., *Materialistic: selecting similar materials in images*, SIGGRAPH 2023.
- [ ] Guerrero-Viu et al., *Fine-grained spatially varying material selection in images* (DuMaS), SIGGRAPH Asia 2025.
  Deux niveaux, texture et sous-texture.
- [ ] Park et al., *MAOAM: unified object and material selection with vision-language models*, préprint 2026.

Segmentation et regroupement par la réflectance sous éclairage variable :

- [ ] Goldman et al., *Shape and spatially-varying BRDFs from photometric stereo*, ICCV 2005.
  Quelques matériaux de base et des poids de mélange par pixel.
- [ ] Alldrin, Zickler, Kriegman, *Photometric stereo with non-parametric and spatially-varying reflectance*, CVPR 2008.
- [ ] Nam et al., *Practical SVBRDF acquisition of 3D objects with unstructured flash photography*, SIGGRAPH Asia 2018.
  Initialisation par k-means sur la couleur, exactement ce qu'on veut éviter.
- [ ] Chung et al., *Differentiable inverse rendering with interpretable basis BRDFs*, CVPR 2025. Nombre de bases adaptatif.

Reconnaissance de matériaux par classes (écartée, pour mémoire) :

- [ ] Bell et al., *Material recognition in the wild with the Materials in Context Database* (MINC), CVPR 2015.
- [ ] Upchurch et Niu, *A dense material segmentation dataset for indoor and outdoor scene parsing* (DMS), ECCV 2022.

Stéréophotométrie multi-vues et jeux de données :

- [ ] Li et al., *Multi-view photometric stereo: a robust solution and benchmark dataset for spatially varying isotropic
  materials* (DiLiGenT-MV), IEEE TIP 2020.
- [ ] Liu et al., *OpenIllumination*, NeurIPS 2023.
- [ ] Kuang et al., *Stanford-ORB*, NeurIPS 2023.
- [ ] Wang et al., *NeuS*, NeurIPS 2021.

Régularisation :

- [ ] Boykov, Veksler, Zabih, *Fast approximate energy minimization via graph cuts*, PAMI 2001.

Données de synthèse :

- [ ] Vecchio et Deschaintre, *MatSynth*, CVPR 2024. Matériaux PBR libres.
- [ ] Ma et al., *OpenSVBRDF*, SIGGRAPH Asia 2023. Matériaux mesurés sous LED proches.

Ajouts du second rapport (2026-12-11), liens et contexte dans `docs/etat-de-l-art/choix-de-la-methode.md` :

- [ ] Li, Chen et al., *Light of Normals: unified feature representation for universal photometric stereo*
  (LINO-UniPS), ICLR 2026. Attention dans l'image puis entre lumières, tête par pixels échantillonnés. Code
  d'entraînement et poids sous licence MIT. Point de départ du code.
- [ ] Tam, Ikehata et al., *GeoUniPS* et jeu PS-Perp, AAAI 2026. Attention sur l'axe lumière greffée sur un modèle
  de fondation gelé. Mesure l'effet d'un modèle de caméra mal reproduit à l'entraînement.
- [ ] Siméoni et al., *DINOv3*, 2025. Tronc proposé.
- [ ] Φeat, *Physically-grounded feature representation*, ECCV 2026. DINOv3 ré-entraîné par contraste entre
  matériaux. Recette à reprendre, poids non publiés.
- [ ] Ma et al., *OpenSVBRDF*, SIGGRAPH Asia 2023 (déjà cité plus bas pour ses données). À lire pour l'échange
  d'albédo qui sépare un code de couleur et un code de forme.
- [ ] Kang et al., *Learning efficient photometric feature transform for multi-view stereo*, ICCV 2021. Signature
  contrastive par point à partir de mesures sous éclairage, pour la stéréo. Ancêtre le plus proche de notre tête.
- [ ] Khawaja et al., regroupement non supervisé de profils RTI, CVCS 2024. Travail le plus proche en patrimoine.
- [ ] Lee et al., segmentation de matériaux multi-éclairage supervisée, IEEE Access 2021.
- [ ] Zickler et al., *Reflectance sharing*, PAMI 2006. Partager la réflectance entre points de normales différentes.
- [ ] Nielsen et al., *On optimal, minimal BRDF sampling for reflectance acquisition*, SIGGRAPH Asia 2015.
- [ ] Lichy et al., *Fast light-weight near-field photometric stereo*, CVPR 2022. Seule mesure du gain des cartes
  d'éclairage par pixel en champ proche.
- [ ] Bailoni et al., *GASP*, CVPR 2022. Partition de graphes signés, nombre de segments non fixé.
- [ ] Bieron et Peers, *An adaptive BRDF fitting metric*, CGF 2020. Distance entre BRDF pour définir « même matériau ».
- [ ] Eppel et al., *MatSeg*, 2024. Seule référence publique qui sort une signature dense à regrouper.
- [ ] Cao et Taketomi, *Neural multi-view self-calibrated photometric stereo without photometric stereo cues*
  (MVSCPS), ICCV 2025. Latent de réflectance par point en multi-vues multi-éclairages, référence à battre.

Ajouts de la version 2 de la proposition (2026-12-11). Lensch 2003, Schmitt 2020 et Chung 2025, déjà listés plus
haut, deviennent les précédents directs de la méthode principale et sont à lire en premier.

- [ ] Matusik et al., *A data-driven reflectance model* (MERL), SIGGRAPH 2003. Cent BRDF isotropes mesurées, dont
  des caoutchoucs, des plastiques et des tissus, pour entraîner et tester l'encodeur hors du modèle GGX, et pour le
  test de séparabilité (S15). Données sur Zenodo (https://zenodo.org/records/8101681), licence CC BY-SA 4.0,
  1,3 Go, vérifié le 2026-12-11. Téléchargement à accepter.
- [ ] Oren et Nayar, *Generalization of Lambert's reflectance model*, SIGGRAPH 1994. Diffus rugueux, plus proche
  des vrais mats que Lambert quand la lumière est près de la vue.

## Prochaines étapes

1. Valider la version 2 de la proposition (`docs/proposition-methode.md`) en groupe, puis avec les encadrants, avec
   les questions Q13 à Q17. Figer les critères de réussite. Reporter la décision dans `PROJET.md` (P6).
2. Fait le 2026-12-11 : calibration des LED et sphères de calibration téléchargées, exposition vérifiée (S13),
   données décrites dans `docs/martine.md`.
3. Fait (E007 et E008) : mesures par point sur `lego` et sur `rock`, chaîne vérifiée sur les deux, étape A sur
   `lego` (ce que le dôme permet de distinguer, S10), modèle mat amélioré. Code dans `matseg/`, description dans
   `docs/mesures-par-point.md`.
4. Figer la définition des points identifiables (Q18) avec les critères de réussite.
5. Étape B, sur processeur : ajustement physique sur des matériaux pièges simulés, à partir d'une table de mesures
   existante, avec un diffus rugueux par matériau et une normale par point (E008).
6. Étape C, sur le réel, dans l'ordre décidé le 2026-12-12 : les deux sphères de calibration, `moka_pot`, puis
   `plate`, `sneakers`, et `lego` en dernier (S12, Q12).
7. Étape A bis, sur processeur : cartes de relief fin sur `sneakers` (S14). Elle dit si la précision de P1 sur le
   tissu et le caoutchouc est tenable avec ces images.
8. Étape C bis, sur processeur, après téléchargement de MERL : séparabilité de vraies matières sous le dôme (S15).
9. Selon leur résultat : encodeur appris sur simulation (étape D, un jour-GPU), entraîné sur des dispositifs tirés
   au hasard (P8), après accord sur le calcul (Q17).
