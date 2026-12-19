# Où en est la méthode, et ce qu'on peut en attendre

Bilan du 2026-12-13, écrit par un agent à la demande de xelema, après les expériences E007 à E035. Il résume le
[suivi](TRACKER.md), le [catalogue des méthodes](catalogue-des-methodes.md), le [tableau de bord](tableau-de-bord.md)
et la note [piste-decision-auto-calibree.md](piste-decision-auto-calibree.md). Il ne les remplace pas : les chiffres
détaillés, les commandes et les réserves de chaque expérience sont dans les fiches du suivi.

Ce qui suit distingue trois choses : ce qui est **mesuré** (avec la fiche qui le montre), ce qui vient d'une
**source** (avec son lien), et ce qui est une **proposition** ou une supposition. Aucune méthode n'est validée.

## 1. En bref

**Complément du 2026-12-14.** Depuis ce bilan, E036 a identifié un biais du contrôle d'E032 à 6 000 points.
Pour E018, les intensités décident seulement si les deux morceaux restent distincts. Sur les deux formes
supplémentaires du banc, une rotation du plan de coupe suffit à perdre la séparation. E037 pondère les occasions
de voir les pics et retrouve le nombre, sans localiser assez précisément. E038 isole l'effet des points jamais
vus dans la propagation d'E016. E039 attribue le gain sur le plastique unique au retrait du doublement du
diffus. Voir les quatre fiches du [suivi](TRACKER.md). Le tableau ci-dessous reste
celui du 2026-12-13 et le choix d'une méthode reste ouvert.

**Complément du 2026-12-14, E042 et E043.** Le placement de la frontière progresse : avec le nombre d'E037 et une
descente adaptative, 11 cas réussis sur 16 au contrôle étendu contre 4, et 0,733 de mIoU sur le banc Blender
contre 0,706. Garder E016 aux points exposés au reflet (E043) donne 15 cas réussis sur 16 et 0,781 sur le banc. Aucune des deux ne tient sur
`moka_pot`, le seul objet réel à deux matériaux annoté. Deux limites apparaissent plus nettement : une partie de
la surface ne voit jamais le reflet (jusqu'à 36 % sur `s04`), et un taux de pics seul ne distingue pas deux
matières toutes deux brillantes ou toutes deux mates (`s03`, `s06a`, `s07`). La section 7.1, point 2, « repartir
d'E018 », est dépassée depuis E036. Voir les fiches du [suivi](TRACKER.md). Suite décidée avec xelema : placer
la frontière par les contours seulement là où la lumière doute ([note](piste-frontiere-par-contours.md), E044).
La voie apprise de la section 7.2 garde sa place, précisée au journal du 2026-12-14.

- **Ce qu'on sait faire.** Pour chaque point du maillage, la table des mesures réunit toutes ses observations : vues,
  LED, directions, ombres, saturation, environ 1 200 mesures par point sur `lego`. C'est la base de toutes les
  méthodes, et elle est fiable (E007 à E009, E013).
- **Ce qui bloque.** Ce n'est pas la mesure, c'est la décision du nombre de matériaux. Les descripteurs se
  transposent au réel (E028), les règles qui décident le nombre non.
- **La couleur.** Le contrôle par changement de couleur (E032) montre que la couleur entre de deux façons :
  - par la forme du diffus sous une normale fausse. Cette voie est fermée par construction depuis E034, et un test
    le vérifie
  - par le bruit : un point clair cache un reflet faible qu'un point foncé montre. Cette voie ne se ferme pas par
    construction. Une méthode qui coupe déjà une matière par la géométrie bascule alors avec la couleur
- **E018 était privilégiée après E032** (taux de pics de reflet net par morceaux de surface). C'est la
  seule qui tient le contrôle de couleur sur les deux géométries, sépare les deux sphères réelles, laisse `rock`
  d'une pièce et sépare `moka_pot` (mIoU 0,74). Ses limites sont connues : elle ne voit ni les frontières fines, ni
  les métaux autrement que comme « brillants », et elle coupe `lego` en deux avec son découpage figé (E021, E029).
  Le flanc coupé est mal vu près du reflet : c'est la géométrie, pas la couleur.
- **Le modèle 3D est au cœur de tout** : il réunit les vues, donne les ombres, les distances aux LED, une première
  normale et le graphe de voisins. Il reste sous-exploité (section 5).
- **La perspective la plus prometteuse** est un encodeur appris par point, entraîné sur des mesures simulées sans
  rendu Blender, avec une décision du nombre qui reste stable quand la preuve est faible (section 7).

## 2. Ce qui existe dans le dossier

| Outil | Rôle | Où |
|---|---|---|
| Table des mesures par point | Toutes les observations d'un point du maillage, corrigées de l'éclairement des LED | `matseg/mesures.py`, `mesures-par-point.md` |
| Banc Blender rendu au cluster | 13 scènes à vérité exacte, au format de MARTINE | E026, branche `feat/banc-synthese` (à porter dans le socle) |
| Géométrie dégradée | `s01` et `s03` avec un maillage bruité (5°) ou décimé et lissé | E028 |
| Réel | Deux sphères de calibration, `rock`, `moka_pot` (annotation approximative), `lego` | E029, `matseg/reel.py` |
| Tableau de bord | Notes par capacité et par jeu, à côté de « tout en un groupe » | `tableau-de-bord.md`, `matseg/tableau_de_bord.py` |
| Contrôle par changement de couleur | Même objet, même bruit, trois colorations. Proposé comme contrôle obligatoire pour toute méthode, pas encore acté dans le socle | E032, `matseg/controle_couleur.py` |
| Simulateur par point | Mesures simulées sur une géométrie réelle, sans rendu, en quelques secondes | `matseg/hors_famille.py`, `matseg/etape_b.py` |
| Copie fiable des tables | Le montage du dossier de données renvoie parfois des lectures courtes sans erreur | `outils/` |

## 3. Où en sont les méthodes

Scores de lecture rapide du tableau de bord (moyenne de la séparation, de la sobriété et du nombre juste, à ne pas
lire seule), puis le contrôle de couleur d'E032 sur la géométrie de `lego` et de `rock`. « Tient » veut dire : un
plastique reste en 1 matériau sous les trois colorations, et deux plastiques donnent le même nombre et des
partitions identiques à 0,9 d'ARI près.

| Méthode | Principe | Réel | Banc | Géométrie dégradée | Contrôle de couleur |
|---|---|---|---|---|---|
| E016 | Ajustement physique, nombre par l'énergie (chaîne par défaut) | 0,63 | 0,43 | 0,70 | non lancé au 2026-12-13 (PyTorch absent de la VM), passé depuis en E036 sur `s04` et `s05` simulées : un groupe sur le plastique unique, deux groupes sur les 16 essais de coupe, 3 cas réussis sur 6 (plastiques uniques et coupes). Voir E036 et E038 |
| E018 | Taux de pics par morceaux | 0,79 | 0,57 | 0,16 | **tient**. Deux plastiques retrouvés (ARI 0,98 et 0,93) |
| E020 F | Taux de pics par fenêtres, modes | 0,80 | 0,73 | 0,47 | coupe un plastique quand il est coloré |
| E020 P | Taux de pics par fenêtres, mélange | 0,79 | 0,65 | 0,47 | coupe un plastique et suit la couleur (ARI contre la couleur 0,28) |
| E023 | Profils de pics locaux | 0,70 | 0,65 | 0,36 | tient, mais ne sépare les deux plastiques que sur `rock` (ARI 0,43) |
| E024 | Profils vérifiés par un lobe GGX | 0,78 | 0,75 | 0,46 | tient sur un plastique, ne sépare pas les deux, instable sur `rock` |
| E027 | Lobe par point, nombre par les ancres | 0,33 | 0,80 | 0,63 | ne tient pas |
| E030 | E027, fusion par placebos | 0,60 | 0,71 | 0,54 | non lancé |
| E031 | Petites régions fusionnées par placebos | 0,69 | 0,72 | 0,35 | ne tient pas |
| E033 à E035 | E027 et E031 avec un diffus sans couleur par construction | non lancés | non lancés | non lancés | ne tiennent pas |

Réserves : le réel n'a que deux cas à plusieurs matières, dont deux objets séparés. Le contrôle de couleur a tourné
à 6 000 points pour toutes les méthodes, alors qu'E018 et E020 sont faites pour 20 000 points. Le contrôle est une
simulation hors famille du modèle (E015), pas un rendu.

## 4. Ce qu'on a appris

1. **Le multi-vues sur le maillage est indispensable.** En simulation, l'ARI vaut 0,02 avec une vue et 0,84 avec
   84 vues (E010). Sous le dôme fixé à la caméra, un reflet net n'est visible que sur une petite part des points
   d'une vue (7 % à 20 % selon l'objet, E007, E009).
2. **Le reflet net est plus fin que le pixel et souvent saturé.** Avec un pixel de 0,5 mm et une erreur de normale
   de 0,6 à 1,8°, la largeur de reflet la plus fine mesurable vaut α ≈ 0,02 à 0,036 (calcul de la note, d'après le
   filtrage des normales de [Kaplanyan et al. 2016](https://doi.org/10.2312/hpg.20161201)). La boule vernie et le
   vernis du banc sont en dessous. Les candidats en trop d'E027 sur la sphère brillante réelle tombent entre 0,03
   et 0,07 (E028).
3. **Sur le réel, l'erreur de modèle domine.** Deux matériaux changent le résidu d'un facteur 2 en simulation, de
   4 à 10 % sur les deux sphères réelles (E016). Un seuil réglé sur le banc ne se transpose pas (S21). La
   littérature dit la même chose : un mélange dont les composantes sont mal spécifiées ajoute des composantes
   quand les données augmentent ([Cai et al. 2021](https://doi.org/10.48550/arXiv.2007.04470),
   [Miller et Dunson 2019](https://doi.org/10.1080/01621459.2018.1469995)).
4. **Une statistique qui marche existe.** Le gain de deux lobes contre un, jugé sur des poses réservées et comparé à
   des coupes placebo de l'objet, sépare nettement les vraies matières réelles : 1,15 contre 0,04 sur les deux
   sphères, 0,061 contre 0,015 sur `moka_pot` (diagnostic d'E030). Mais tout dépend de la façon de chercher les
   groupes (E030 contre E031).
5. **La couleur passe aussi par le bruit.** Le bruit grandit avec le signal, donc avec la clarté du point. Une
   méthode stable quand la preuve est faible y résiste (E018), une méthode qui coupe déjà une matière par la
   géométrie bascule (E027, E031, E035). Le seuil absolu d'un pic dépend aussi de l'albédo (relecture d'E018 à E020,
   défaut D2), ce qui explique sans doute qu'E020 coupe un plastique coloré. E018 tient pourtant le contrôle, avec la
   palette d'E032.
6. **Le banc est trop propre.** E027, réglée sur le banc, sur-segmente toute surface brillante réelle (E028). Il
   manque au banc l'écrêtage en pleine résolution puis la réduction, les erreurs de calibration des LED (8 à 16 %
   sur les LED basses de `rock`) et des normales imparfaites.
7. **La vérité réelle est trop mince pour départager les méthodes.** Le banc récompense la puissance, le réel la
   prudence (E029). Sans un ou deux objets réels annotés en plus, on ne saura pas si une méthode marche ou si elle
   a été ajustée aux cas regardés.

## 5. Le modèle 3D : ce qu'on en fait, ce qu'on n'en fait pas

Utilisé :

- réunir les mesures d'un point sur toutes ses vues (visibilité par lancer de rayons)
- ombres portées, y compris celles du plateau sur le banc
- distances et directions aux LED, pour l'atténuation et l'anisotropie
- une normale de départ, affinée ensuite par les images (E008, E016)
- graphe de voisins, coupe de graphe, propagation le long de la surface (E011, E027)

Pas encore utilisé :

- **inter-réflexions** : calculables sur le maillage, elles faussent les creux (intérieur du bol, plis de
  `sneakers`)
- **courbure et empreinte du pixel** : elles donnent la largeur de reflet minimale mesurable en chaque point
  (note, section 4.1)
- **arêtes et ruptures de courbure** : des frontières probables, en appui seulement, jamais seules (S22)
- **distances géodésiques exactes** : les voisins sont pris dans l'espace, pas le long de la surface

## 6. Problèmes ouverts, du plus urgent au moins urgent

1. **Une matière coupée par la géométrie.** C'est la cause de la sur-segmentation réelle d'E027 et de l'échec des
   méthodes à lobe au contrôle de couleur. Il faut une décision qui garde une seule matière quand la preuve est
   faible (E032, S20).
2. **Le nombre de matériaux sous un modèle faux** (S21), lié au point 1.
3. **Les petites zones et les bandes étroites** (S19) : une tache de 3 % et une bande de 3 mm se perdent dès qu'on
   devient prudent (E020, E031).
4. **Les métaux colorés sans laisser passer la couleur diffuse** : le lobe gris d'E033 ferme la fuite mais perd or
   contre acier (Q14). Il faut une hypothèse « métal » à part, sans diffus.
5. **Relief fin, rugosité variable, transparents** (S14, S17, P5) : rugosité variable testée sur `s06b` (E059),
   relief fin et impression contre trame étudiés en simulation (E074 à E079, S30). S14 et S17 restent ouvertes.
   Transparents pas commencés.
6. **Vérité réelle** : `moka_pot` a ses labels relus (3 matières, Q19). `plate`, `straw_hat` et `sneakers` sont
   annotés (Q12), mais pas validés indépendamment. Reste à faire valider ces annotations par une autre personne, et
   à annoter les briques transparentes de `lego`.
7. **Indépendance au dispositif et palier à une vue** (P8) : aucun second jeu essayé.

## 7. Perspectives

### 7.1 À court terme, sans réseau

Propositions, dans l'ordre :

1. Rendre le contrôle de couleur obligatoire (proposition pour la section « Évaluation » du socle) et lui ajouter
   un second tirage de bruit sans changer la couleur, pour séparer l'effet du bruit de celui de la couleur. Y passer
   E016 sur une machine qui a PyTorch.
2. Repartir d'E018, la seule méthode qui tient le contrôle, et corriger ses défauts connus : décider par classe
   d'angle au reflet plutôt que sur toute la bande de 10° (défaut D1), et la remplacer par une fusion de régions pour
   tenir les frontières sans arête (E019, E020). Garder le contrôle à chaque étape.
3. N'accepter une séparation d'E027 que si les taux de pics la confirment aussi (piste 1 du catalogue). Les lobes
   voient ce que les pics ne voient pas (frontières fines, métaux), les pics évitent les coupes par la géométrie.
4. Retirer les « matériaux » de quelques points, restes de la propagation (E032).
5. Annoter un objet réel neuf, jamais regardé par une méthode.

### 7.2 À moyen terme : un encodeur appris par point

Pourquoi c'est la piste la plus prometteuse (proposition du 2026-12-13, depuis essayée en E049 à E056e : sonde à une
vue, encodeur spatial, partition 3D par signatures, sans gain démontré sur photos, la séparation de la cafetière en
E056 venant d'E037) :

- **L'entrée est déjà là.** Pour un point : la liste de ses mesures, chacune décrite par ses angles par rapport à
  la surface (n·l, n·v, n·h, l·v, angle au reflet), ses drapeaux et son intensité, et éventuellement celles de quelques
  voisins. Le nombre de mesures est libre : un petit transformeur sur un ensemble, sans modèle d'image.
- **Pas de rendu Blender.** Le simulateur par point remplace les intensités par une BRDF choisie, sur la géométrie
  réelle d'un objet (poses, LED, ombres), en quelques secondes. E032 le fait déjà. On peut tirer des millions de
  points étiquetés : matières, couleurs, familles de BRDF (GGX, Beckmann, BRDF mesurées
  [MERL](https://doi.org/10.1145/1201775.882343)), bruit proportionnel au signal, erreurs de gain des LED et de
  normales, et des dispositifs tirés au hasard (P8).
- **La couleur traitée dès l'entraînement.** Apprentissage par contraste : deux tirages d'un même matériau avec des
  albédos différents sont des positifs, deux matériaux de même couleur des négatifs. Avec un bruit qui dépend de la
  couleur, l'encodeur apprend aussi à ne pas conclure quand un point clair cache un reflet faible.
- **Coût faible.** Un petit encodeur s'entraîne en quelques heures de GPU, dans le budget du projet (Q17).

Ce qu'il ne règle pas seul, et comment le traiter :

- **L'écart entre simulation et réel**, celui qui a fait échouer E027. Ajouter à la simulation, de façon approchée :
  saturation en pleine résolution avant réduction, intégration sur le pixel (normales perturbées dans l'empreinte),
  inter-réflexions. Garder quelques rendus Blender et le réel pour la validation seulement.
- **Le nombre de matériaux.** L'encodeur donne une signature par point. Il faut encore regrouper : graphe signé
  ([GASP](https://doi.org/10.1109/cvpr52688.2022.01135)) ou fusion de régions avec la loi nulle placebo d'E030.
- **Le plafond des mesures.** Un réseau ne sépare pas ce que les mesures confondent. Le test MERL prévu (S15),
  faisable avec le même simulateur et peu coûteux, dira d'avance quels couples de matières sont séparables sous ce
  dôme.
- **L'invariance apprise n'est qu'approchée.** Le contrôle de couleur reste le juge.

### 7.3 À plus long terme

- cohérence entre vues et étiquettes par point du maillage, déjà le cadre de la méthode
- palier à une vue, par mise en commun en régions (S22)
- second jeu à dispositif différent (DiLiGenT-MV, LUCES-MV, OpenIllumination), pour P8
- intégration dans DyNSR : une segmentation par matériau peut servir à partager des paramètres de réflectance par
  zone, comme le font les méthodes à BRDF de base (rapport d'état de l'art du socle)

## 8. Calendrier proposé jusqu'à l'échéance du 2027-01-26

Proposition à discuter. L'échéance vient de xelema (journal du 2026-12-13) et n'est pas encore dans le socle (Q6).

| Semaine | Travail |
|---|---|
| du 2026-12-14 au 2026-12-20 | Contrôle obligatoire, E016 au contrôle, E018 corrigée (D1, fusion de régions), annotation d'un objet réel neuf |
| du 2026-12-21 au 2026-12-27 | Simulateur d'entraînement (BRDF variées, bruit, saturation, pixel), test de séparabilité MERL (S15) |
| du 2026-12-28 au 2027-01-10 | Encodeur par point, apprentissage par contraste, regroupement et décision du nombre |
| du 2027-01-11 au 2027-01-17 | Évaluation sur les trois jeux, le contrôle et l'objet réel neuf. Second dispositif si le temps le permet |
| du 2027-01-18 au 2027-01-26 | Rapport et soutenance |

## 9. À décider avec le groupe et les encadrants

- Rendre le contrôle de couleur obligatoire dans l'évaluation du socle.
- La chaîne par défaut : E016 n'a pas été passée au contrôle, E018 le tient. Faut-il changer la référence de la
  branche ? Pas de décision prise ici.
- Q13 (segmenteur d'images pré-entraîné), Q17 (où calculer : cluster ou GPU loués), le palier visé (3D d'abord).
- Porter `feat/banc-synthese` dans le socle par une demande de fusion relue (pas encore fait).
  `exp/E030-decision-placebo` est fusionnée dans `methode/ajustement-physique` depuis le 2026-12-13 (commit 6d2c249).

## 10. Reproduire les calculs de ce bilan

Les calculs d'E030 à E035 ont tourné dans la VM Linux du PC de développement, pas sous Windows :

- environnement : `uv venv -p 3.13`, puis les dépendances de `pyproject.toml` sauf PyTorch (`numpy`, `scipy`,
  `trimesh`, `embreex`, `openexr`, `matplotlib`, `pytest`). Sans PyTorch, E016 et `tests/test_revisee.py` ne tournent
  pas
- **piège du montage** : lus depuis la VM, les gros fichiers de `D:/materials-seg-data` renvoient parfois des
  lectures courtes sans erreur. `cp` les tronque sans le dire, et `np.load` avec `mmap_mode` plante. Copier les
  tables avec `outils/copier_table.py` (vérifie chaque taille), ou les réduire aux points tirés avec
  `outils/reduire_table.py` (même tirage, mêmes mesures : E027 y redonne à l'identique ses chiffres d'E029)
- les commandes de chaque expérience sont dans sa fiche, les sorties dans `runs/` (non versionné)
