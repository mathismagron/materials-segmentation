# Proposition de méthode (P6)

> Proposition du 2026-12-11, **à valider** par le groupe et les encadrants. Elle s'appuie sur le rapport
> `docs/etat-de-l-art/choix-de-la-methode.md`. Tant qu'elle n'est pas validée, `PROJET.md` garde P6 « à confirmer ».
> Rien n'a encore été mesuré par le groupe : les chiffres viennent de sources citées, et les choix de conception
> sont des suppositions à tester.

## En bref

- Un **gros modèle pré-entraîné** (DINOv3) lit chaque image prise sous une LED. Il reste gelé au départ.
- Des blocs neufs croisent les 30 images d'une vue par une **attention sur l'axe lumière**. Ils reçoivent des cartes
  calculées depuis le maillage et la calibration, qui disent, pour chaque pixel et chaque LED, quel endroit de la
  BRDF est mesuré.
- Un **décodeur par point** lit les mesures brutes du point sous chaque LED, dans le repère local de la surface, et
  sort une signature de matériau avec une confiance.
- L'indépendance à la couleur est **apprise** : chaque scène de synthèse est rendue sous plusieurs habillages de
  couleur. Même point sous une autre couleur, même signature. Même couleur et autre matériau, signatures éloignées.
- Les signatures sont fusionnées sur le maillage entre toutes les vues, puis regroupées une seule fois. Le nombre de
  matériaux sort d'un seuil appris sur la synthèse.
- Avant tout entraînement lourd, deux garde-fous : des méthodes simples sur la scène piège, et une étude de ce que le
  dôme permet de distinguer.

## Ce que l'état de l'art impose

Les sources et le détail sont dans le rapport. Six constats pèsent sur la conception.

1. **Une signature par pixel, sur une seule vue, ne suffit pas.** Un point qui n'est jamais vu en reflet reste ambigu
   entre mat et brillant ([Hertzmann et Seitz 2005](https://doi.org/10.1109/tpami.2005.158)). Retrouver une BRDF avec
   peu de mesures demande qu'une mesure tombe sur le pic spéculaire
   ([Nielsen et al. 2015](https://brdf.compute.dtu.dk/data/Nielsen2015OnOptimialMinimal.pdf)). Mettre en commun des
   points de normales différentes fait passer de 150 images à 5
   ([Zickler et al. 2006](https://cseweb.ucsd.edu/~ravir/papers/refshare/ReflectanceSharing_tpami2006.pdf)).
   - Dans MARTINE, le dôme de 85 cm de diamètre est fixé à la caméra
     ([article](https://arxiv.org/html/2611.11602v2)). Les LED restent donc groupées autour de l'axe de visée.
   - Estimation grossière, à mesurer : sur `lego`, la caméra est à environ 70 cm de l'origine (une pose lue dans
     `sfm.json`). Les LED s'écarteraient alors d'au plus 35 à 40° de l'axe de visée. Un reflet net ne serait visible
     que si la normale est à moins de 20° de la direction de vue, soit de l'ordre de 10 % des pixels d'une sphère.
   - Conséquence : le modèle doit partager l'information entre pixels voisins et entre vues, et dire quand il ne sait
     pas. Les 84 poses comptent plus que les 30 LED pour reconnaître la brillance.
2. **Diviser par l'intensité du pixel ne retire pas la couleur.** Le contraste entre le reflet et le diffus dépend de
   l'albédo : un vernis sur fond noir et le même vernis sur fond blanc donnent deux profils de formes différentes
   (inférence, non publiée). À l'inverse, le lobe spéculaire d'un diélectrique ne dépend pas de l'albédo. Mesuré en
   unités absolues, après correction de l'éclairement de chaque LED, il est déjà indépendant de la couleur. On garde
   donc les mesures en unités absolues et on laisse le réseau apprendre le reste.
3. **L'échange d'albédo est la recette publiée la plus proche.** OpenSVBRDF sépare un code d'albédo et un code de
   forme en échangeant les albédos de deux matériaux pendant l'entraînement
   ([Ma et al. 2023](https://svbrdf.github.io/publications/OpenSVBRDF/database.pdf)). Il échange aussi l'albédo
   spéculaire, ce qui sortirait la force du reflet de la signature. On n'échangera que la couleur diffuse.
4. **Les modèles de similarité de matériaux lisent une seule image et comptent la couleur.** Materialistic, SAMa,
   DuMaS, Φeat et MatSeg traitent deux couleurs d'un même matériau comme deux matériaux. Aucun ne prend plusieurs
   éclairages en entrée. Leurs encodeurs gelés passent bien du synthétique au réel (SAMa s'entraîne sur 500 vidéos).
5. **L'attention sur l'axe lumière existe, mais pour les normales.** LINO-UniPS
   ([arXiv 2506.18882](https://arxiv.org/abs/2506.18882)) et GeoUniPS
   ([arXiv 2511.13015](https://arxiv.org/abs/2511.13015)) alternent attention dans l'image et attention entre
   lumières. Personne ne s'en sert pour des signatures de matériau. Les références de MARTINE n'utilisent pas la
   calibration des LED (elles partent des normales de Uni MS-PS).
6. **DINOv3 est la base générale qui contient le plus d'information de matériau mesurée** parmi les modèles
   disponibles : 59,7 de mIoU en sélection de matériaux, contre 56,5 pour DINOv2 et 72,0 pour Φeat, qui est un DINOv3
   ré-entraîné dont les poids ne sont pas publiés ([Φeat, version 2](https://arxiv.org/html/2511.11270)). Sa licence
   autorise l'usage et la modification pour la recherche
   ([licence](https://github.com/facebookresearch/dinov3/blob/main/LICENSE.md), vérifiée le 2026-12-11).

## La méthode proposée

```text
pile d'une vue : 30 images HDR          maillage, caméras, LED calibrées
            |                                      |
            v                                      v
  tronc DINOv3 gelé, image par image     cartes par pixel et par LED :
            |                            coordonnées de BRDF, éclairement, ombre
            v                                      |
  blocs neufs : attention dans l'image   <---------+
  puis attention sur l'axe lumière                 |
            |                                      |
            v                                      v
  décodeur par point : un jeton par LED (mesure brute, coordonnées, contexte)
            |
            v
  signature z, confiance k, sorties auxiliaires        palier 1 : une vue
            |
            v
  fusion des vues sur le maillage, pondérée par k      palier 2 : la 3D
            |
            v
  regroupement unique, nombre de matériaux estimé, lissage léger
```

### 1. Entrées calculées, sans apprentissage

Pour chaque vue, on rend depuis le maillage la position 3D, la normale et le masque. Pour chaque pixel `p` et chaque
LED `k`, la calibration donne ensuite :

- l'éclairement incident `E_k(p)` : intensité de la LED, anisotropie d'émission, atténuation en 1/d²
- la visibilité de la LED depuis le point (ombre portée, par lancer de rayon sur le maillage)
- les **coordonnées de BRDF** de la mesure, dans le repère local de la surface : angle entre la normale et la
  bissectrice lumière-vue (c'est lui qui dit si l'on est dans le reflet), angle entre la lumière et la bissectrice,
  azimut, et les cosinus `n·l` et `n·v`
- la mesure corrigée `m_k(p) = (I_k(p) - I_noir(p)) / E_k(p)`, en unités absolues, compressée par un logarithme

On ne divise ni par `n·l` ni par l'intensité moyenne du pixel (constat 2). Les LED exclues par MARTINE, les pixels
saturés et les pixels à l'ombre sont marqués comme mesures manquantes.

Ce paramétrage de la BRDF par la bissectrice est courant pour ajuster une BRDF neuronale par scène. Je n'ai pas
trouvé de réseau qui le reçoit en cartes par pixel pour produire des signatures de matériau (non trouvé avec les
requêtes faites, ce n'est pas une preuve d'absence).

### 2. Encodeur de contexte par vue : le gros modèle pré-entraîné

- **Tronc** : DINOv3 ViT-L/16 (ViT-B/16 pour prototyper), appliqué à chaque image sous une LED, ramenée dans une
  plage proche de ses images d'entraînement (exposition commune à la pile, courbe de tons). Il est gelé au départ.
  Il apporte le contexte spatial, la texture fine (tissu, bois, métal brossé) et la robustesse aux images réelles.
- **Blocs neufs** : 4 à 6 blocs qui alternent une attention dans l'image et une attention sur l'axe lumière (les 30
  jetons d'un même endroit de l'image). Pas d'attention globale sur toutes les images à la fois, trop coûteuse :
  une image de 1 196 × 797 fait 3 750 jetons, donc 112 500 pour 30 LED.
- **Injection des cartes** : les cartes de la section 1 entrent à l'entrée des blocs neufs, par un petit encodeur
  convolutif initialisé à zéro et sommé aux jetons (recette de
  [MapAnything](https://arxiv.org/html/2509.13414)). Le tronc gelé tourne alors sans gradient, et ses sorties
  peuvent être calculées une fois pour toutes.
- **Entraînement sur des sous-ensembles** : 8 à 16 LED tirées au hasard et des recadrages de 512 pixels. Le modèle
  devient insensible au nombre de LED, ce qui règle aussi les LED 24 et 25 et les images noires de MARTINE.

Le code de LINO-UniPS (licence MIT, code d'entraînement publié, vérifié le 2026-12-11 sur son
[dépôt](https://github.com/houyuanchen111/LINO_UniPS)) sert de point de départ pour ces blocs et pour la tête de la
section 3.

### 3. Décodeur par point

C'est la tête par pixels échantillonnés de la stéréophotométrie universelle, détournée vers le matériau.

- Pour un pixel, un jeton par LED : mesure corrigée (3 canaux), drapeaux de mesure manquante, coordonnées de BRDF,
  et le contexte de l'encodeur échantillonné à cet endroit.
- Un petit transformeur (6 couches) sur ces 30 jetons, avec masquage des mesures manquantes, puis une mise en commun
  par attention.
- Sorties : une signature `z` de norme 1 (64 dimensions), une confiance `k` positive, et des sorties auxiliaires
  (rugosité, caractère métallique, force du reflet) qui obligent la signature à garder la physique.

Comme les jetons sont exprimés dans le repère local de la surface, le même décodeur ne dépend ni du nombre de LED ni
de la vue. La confiance sert à dire « ce pixel n'a pas vu de reflet, je ne sais pas ».

### 4. Fusion entre vues sur le maillage

- Pour chaque point du maillage, on récupère sa signature et sa confiance dans chaque vue où il est visible.
- Fusion de départ : moyenne des signatures pondérée par la confiance, la visibilité et l'angle de vue, puis
  renormalisation. Les sources indirectes favorisent la fusion de signatures plutôt que le vote d'étiquettes
  (rapport, section sur le passage en 3D).
- La perte d'entraînement s'applique à la signature fusionnée sur un nombre de vues tiré au hasard (de 1 à 8). La
  confiance s'apprend ainsi toute seule : une vue sans reflet apprend à peser peu. Le cas à une vue est le palier 1.
- Amélioration possible ensuite : remplacer la moyenne par un petit transformeur sur les jetons des vues.
- Points peu ou pas vus : diffusion des signatures sur le maillage, pondérée par la confiance.

### 5. Regroupement et nombre de matériaux

- Sur-segmentation des signatures en quelques centaines de prototypes (k-means).
- Probabilité que deux prototypes soient du même matériau, par une fonction logistique de leur similarité, calibrée
  une fois sur la synthèse de validation.
- Classification ascendante à lien moyen sur ces probabilités, arrêtée à 0,5. Le nombre de matériaux en sort sans
  être fixé. C'est la variante la plus robuste des partitions de graphes signés
  ([GASP, CVPR 2022](https://openaccess.thecvf.com/content/CVPR2022/papers/Bailoni_GASP_a_Generalized_Framework_for_Agglomerative_Clustering_of_Signed_Graphs_CVPR_2022_paper.pdf)),
  et elle tient en quelques lignes avec `scipy` (inférence, à vérifier sur nos données).
- Un matériau peut occuper plusieurs zones séparées : aucune contrainte de connexité. Lissage léger par coupe de
  graphe sur les pixels ou sur les faces du maillage.
- En 3D, le regroupement se fait une seule fois sur le maillage. Les cartes par vue s'obtiennent par projection.

### 6. Entraînement : données et pertes

**Jeu de synthèse factoriel.** La scène piège de l'encadrant devient la règle de tout le jeu.

- Chaque objet reçoit deux découpages indépendants de sa surface : un en matériaux (1 à 8 comportements) et un en
  couleurs. Chaque matériau porte donc plusieurs couleurs, et chaque couleur couvre plusieurs matériaux.
- Un comportement est tout ce qui n'est pas la couleur diffuse : rugosité, caractère métallique, force du reflet,
  relief fin. Il vient des cartes non colorées de MatSynth ou d'ambientCG, ou de paramètres tirés au hasard.
- La couleur est une couche à part : aplats, textures, motifs.
- Chaque scène est rendue sous 2 ou 3 **habillages de couleur** différents, tout le reste étant identique.
- Deux comportements d'un même objet sont tirés assez éloignés, selon une distance entre BRDF calculée à albédo gris
  sur les directions que le dôme peut produire (inspirée de
  [Bieron et Peers 2020](https://www.cs.wm.edu/~ppeers/publications/Bieron2020ABF/Bieron_CGF2020.pdf)).
- Dispositif de MARTINE reproduit : les 30 LED calibrées, la caméra, le bruit, 4 à 8 vues par objet. Un réseau de
  stéréophotométrie entraîné avec le mauvais modèle de caméra passe de 7,18° à 22,18° d'erreur à courte focale
  ([PS-Perp, AAAI 2026](https://doi.org/10.1609/aaai.v40i11.37887)) : la fidélité au dispositif compte.
- Perturbations : erreurs de calibration des LED, bruit multiplicatif, normales du maillage bruitées (lien avec Q10).

**Pertes.**

- Contrastive entre points d'un même objet, toutes vues et tous habillages confondus : même comportement rapproché,
  comportements différents éloignés. Les négatifs les plus utiles sont les zones de même couleur.
- Cohérence d'habillage : un même point de surface sous deux habillages doit donner la même signature.
- Régression auxiliaire des paramètres non colorés du générateur.
- Une perte d'invariance seule peut faire s'effondrer la représentation (alerte relevée dans le rapport). Les
  négatifs et les sorties auxiliaires sont là pour l'empêcher.

### 7. Ce qui serait nouveau

Formulation prudente, d'après la recherche de travaux proches du rapport.

- Une signature de matériau apprise, indépendante de l'albédo, à partir d'une pile sous LED calibrées en champ
  proche, qui donne une segmentation sans classes, cohérente sur le maillage.
- L'entraînement par habillages de couleur : positifs recolorés et négatifs de même couleur.
- Les cartes de coordonnées de BRDF comme conditionnement d'un encodeur multi-éclairage.
- La première évaluation chiffrée qui sépare « même couleur, matériaux différents » de « un matériau, plusieurs
  couleurs », avec l'écart mesuré entre synthèse et réel.

Ce qu'on ne peut pas revendiquer : premier usage de plusieurs éclairages pour les matériaux, première définition du
matériau sans albédo, première signature contrastive de matériau, première estimation du nombre de matériaux.
Travaux les plus proches à citer : [Khawaja et al. 2024](https://ceur-ws.org/Vol-3766/CVCS2024_8_Paper_Khawaja_etal.pdf)
(regroupement de profils sous dôme, sans apprentissage), [Kang et al. 2021](https://svbrdf.github.io/publications/ptmvs/project.html)
(signature contrastive par point, pour la stéréo), Φeat, OpenSVBRDF et
[MVSCPS](https://arxiv.org/abs/2507.23162).

## Options écartées

| Option | Raison |
|---|---|
| Affiner SAM 2 comme SAMa | Segmenteur à clic, licence de recherche non commerciale et révocable. Sa mémoire vidéo sert à relier les vues, ce que le maillage fait déjà exactement. Gardé comme référence à battre |
| Tête à requêtes (EoMT) qui sort directement les masques | Les identités ne sont pas stables d'une vue à l'autre. Gardée comme variante à comparer par vue |
| Petit réseau par point seul, sans modèle pré-entraîné | Pas de contexte spatial ni de texture, plus fragile sur le réel. Il devient une ablation : le décodeur seul |
| Partir des poids de LINO-UniPS plutôt que de DINOv3 | Pré-entraîné pour des normales insensibles au matériau, avec 3 à 6 images. Gardé comme initialisation à comparer |
| Cartes de rugosité d'un modèle externe en entrée | Exclu par le cadrage du 2026-12-11. Gardé comme référence à battre |
| HDBSCAN pour le regroupement | Sensible à ses réglages d'après plusieurs travaux de remontée en 3D. Gardé comme variante |

## Plan d'expériences

Chaque étape aura sa fiche dans `TRACKER.md` au moment d'être lancée. Les trois premières ne demandent ni rendu
massif ni entraînement.

| Étape | Question | Critère pour continuer |
|---|---|---|
| A. Ce que le dôme permet de distinguer | Avec la géométrie exacte et la calibration de MARTINE, quelle part de la surface voit un reflet, en 1 vue et en N vues ? Deux rugosités de même couleur sont-elles séparables selon le nombre de LED et de vues ? Simulation analytique, sur processeur | Donne le plafond du palier à une vue et le seuil de distance entre matériaux |
| B. Méthodes simples sur la scène piège | k-means en CIELAB, profil normalisé et mélange gaussien avec BIC, harmoniques d'ordre 2 dans le repère local, résidu après ajustement diffus. Par vue et en multi-vues | Fixe la barre. Si une méthode simple suffit partout, le réseau ne se justifie que sur les cas durs (albédo texturé, inter-réflexions, peu de vues, maillage approché) |
| C. Premier contact avec le réel | Les sphères de calibration de MARTINE, une mate et une brillante, à géométrie connue : les signatures simples les séparent-elles ? Combien d'objets de MARTINE ont plusieurs matériaux (Q12) ? | Valide la chaîne géométrie, calibration, correction sur de vraies images |
| D. Jeu de synthèse factoriel, première version | Environ 2 000 objets. Temps de rendu sur L40S (Q5), taille sur disque | Jeu rendu et vérifié sur la scène piège |
| E. Tenue en mémoire | Combien de LED et quelle résolution tiennent sur une L40S, à l'entraînement et à l'inférence ? | Fixe la taille du tronc et des recadrages |
| F. Modèle par vue et ablations | Tronc gelé, affiné ou absent. DINOv3, LINO-UniPS ou poids aléatoires. Avec ou sans cartes de BRDF. Avec ou sans habillages de couleur. Nombre de LED | Bat les méthodes de B et les modèles publiés sur les deux cas pièges |
| G. Regroupement | Seuil appris contre HDBSCAN, silhouette et tête à requêtes. Erreur sur le nombre de matériaux | Nombre de matériaux juste à 1 près sur la validation |
| H. Fusion sur le maillage | Moyenne pondérée contre fusion apprise. Gain selon le nombre de vues | Le multi-vues bat nettement la vue seule sur les zones sans reflet |
| I. MARTINE | Cartes sur tous les objets, chiffres sur quelques objets annotés à la main, écart synthèse-réel | Segmentation cohérente à l'œil, chiffres au-dessus des références |

## Références à battre

Protocole commun : mêmes vues, même remontée sur le maillage pour toutes, seuil fixe, deux vérités terrain (matériau
sans albédo, et matériau avec la couleur) pour séparer l'effet de la définition de l'effet du modèle.

| Famille | Méthodes | Entrée |
|---|---|---|
| Couleur | k-means en CIELAB | image moyenne des LED |
| Profils écrits à la main | profil normalisé, harmoniques dans le repère local, résidu après ajustement diffus | pile corrigée |
| Similarité de matériaux | Materialistic, DuMaS, SAMa, MatSeg, DINOv3 avec k-means | image moyenne, puis variante LED par LED moyennée |
| Cartes de réflectance prédites | rugosité et caractère métallique de LINO-UniPS ou de SDM-UniPS, puis regroupement | pile |
| Rendu inverse par scène | MVSCPS, bases de BRDF (Chung 2025), VQ-NeRF, si reproductibles | toutes les vues |
| Ablation interne | auto-encodeur de profils sans perte contrastive | pile corrigée |

## Coûts estimés

Tout est à mesurer (étapes D et E).

- **Rendu** : les *light groups* de Cycles donnent les 30 images d'une pose en un seul rendu
  (`docs/generation-blender.md`). E006 mesurait 25 s par pose sur le PC, en 512 pixels, 1 024 échantillons et
  16 LED, avec 4,6 % de bruit par LED. Avec 30 LED, il faut plus d'échantillons pour le même bruit. En supposant
  50 s par pose sur une L40S, 2 000 objets × 6 vues × 2 habillages font environ 330 heures de GPU, soit une nuit sur
  50 L40S, et dix fois plus pour 20 000 objets. Le rapport, qui compte par image et non par pose, craint un rendu
  plus coûteux que l'entraînement. La mesure sur L40S tranchera (Q5).
- **Stockage** : c'est la vraie limite. Une pose de 30 images en 512 pixels pèse de l'ordre de 25 Mo compressée.
  80 000 poses font environ 2 To, sur les 5 Tio du scratch. Le jeu complet ne sera pas rendu en 1 196 × 797.
- **Entraînement**, d'après des travaux comparables : environ 6 jours de H100 pour LINO-UniPS, environ 67 jours de
  A100 pour Φeat. Ordre de grandeur pour tout le plan : 50 à 300 jours de L40S, ablations comprises. Le cluster le
  permet.

## Risques

- **Une méthode simple fait aussi bien.** L'étape B passe avant tout entraînement pour le savoir tôt.
- **Écart entre synthèse et réel.** Tronc gelé, dispositif reproduit fidèlement, perturbations de calibration, et
  test précoce sur les sphères de calibration (étape C).
- **Plafond du palier à une vue.** Sans reflet visible, deux matériaux de même couleur peuvent être
  indistinguables dans une vue. La confiance le dira, la 3D le résoudra. L'étape A le chiffre.
- **Géométrie imparfaite.** L'alignement des images de MARTINE sur le maillage a un résidu moyen de 1,22 pixel en
  pleine résolution (source MARTINE). Les normales bruitées déplacent les coordonnées de BRDF.
- **Transparents et translucides.** Hors du modèle de surface, comme prévu par P5.
- **Concurrence.** Les auteurs de Φeat citent la séparation de l'albédo comme suite de leur travail.
- **Dérive du périmètre.** La fusion apprise et l'affinage complet du tronc sont des options, pas le socle.

## À trancher avant de valider

1. L'architecture d'ensemble : tronc DINOv3 gelé, blocs sur l'axe lumière, décodeur par point, habillages de couleur.
2. Un tronc pré-entraîné est-il compatible avec « pas de cartes de réflectance estimées au préalable » ? Les poids
   servent d'initialisation, aucune carte externe n'entre dans la méthode. La question se pose surtout pour
   LINO-UniPS, entraîné à prédire des normales et des cartes de matériau.
3. Deux métaux de couleurs différentes et de même rugosité (or et acier polis) : un seul matériau ? P1 dit oui.
4. À partir de quel écart de brillance deux zones sont-elles deux matériaux ? La méthode a besoin d'un seuil.
5. Un même matériau dont la rugosité varie dans l'espace (veines du bois, rouille partielle) : un ou plusieurs ?
6. Le palier à une vue aura des zones « je ne sais pas ». Est-ce acceptable comme sortie ?
7. Échéance (Q6) : elle fixe si l'on s'arrête à la fusion par moyenne ou si l'on va jusqu'à la fusion apprise.
