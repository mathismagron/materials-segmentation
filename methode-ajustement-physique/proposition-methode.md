# Proposition de méthode (P6)

> Version 2 du 2026-12-11, **à valider** par le groupe et les encadrants. Elle remplace la version 1 du même jour
> (tronc DINOv3 gelé et attention sur l'axe lumière), abandonnée après une relecture critique. Elle s'appuie sur le
> rapport `choix-de-la-methode.md`. Tant qu'elle n'est pas validée, le tableau « Méthodes » de `PROJET.md` la
> donne comme non validée. Rien n'a encore été mesuré par le groupe, sauf mention contraire : les chiffres viennent de
> sources citées, et les choix de conception sont des suppositions à tester.

## En bref

- **On décide sur toutes les mesures d'un point à la fois.** Sur `lego`, un point de la surface est vu dans 39 poses
  en médiane (compte de visibilité fourni par MARTINE, lu le 2026-12-11). Sous 30 LED, cela fait environ
  1 200 mesures par point. C'est là qu'est l'information sur la brillance, pas dans une image.
- **Méthode principale : un ajustement physique par objet.** Quelques lobes de reflet partagés par tout l'objet, et
  une couleur diffuse libre par point, éliminée par le calcul. C'est un choix de conception de la méthode et non
  une exigence du projet : depuis le 2026-12-15, le socle (P1) autorise l'albédo à toute étape, y compris la
  décision. Aucun entraînement, donc aucun écart entre synthèse et réel.
- **Le relief fin en plus des reflets.** Un tissu et un caoutchouc de même couleur sont deux matériaux (précision
  de P1 du 2026-12-11), et aucun des deux ne brille. On ajoute donc à chaque point une description de son relief
  fin, lue sur un petit voisinage, elle aussi indépendante de la couleur.
- **Part apprise : un encodeur par point**, sans modèle d'image. Il lit l'ensemble des mesures d'un point et propose
  son matériau avec une incertitude. Il est entraîné uniquement sur des mesures simulées avec la vraie géométrie du
  dôme, sans rendu Blender. Il initialise l'ajustement physique et lui est comparé.
- **Le nombre de matériaux** sort d'un test statistique contre le bruit mesuré, avec un écart minimal entre
  matériaux qui est un réglage explicite.
- **Une sortie par point** : un matériau, toujours (Q16, décision du 2026-12-12). Un point sans mesure dans le
  reflet prend l'étiquette de ses voisins. Une carte de confiance à part peut signaler les points faibles, sans
  remplacer l'étiquette. Un point transparent ou translucide est étiqueté comme les autres.
- **Sur une seule vue**, on met en commun les pixels d'une même région. C'est le seul endroit où un modèle
  pré-entraîné (SAM 2) a un rôle défendable.
- **Calcul** : environ 5 jours-GPU en tout, dont la moitié en réserve et en ablations. Les étapes A à C bis
  tournent sur processeur.

## Pourquoi la version 1 est abandonnée

La relecture critique complète est gardée hors dépôt. Ses points principaux, partagés par l'auteur :

- **Le gros modèle d'image n'apportait presque rien.** Sous un dôme fixé à la caméra, les 30 images d'une vue ont le
  même contenu. Sur `lego`, l'objet ne couvre que 4,9 % de l'image en d8, soit environ 180 jetons de 16 pixels
  (mesuré le 2026-12-11). Les reflets sont plus fins qu'un jeton, et ces features portent la couleur.
- **Les vues étaient fusionnées après la décision.** Moyenner des signatures par vue perd de l'information.
- **Le nombre de matériaux dépendait du jeu de synthèse.** Un seuil réglé sur des matériaux tirés au hasard n'a pas
  de sens connu sur des objets réels.
- **Il manquait la référence la plus forte**, l'ajustement physique, qui devient ici la méthode principale.

## Ce que l'état de l'art impose

Les sources et le détail sont dans le rapport.

1. **La brillance ne se lit que si une mesure tombe dans le reflet.** Un point jamais vu en reflet reste ambigu
   entre mat et brillant ([Hertzmann et Seitz 2005](https://doi.org/10.1109/tpami.2005.158)). Mettre en commun des
   points de normales différentes fait passer de 150 images à 5
   ([Zickler et al. 2006](https://cseweb.ucsd.edu/~ravir/papers/refshare/ReflectanceSharing_tpami2006.pdf)).
2. **Le dôme de MARTINE est fixé à la caméra** ([article](https://arxiv.org/html/2611.11602v2)). Les LED restent
   groupées autour de l'axe de visée. Mesuré le 2026-12-11 sur la calibration des LED, pour un objet à 700 mm (la
   caméra de `lego` est à 695 mm en médiane) :
   - trois anneaux de 10 LED, à environ 18°, 32° et 44° de l'axe de visée. Aucune LED n'est à moins de 17°
   - dans une vue, un reflet net n'est donc visible que si la normale est proche de l'une des 30 bissectrices, à 9°,
     16° ou 22° de la direction de vue. Au plus 15 % des pixels d'une sphère sont dans ce cas, et une surface qui
     fait face à la caméra n'en fait pas partie. Les 84 poses comptent donc plus que les 30 LED
   - l'angle entre la lumière et la vue ne dépasse pas 52° (mesuré sur `lego`, E007 : 48° au centile 95, et 45° pour
     un point au centre). Les effets en incidence rasante ne sont jamais mesurés : l'indice de réfraction, les
     vernis et l'anisotropie seront mal identifiés
   - les ombres portées ne sont pas négligeables : 8,6 % des mesures sur `lego` et 3,8 % sur `rock` (E007, E008).
     Le maillage les prédit bien. Une première rédaction les disait surtout cachées à la caméra, à tort
3. **L'indépendance à la couleur a une limite physique.** Le lobe d'un diélectrique ne dépend pas de sa couleur, mais
   sa visibilité, si. Pour un plastique rugueux (GGX, α = 0,5), le reflet au pic vaut environ 5 % du diffus d'une
   surface blanche et autant que le diffus d'une surface noire. À α = 0,1, il dépasse le diffus blanc (calcul
   simple, à confirmer à l'étape A). Conséquences :
   - toute décision doit porter une incertitude
   - deux matériaux mats ne se séparent pas par leurs reflets. Il reste la forme de leur diffus et leur relief fin
     (section 4). Deux surfaces lisses et mates que seule la couleur distingue font un seul matériau, par P1
   - diviser le profil d'un pixel par son intensité moyenne ne retire pas la couleur
4. **Ce qui se mesure sans échelle absolue** : la forme du lobe (la rugosité) et la couleur du reflet. Un reflet de
   la couleur de la LED signale un diélectrique, un reflet de la couleur de la surface signale un métal. Les
   intensités des LED sont calibrées à une échelle commune arbitraire près (README de la calibration). L'exposition
   est la même pour les 2 520 images de `lego` et pour celles de `sneakers` (ouverture, sensibilité et temps de pose
   lus dans `sfm.json` le 2026-12-11). La force du reflet est donc comparable entre points d'un même objet.
5. **Les méthodes à matériaux de base existent, sans jamais être mesurées en segmentation.** Lensch 2003 regroupe
   des mesures par point avec un nombre de matériaux donné par l'utilisateur. Nam 2018 et Chung 2025 initialisent
   par la couleur. Schmitt 2020 choisit au plus 3 bases. Aucune ne publie de chiffre de segmentation (premier
   rapport).
6. **Les modèles appris de similarité de matériaux lisent une image et comptent la couleur** (Materialistic, SAMa,
   DuMaS, Φeat, MatSeg). Aucun ne prend plusieurs éclairages en entrée.
7. **Les vrais mats ne sont pas lambertiens**, surtout quand la lumière est proche de la vue, ce qui est le cas du
   dôme. Dans Blender 4.2, le diffus du Principled BSDF est lambertien. Sa rugosité n'arrive qu'en 4.3
   ([notes de version](https://developer.blender.org/docs/release_notes/4.3/cycles/), vérifié). Un modèle qui ne
   connaît que Lambert prendra l'écart d'un vrai mat pour un reflet.

## La méthode proposée

```text
images : 84 poses × 30 LED          maillage, caméras, LED calibrées
              \                          /
               v                        v
      mesures par point de surface, toutes vues confondues
      (valeur corrigée, coordonnées de BRDF, ombre, saturation)
               |                                |
               v                                v
   encodeur appris par point            ajustement physique par objet
   entraîné sur simulation      --->    lobes partagés, couleur éliminée,
   propose lobes et incertitude         lissage sur le maillage,
                                        fusion et scission de lobes
                                                |
                                                v
      étiquette par point du maillage (toujours un matériau, Q16),
      nombre de matériaux, puis cartes par vue par projection
```

### 1. Mesures par point

Le maillage est ramené à 200 000 ou 300 000 points, soit à peu près l'empreinte d'un pixel en d8. Pour chaque point,
on rassemble ses mesures dans toutes les vues où il est visible. Pour une vue et une LED `k` :

- la valeur corrigée `m = (I - I_noir) / E_k`, où `E_k` est l'éclairement de la LED au point : intensité, anisotropie
  d'émission, atténuation en 1/d²
- les **coordonnées de BRDF** de la mesure dans le repère local de la surface : angle entre la normale et la
  bissectrice lumière-vue (c'est lui qui dit si l'on est dans le reflet), angle entre la lumière et la bissectrice,
  et les cosinus `n·l` et `n·v`
- des drapeaux : ombre portée (lancer de rayon sur le maillage), saturation, LED exclue par MARTINE

La normale est moyennée sur l'empreinte du pixel, pour les arêtes vives et les petits reliefs. Le bruit est mesuré
sur les images noires de chaque pose. C'est le socle commun de tout le reste, et le premier code à écrire.

Mesuré depuis (E007, E008) : ce socle existe dans `matseg/`, et sa chaîne est vérifiée sur `lego` et sur `rock`. Sur
`rock`, galet mat d'une seule matière, le modèle de Lambert avec la normale du maillage laisse un écart médian de
0,136. Un diffus rugueux et une normale recalculée par point à partir des images, hors reflet, le ramènent à 0,071,
pour un plancher de 0,060. L'ajustement de la section 2 doit donc prévoir un diffus rugueux par matériau et une
normale par point. Une normale libre peut aussi absorber un reflet décalé : à surveiller.

### 2. Ajustement physique par objet

Chaque matériau `j` de l'objet a quelques paramètres partagés : la forme de son diffus (de Lambert à un diffus
rugueux de type Oren-Nayar), la rugosité de son reflet (GGX), la force de son reflet, et son caractère métallique.
Chaque point a en propre sa couleur diffuse. Pour un métal, la teinte du reflet fait partie du matériau et n'est
pas libre par point : deux métaux de couleurs différentes sont deux matériaux (Q14, tranchée le 2026-12-12).

- **La couleur est éliminée, pas apprise.** Pour un point et un matériau candidat, le modèle est linéaire en la
  couleur du point. La meilleure couleur se calcule donc directement, par moindres carrés, et le coût d'affecter le
  point à ce matériau est le résidu qui reste. Un plastique noir et le même plastique blanc ont le même résidu pour
  le même lobe : la couleur ne peut pas peser sur la décision, par construction.
- **Boucle d'ajustement**, dans l'esprit de Lensch 2003 :
  1. affecter chaque point au matériau de plus petit résidu
  2. lisser les étiquettes par une coupe de graphe sur le maillage, sans imposer qu'un matériau soit d'un seul
     tenant
  3. réajuster les paramètres de chaque matériau sur ses points
  4. fusionner deux matériaux que les mesures ne distinguent pas, scinder un matériau dont le résidu reste trop
     fort
- **Nombre de matériaux.** La fusion et la scission se décident par un test de vraisemblance contre le bruit
  mesuré. Avec des centaines de millions de mesures, un critère statistique seul découpe trop dès que le modèle est
  imparfait. Il faut donc aussi un écart minimal entre deux matériaux, exprimé comme une distance entre BRDF. C'est
  un réglage explicite et physique, à fixer avec les encadrants (Q15), et les résultats seront donnés en fonction
  de lui.
- **Point sans mesure dans le reflet.** Il a le même résidu pour un mat et pour un brillant. Il prend l'étiquette
  de ses voisins, et une carte de confiance à part le signale (Q16, décision du 2026-12-12). Remplace la sortie
  « incertain » de la version du 2026-12-11.
- **Point hors modèle.** Un point dont le résidu reste énorme et change d'une vue à l'autre n'est pas une surface
  opaque. Il reçoit quand même un matériau, et la carte de confiance le signale. Les masques « transparent » de
  MARTINE permettent de mesurer ce détecteur sans rien annoter.
- **Coût.** Quelques minutes de GPU par objet, et un prototype sur processeur à résolution réduite.

### 3. Encodeur appris par point

- **Entrée** : l'ensemble des mesures d'un point, sur toutes ses vues, chacune avec ses coordonnées de BRDF et ses
  drapeaux. Le nombre de mesures est libre.
- **Modèle** : un petit transformeur sur cet ensemble, avec masquage des mesures manquantes. Pas de modèle d'image.
- **Sortie** : une signature et son incertitude. Deux signatures sont entraînées à être distantes comme leurs BRDF
  le sont, couleur mise à part. L'écart minimal entre matériaux garde ainsi la même unité que dans l'ajustement
  physique.
- **Entraînement, uniquement sur simulation, sans Blender** :
  - des dispositifs tirés au hasard à chaque exemple : nombre et position des lumières, proches ou lointaines,
    nombre de vues, distance de la caméra. Le dôme de MARTINE n'est qu'un tirage parmi d'autres. L'encodeur ne
    doit dépendre d'aucune disposition (P8). Correction du 2026-12-11 : une première rédaction l'entraînait sur
    la seule géométrie de MARTINE
  - des points et des normales pris sur de vrais maillages, avec ombres par lancer de rayon
  - plusieurs familles de BRDF : GGX avec diffus de Lambert, GGX avec diffus rugueux, couche de vernis, et BRDF
    mesurées (MERL) si leur téléchargement est accepté
  - échange de la couleur diffuse entre deux tirages d'un même matériau, avec les extrêmes (noir, blanc, couleurs
    saturées) sur-représentés. Pour les métaux, pas d'échange de la teinte du reflet : Q14 est tranchée (2026-12-12),
    deux métaux de couleurs différentes sont deux matériaux, la teinte du reflet reste donc dans l'identité
  - bruit mesuré sur MARTINE, erreurs de calibration des LED, normales perturbées
- **Rôle** :
  - initialiser l'ajustement physique, plus vite et plus sûrement que des ajustements indépendants par point
  - servir de méthode à part entière, comparée à l'ajustement physique
  - gagner là où le modèle physique est faux. Un encodeur qui a vu plusieurs familles de BRDF peut reconnaître deux
    points du même matériau même quand ce matériau n'est pas un GGX. C'est le test qui dira si l'apprentissage
    apporte quelque chose : entraîner sur certaines familles, tester sur d'autres

**Test préalable, avant tout entraînement : deux vraies matières sont-elles séparables sous ce dôme ?**

Un réseau ne trouve que ce qui est dans les mesures. Avant de l'entraîner, on vérifie que l'information existe.

- La base MERL contient 100 BRDF mesurées sur de vraies matières, dont 5 caoutchoucs et latex, une quinzaine de
  plastiques et 13 tissus ([Zenodo](https://zenodo.org/records/8101681), licence CC BY-SA 4.0, 1,3 Go, vérifié le
  2026-12-11).
- On simule les mesures de chacune sous la géométrie exacte du dôme (vraies poses, vraies LED, vraies normales),
  avec le bruit mesuré, puis on élimine la couleur comme le fait la méthode.
- On regarde si les mesures de deux matières se recouvrent : un caoutchouc contre un plastique mat, deux
  plastiques entre eux, un tissu contre un caoutchouc.
- Si elles se recouvrent, aucun réseau ne les séparera avec ces images, et il faut le dire. Si elles se séparent,
  on sait quels couples l'encodeur peut viser et avec quelle marge.
- Sous le dôme, la lumière est entre 17° et 52° de la vue : loin des incidences rasantes, où les mesures de MERL
  sont réputées peu fiables (de mémoire, à vérifier avant de s'y fier).
- Limite : MERL décrit des surfaces lisses, sans relief fin. Ce test ne dit rien de la section 4.

### 4. Relief fin

Ajout du 2026-12-11, après la précision de P1 : un tissu et un caoutchouc de même couleur sont deux matériaux. Les
sections 2 et 3 décident point par point, avec une normale lissée. Elles ne voient pas la trame d'un tissu.

- **Principe.** Un relief fin fait de petits ombrages qui changent quand la LED change. Un motif imprimé ne change
  pas : c'est de la couleur. Les 30 LED permettent de séparer les deux.
- **Mesure, par vue, en d4** (un pixel couvre environ 0,25 mm) : une normale par pixel, par stéréophotométrie
  calibrée sur les 30 LED, en écartant les mesures à l'ombre, saturées ou dans un reflet. La couleur part dans
  l'albédo estimé, le relief part dans la normale.
- **Relief fin** = écart entre cette normale et la normale lisse du maillage. Les formes plus grosses, comme les
  picots de `lego`, sont déjà dans le maillage et disparaissent dans la différence.
- **Description par point** : sur un voisinage de quelques millimètres, l'amplitude de cet écart, sa direction
  privilégiée (trame tissée, métal brossé) et sa finesse, à deux ou trois échelles. Moyenne sur les vues.
- **Usage.** La signature d'un point réunit ses paramètres de reflet et cette description. L'ajustement physique,
  l'encodeur appris et le test de fusion et de scission utilisent les deux. Deux mats de même reflet et de reliefs
  différents sont séparés.
- **Coût.** Des moindres carrés par pixel, sur processeur. La chaîne de mesure est celle de la section 1.

Limites, à garder en tête :

- un relief plus fin qu'un pixel est invisible ici. Il ne se voit plus que par la forme du diffus
- deux matières lisses de même finition, par exemple un plastique mat et un caoutchouc mat, restent inséparables.
  Rien dans les images ne les distingue
- la frontière entre deux reliefs est moins nette qu'entre deux reflets, puisqu'on regarde un voisinage
- les coutures, les bords et les plis créent du relief qui n'est pas de la matière

Précédents à lire et à citer, de mémoire et à vérifier : les textons 3D de Leung et Malik (IJCV 2001) et la
classification de textures par stéréophotométrie de McGunnigle et Chantler.

### 5. Palier à une vue : mise en commun par régions

Avec une seule vue, un pixel n'a que 30 mesures, rarement dans le reflet. On regroupe donc les pixels en régions,
dont les normales variées couvrent mieux le lobe, puis on applique le même ajustement, région par région.

- Régions par une sur-segmentation de la pile des 30 images, ou par les masques de SAM 2 sur plusieurs images LED.
- Une région ne décide jamais seule. Deux régions de couleurs différentes sont fusionnées si les mesures ne les
  distinguent pas. Une région dont le résidu reste trop fort est scindée.
- Les chiffres seront donnés à part pour les pixels « identifiables » (au moins une mesure dans le reflet), définis
  à l'étape A.

### 6. Ce qui serait nouveau

Formulation prudente. Chaque brique a un précédent, à citer.

- Une segmentation par matériau où **la couleur est éliminée par le calcul** dans un ajustement à lobes partagés, en
  champ proche calibré, sur toutes les vues d'un maillage connu, avec un nombre de matériaux choisi contre le bruit
  mesuré. Précédents : Lensch 2003, Schmitt 2020, Chung 2025.
- Un **encodeur par point, probabiliste et indépendant de la couleur**, entraîné sur une simulation exacte du
  dispositif avec plusieurs familles de BRDF, et évalué sur des familles jamais vues. Précédents :
  [Kang et al. 2021](https://svbrdf.github.io/publications/ptmvs/project.html),
  [OpenSVBRDF](https://svbrdf.github.io/publications/OpenSVBRDF/database.pdf).
- **L'hybride** : l'encodeur propose, l'ajustement physique vérifie sur l'objet réel.
- **Reflet et relief fin réunis dans une même signature**, tous deux sans la couleur. Le relief seul n'est pas
  nouveau (textons 3D, textures par stéréophotométrie). Sa combinaison avec des lobes partagés n'a pas été trouvée,
  et n'a pas encore été cherchée de façon ciblée.
- **Le protocole d'évaluation**, sans doute la contribution la plus solide : deux vérités terrain (avec et sans
  couleur), chiffres séparés pour les points identifiables, erreur sur le nombre de matériaux en fonction de l'écart
  minimal, et l'indépendance à la couleur montrée sur un objet réel.

Ces affirmations reposent sur une recherche qui n'a rien trouvé d'équivalent, ce qui ne prouve pas l'absence. La
nouveauté de l'ajustement physique seul est modeste. Travail le plus proche en esprit :
[Khawaja et al. 2024](https://ceur-ws.org/Vol-3766/CVCS2024_8_Paper_Khawaja_etal.pdf).

## Place d'un modèle pré-entraîné

Le groupe voulait partir d'un gros modèle bien entraîné. L'analyse conclut que ce n'est pas là qu'est le signal.

- **Rôle gardé** : SAM 2 (licence Apache 2.0) pour proposer des régions au palier à une vue, à comparer à une
  sur-segmentation simple.
- **Comme référence à battre** : les cartes de matériau prédites par LINO-UniPS, regroupées.
- **Plus tard, si l'encodeur appris fait ses preuves** : lui donner un contexte spatial, sur l'image somme des LED
  plutôt que sur 30 images presque identiques.
- **Piste ouverte par le relief fin** : un modèle d'image pré-entraîné décrit bien les textures. Appliqué à la carte
  de relief plutôt qu'à la photo, il ne verrait pas la couleur. À comparer à la description écrite à la main de la
  section 4, si le calcul le permet. Rien ne dit qu'un modèle entraîné sur des photos lise bien une telle carte.

## Options écartées

| Option | Raison |
|---|---|
| Version 1 : tronc DINOv3 gelé, attention sur l'axe lumière, fusion des signatures par vue | Voir « Pourquoi la version 1 est abandonnée » |
| Affiner SAM 2 comme SAMa | Segmenteur à clic sur une image, la couleur y compte. Gardé comme référence à battre |
| Ré-entraîner LINO-UniPS avec une tête de matériau | Environ 6 jours de H100, hors budget. Gardé comme référence par ses cartes prédites |
| Entraîner sur un grand jeu de rendus Blender | Coûteux, et le générateur ne sait pas faire les vrais mats. Blender ne sert plus qu'à valider |
| Seuil de regroupement calibré sur la synthèse | Le nombre de matériaux dépendrait du générateur. Remplacé par un test contre le bruit et un écart minimal explicite |
| Cartes de rugosité d'un modèle externe en entrée | Exclu par le cadrage du 2026-12-11 |

## Critères de réussite proposés

À discuter, puis à figer dans `TRACKER.md` avant l'étape B. Sans critère écrit à l'avance, tout résultat paraît
encourageant.

| Palier | Réussite | Échec |
|---|---|---|
| Synthèse piège, une vue | Sur les pixels identifiables : ARI d'au moins 0,7, nombre de matériaux juste à 1 près dans 70 % des scènes. Le k-means sur la couleur doit rester sous 0,2, sinon la scène n'est pas un piège | ARI sous 0,5 dès que le diffus n'est plus lambertien |
| Synthèse, toutes les vues, sur le maillage | mIoU pondéré par l'aire d'au moins 0,85, ARI d'au moins 0,8, nombre de matériaux exact dans 60 % des objets, sur des familles de BRDF absentes de l'entraînement | L'encodeur appris fait moins bien que l'ajustement physique partout |
| MARTINE | Sur 5 objets annotés par deux personnes : mIoU d'au moins 0,65. Sur `rock`, d'une seule matière : un seul groupe. Sur `moka_pot` : le métal du corps et le plastique de la poignée dans deux groupes. Sur `lego` : au moins 85 % de l'aire opaque dans un seul groupe, toutes couleurs confondues. Ce test ne prouve rien seul, une méthode qui ne sépare rien le réussit aussi. Sur `sneakers` : le tissu et le caoutchouc, blancs tous les deux, dans deux groupes. Sur les objets qui ont les deux masques : aucun groupe ne mélange les zones « lambertien » et « spéculaire » de MARTINE (pureté d'au moins 0,9) | Le groupe dominant de `lego` suit les couleurs |

## Plan d'expériences

Chaque étape aura sa fiche dans `TRACKER.md` au moment d'être lancée, avec ses heures de GPU. Les étapes A à C
tournent sur processeur et demandent deux à trois jours de travail. Elles disent si la suite vaut la peine.

| Étape | Question | Critère pour continuer |
|---|---|---|
| A. Ce que le dôme permet de distinguer | Avec la calibration des LED et le maillage de `lego` : quelle part de la surface a une mesure dans le reflet, en 1 vue et en N vues ? Deux rugosités sont-elles séparables, selon la couleur et avec le bruit mesuré ? | Définit les points identifiables et donne un ordre de grandeur à l'écart minimal (S10) |
| A bis. Relief fin | Cartes de relief sur `sneakers` et `lego`, en d4. Le tissu et le caoutchouc de `sneakers` ont-ils des reliefs distincts ? Un motif de couleur reste-t-il hors de la carte ? Le maillage scanné contient-il déjà ce relief ? | Les matières mates de `sneakers` se distinguent sur la carte. Sinon, P1 demande plus que ce que les images donnent, et il faut le dire aux encadrants |
| B. Ajustement physique en simulation | Sur le vrai maillage de `lego`, avec les vraies poses et les vraies LED, on plante des matériaux pièges : même couleur et deux rugosités, noir brillant contre métal gris, même plastique en blanc et en noir. Deux modèles de génération, dont un diffus rugueux | ARI d'au moins 0,9 et bon nombre de matériaux en multi-vues |
| C. Ajustement physique sur le réel | Dans l'ordre décidé le 2026-12-12. Sphères de calibration mate et brillante : sont-elles séparées, et que reste-t-il du résidu sur la sphère mate ? `moka_pot` : le corps en métal et la poignée en plastique noir sont-ils séparés ? Puis `plate` et `sneakers`. `lego` en dernier, comme cas difficile : ses briques opaques de toutes couleurs tombent-elles dans un groupe, ses pièces transparentes se détachent-elles ? Combien d'objets ont plusieurs matériaux (Q12) ? | Si B réussit et C échoue, le problème est le modèle de réflectance réel ou l'échelle des mesures. Le comprendre sur les sphères avant tout apprentissage |
| C bis. Séparabilité de vraies matières | Avec les BRDF mesurées de MERL sous la géométrie du dôme et le bruit réel : un caoutchouc et un plastique mats se distinguent-ils, une fois la couleur éliminée ? Sur processeur | Dit quels couples de matières l'encodeur peut viser. Si rien ne se sépare au-delà de ce que l'ajustement physique voit déjà, l'étape D perd son intérêt |
| D. Encodeur appris sur simulation | Fait-il mieux que l'ajustement de B, sur une vue, sur toutes les vues, et sur des familles de BRDF jamais vues ? | Il reste une contribution s'il gagne sur la vue seule ou sous désaccord de modèle. Sinon il ne sert que d'initialisation |
| E. Hybride et ablations | Encodeur puis ajustement physique. Sans échange de couleur. Avec moins de familles de BRDF. Selon le nombre de vues | L'hybride fait au moins aussi bien que chaque partie seule |
| F. Palier à une vue | Régions par sur-segmentation contre régions de SAM 2 | Critère du palier à une vue |
| G. Validation sur rendus Cycles | Une trentaine d'objets pièges rendus sous les 84 poses, avec inter-réflexions et diffus rugueux. D'abord mesurer le temps d'un rendu sur L40S (Q5) | Les résultats de B et D tiennent sur des images rendues |
| H. Références et MARTINE | Couleur, signature écrite à la main, SAMa sur l'image somme des LED. Tous les objets de MARTINE, dont 5 annotés selon un protocole écrit | Critères du palier MARTINE |

## Références à battre

Liste volontairement courte. Les modèles de similarité publiés comptent la couleur : jugés contre une vérité sans
couleur, ils perdent par définition. Ils sont donc évalués contre les deux vérités terrain.

| Référence | Entrée | Ce qu'elle montre |
|---|---|---|
| k-means sur la couleur (CIELAB) | image somme des LED | Doit échouer sur les pièges, sinon ce ne sont pas des pièges |
| Signature écrite à la main : résidu après ajustement du diffus, ou harmoniques dans le repère local | mesures par point | Ce que donne le signal brut sans modèle de lobes partagés |
| SAMa, et Materialistic ou DuMaS si le temps le permet | image somme des LED | L'état de l'art appris sur une image |
| Cartes de matériau de LINO-UniPS, regroupées | pile d'une vue | Un modèle multi-éclairages pré-entraîné, sans calibration |
| L'ajustement physique seul et l'encodeur seul | mesures par point | L'apport de chaque moitié de l'hybride |

## Budget de calcul : environ 5 jours-GPU

Contrainte du 2026-12-11 : environ 5 jours d'utilisation du cluster, sur le quota de l'encadrant, sans en abuser.
Le nombre de L40S utilisables en même temps n'est pas connu (Q17). Un jour-GPU est une carte pendant 24 heures.

- Ce que `docs/cluster.md` dit du quota : l'allocation est partagée par tous les comptes de l'encadrant, aucune
  limite dure n'est affichée, et la priorité de l'allocation baisse à mesure qu'on consomme.
  `sshare -U -A aip-hervete` montre la consommation.
- Ce plan tient avec une ou deux cartes. Tous les chiffres sont des suppositions à mesurer.

| Poste | Jours-GPU (L40S) |
|---|---|
| Étapes A, A bis, B, C, C bis | 0 (processeur) |
| Entraînement de l'encodeur (D) | 1 |
| Ablations de l'encodeur (E) | 1 |
| Ajustement physique sur tous les objets, synthèse et MARTINE | 0,5 |
| Rendus Cycles de validation, environ 2 500 rendus (G) | 0,6 |
| Références publiées, en inférence (H) | 0,4 |
| Mise au point et essais ratés | 0,5 |
| Réserve | 1 |
| **Total** | **5** |

- Le rendu n'est plus le premier poste : Blender ne sert qu'à valider. À 18 s par rendu, 2 500 rendus font une
  demi-journée de GPU. Les *light groups* donnent les 30 images d'une pose en un seul rendu
  (`docs/generation-blender.md`). Avec 30 LED qui se partagent les échantillons, le bruit par LED est plus fort
  qu'avec 16, alors que les images réelles sont très propres : prévoir plus d'échantillons.
- La simulation d'entraînement de l'encodeur ne coûte presque rien : des formules évaluées sur GPU.
- Stockage : les mesures par point d'un objet tiennent en quelques gigaoctets.

## Risques

- **Les matériaux réels ne suivent pas le modèle.** Un GGX et un diffus paramétré ne décrivent pas tout. L'ajustement
  peut alors trop découper. Parades : diffus flexible, étude du résidu sur les sphères de calibration (étape C),
  écart minimal explicite, et l'encodeur appris sur plusieurs familles.
- **L'échelle des mesures.** L'exposition est constante sur `lego` et `sneakers` (vérifié). Il n'y a pas d'échelle
  absolue : la force du reflet se compare au sein d'un objet, pas à une valeur physique. Le repère de la calibration
  diffère de celui de chaque objet d'environ 1° (README de la calibration), ce qui déplace un peu les reflets nets.
- **Transparents et translucides.** Le plastique de `lego` diffuse sous la surface, 11 % de ses points sont marqués
  « transparent » par MARTINE (lu le 2026-12-11), et 4 objets du jeu sont transparents. La méthode leur donne
  un matériau comme aux autres points, avec si besoin une carte de confiance à part (Q16). Les exclure de
  l'évaluation reste possible si c'est trop compliqué (P5), mais pas par une étiquette « hors modèle ».
- **Peu d'objets à plusieurs matériaux dans MARTINE** (Q12). Sinon, tester sur un autre jeu.
- **Inter-réflexions dans les creux et matériaux anisotropes** (métal brossé) : hors du modèle.
- **Plafond du palier à une vue.** Sans reflet visible ni relief distinct, rien ne sépare deux matériaux de même
  couleur.
- **Le relief fin peut ne pas suffire.** Si le tissu et le caoutchouc de `sneakers` ont le même relief à l'échelle
  d'un pixel, la méthode ne les séparera pas. L'étape A bis le dit tôt, sur processeur. La résolution d2 de MARTINE
  n'est pas téléchargée.
- **L'encodeur appris peut ne rien apporter** de plus que l'ajustement physique. Ce serait un résultat négatif
  honnête. Il coûte un jour-GPU à savoir, et la méthode principale n'en dépend pas.
- **Nouveauté modeste de l'ajustement seul.** Elle repose alors sur l'encodeur, l'hybride et le protocole.
- **Temps de développement.** Le rassemblement des mesures par point (projection, visibilité, correction) est le
  gros du code. Tout le reste en dépend.
- **Concurrence.** Les auteurs de Φeat citent la séparation de l'albédo comme suite de leur travail.

## À trancher avant de valider

Réponses des encadrants du 2026-12-12 : dans le socle (`PROJET.md`, décisions du 2026-12-12), et leurs conséquences
pour cette méthode dans `TRACKER.md`. Restent ouverts le point 1 (la méthode est une piste non validée, P6), le
point 4 (écart minimal, à mesurer, Q15), le point 6 (calcul, Q17, ouvert dans le socle) et le point 7 (Q13,
reformulé). Au point 2, les encadrants ont confirmé le relief fin le 2026-12-12.

1. Le principe d'ensemble : ajustement physique par objet comme méthode principale, encodeur appris par point comme
   contribution apprise, sans gros modèle d'image au cœur.
2. P1 rendu opérationnel : « même surface (reflet, métal ou non, vernis, relief fin), quelle que soit la couleur ».
   Le groupe a tranché le 2026-12-11 que le relief fin compte : tissu et caoutchouc de même couleur font deux
   matériaux. Confirmé par les encadrants le 2026-12-12. Deux surfaces lisses et mates que seule la couleur
   distingue restent un seul matériau.
3. Deux métaux de couleurs différentes et de même rugosité (or et acier polis) : un seul matériau ? (Q14)
4. L'écart minimal entre deux matériaux, et le cas d'une rugosité qui varie dans l'espace (veines du bois, rouille
   partielle). (Q15)
5. Les sorties « incertain » et « hors modèle » sont-elles acceptables ? (Q16)
6. Le calcul autorisé : ce plan demande environ 5 jours-GPU. (Q17)
7. SAM 2 pour proposer des régions est-il compatible avec « pas de cartes de réflectance estimées au préalable » ?
   Il ne produit que des contours. (Q13)
8. Téléchargements à accepter : maillages d'autres objets de MARTINE, et BRDF mesurées MERL (1,3 Go sur Zenodo,
   licence CC BY-SA 4.0). La calibration des LED et les sphères de calibration sont déjà là (`docs/martine.md`).
