# Mesures par point : code, format et vérification

Premier code du dépôt, écrit le 2026-12-11. Il rassemble, pour chaque point de la surface d'un objet de MARTINE,
toutes ses mesures sur toutes les vues et toutes les LED. C'est le socle de la proposition de méthode
(`proposition-methode.md`, section « 1. Mesures par point »). Les chiffres de cette page sont mesurés sur `lego`
en d8, dans l'expérience E007 (`TRACKER.md`).

## Lancer

```
uv sync
$env:MATERIALS_SEG_DATA = "D:/materials-seg-data"     # racine des données, propre à chaque PC
uv run python -m matseg.mesures --objet lego --tier d8 --points 50000   # la table, 1 min 46 s
uv run python -m matseg.verification                                    # contrôle de la chaîne, 1 min 30 s
uv run python -m matseg.dome                                            # étape A (E007), 20 s
uv run pytest                                                           # garde-fou, 20 s
```

Tout tourne sur processeur. Durées mesurées sur un PC à 16 cœurs, pour 50 000 points en d8.

| Fichier | Rôle |
|---|---|
| `matseg/mesures.py` | Lecture de MARTINE (caméras, LED, images, exclusions), points, visibilité, mesures, table |
| `matseg/verification.py` | Accord avec le modèle mat, contre-épreuves, planche image réelle contre image prédite |
| `matseg/dome.py` | Étape A : couverture du reflet, lobe GGX, bruit, points identifiables |
| `matseg/albedo.py` | Image de couleur propre d'une pose sous l'hypothèse d'une surface mate, pour l'affichage (`runs/albedo/`). Aucune étape de la chaîne ne s'en sert |
| `tests/test_chaine.py` | Échoue si une convention de repère ou l'ordre des LED casse |

Dépendances : numpy, scipy (arbre k-d), trimesh et embreex (lancer de rayons), OpenEXR, matplotlib. Toutes ont une
roue pour Python 3.13 sous Windows. La roue d'OpenCV 5.1 ne lit pas les EXR (vérifié), d'où le paquet `OpenEXR`.

## Ce que fait la chaîne

- **Points.** Tirés uniformément en aire sur `gt.ply` (graine fixée). Chaque point pèse donc la même aire. La normale
  est la moyenne, pondérée par l'aire, des normales des faces à moins de 0,25 mm du point, soit un disque de 0,5 mm,
  l'empreinte d'un pixel en d8. Les faces tournées à l'opposé sont écartées.
- **Visibilité à une pose.** Le point est devant la caméra, de face (normale de la face et normale lissée), ses
  4 pixels voisins sont dans le masque, et le rayon du point vers la caméra ne touche pas le maillage. La règle des
  4 pixels écarte le bord de la silhouette, où un pixel mélange l'objet et le fond.
- **Par LED.** La LED passe du repère de la caméra à celui du maillage par `X_gt = W (C + R · S_cam)`. Direction `l`
  et distance `d` du point vers la LED, éclairement `E = I0 · max(0, a·(−l))^mu / d²`, ombre portée par un rayon du
  point vers la LED, cosinus `n·l`, `n·v`, `n·h` avec `h` la bissectrice de `l` et `v`, angle entre `l` et `h`.
- **Mesure.** Valeur RVB interpolée (bilinéaire) dans `lighting_LL.exr`, moins la même lecture dans l'image noire de
  la pose. La valeur est gardée brute et divisée par `E`.
- **Rayons.** Ils partent 0,05 mm au-dessus de la surface, le long de la normale de la face.

## Format de la table

Un dossier `MATERIALS_SEG_DATA/derived/mesures/<objet>_<tier>_<points>/`, un fichier `.npy` par colonne, plus
`meta.json` (paramètres, sens des drapeaux). `matseg.mesures.charger_table(dossier)` ouvre les colonnes sans les
charger en mémoire. Pour `lego` en d8 avec 50 000 points : 1 932 908 observations, 3,3 Go.

Une **observation** est un couple (point, pose) où le point est visible. Les observations sont triées par point,
puis par pose. Notations : `P` points, `N` observations, 30 LED.

| Colonne | Forme | Contenu |
|---|---|---|
| `points`, `normales` | `[P, 3]` | position (mm) et normale lissée, repère du maillage |
| `masque_<nom>` | `[P]` | masque de propriété de MARTINE (`specular`, `transparent`...), repris du point le plus proche de `gt_pcd.npy` |
| `debut` | `[P + 1]` | les observations du point `i` sont les lignes `debut[i]` à `debut[i + 1]` |
| `obs_point`, `obs_pose` | `[N]` | indice du point et numéro de la pose |
| `obs_pixel` | `[N, 2]` | position (x, y) dans l'image, centre du premier pixel en (0, 0) |
| `nv` | `[N]` | cosinus `n·v` |
| `l`, `d` | `[N, 30, 3]`, `[N, 30]` | direction du point vers la LED (repère du maillage) et distance (mm) |
| `E` | `[N, 30]` | éclairement de la LED au point, à l'échelle arbitraire de la calibration |
| `nl`, `nh` | `[N, 30]` | cosinus `n·l` et `n·h` |
| `angle_lh` | `[N, 30]` | angle entre `l` et `h`, en degrés (la moitié de l'angle entre la lumière et la vue) |
| `rvb` | `[N, 30, 3]` | image moins image noire |
| `rvb_E` | `[N, 30, 3]` | `rvb / E` |
| `drapeaux` | `[N, 30]` | bits : 1 ombre portée, 2 `n·l ≤ 0`, 4 saturation, 8 LED à écarter |

Une mesure est valide quand `drapeaux == 0`. Sur `lego` (mesuré) : 74,4 % des mesures des points visibles sont
valides, 15,0 % ont `n·l ≤ 0`, 8,6 % sont dans une ombre portée, 3,2 % viennent d'une LED à écarter. Un point a
903 mesures valides en médiane.

## Vérification de la chaîne (E007)

Une erreur de repère ou d'ordre des LED ne fait pas planter le code. Trois contrôles chiffrés la détectent, sur les
mesures valides.

- **Résidu mat.** Par point, on ajuste `rvb_E = couleur × n·l`, une couleur par canal. Le résidu relatif est la part
  des mesures que cet ajustement n'explique pas. Il est calculé hors reflet (bissectrice à plus de 20° de la normale).
- **Erreur de normale.** Par observation, la stéréophotométrie mate sur les LED valides donne une normale, comparée
  à celle du maillage.
- **Contre-épreuves.** Les mêmes chiffres avec une convention fausse à la fois, sur 5 000 points et 12 poses.

| Convention | Résidu mat médian | Corrélation médiane avec `n·l` | Erreur de normale médiane |
|---|---|---|---|
| Référence | 0,210 | 0,89 | 8,5° |
| Sans le retournement `W` | 0,653 | 0,25 | 31,6° |
| LED décalées de +1 dans leur anneau | 0,403 | 0,63 | 31,9° |
| LED décalées de −1 dans leur anneau | 0,404 | 0,61 | 31,4° |
| Modèle de LED isotrope | 0,210 | 0,89 | 8,5° |
| Sans soustraire l'image noire | 0,209 | 0,89 | 8,4° |

- Le retournement `W` et l'ordre des LED sont confirmés nettement.
- Le modèle isotrope et l'image noire ne se départagent pas sur `lego`, et c'est attendu. L'objet est au centre du
  dôme : les deux éclairements ne diffèrent que d'un facteur global (0,968) et d'une dispersion de 1,4 %. L'image
  noire vaut 0,7 % du signal médian. Ces deux écarts sont très en dessous du résidu du modèle mat sur ce plastique
  brillant. On garde le modèle anisotrope sur la foi de la calibration de MARTINE (0,63° contre 1,82° d'erreur de
  normale sur la sphère brillante, README de la calibration).
- L'image noire est bien appariée à sa pose : sous une LED à écarter, la valeur médiane tombe de 1,1 % à 0,4 % du
  signal médian quand on la soustrait.

Sur la table entière, par zone de `lego` :

| Zone | Part des points | Résidu mat médian | Erreur de normale médiane |
|---|---|---|---|
| `specular` (briques opaques lisses) | 45,6 % | 0,165 | 4,1° |
| `transparent` | 11,5 % | 0,674 | 33,3° |
| Hors de ces deux zones | 43,0 % | 0,295 | 13,9° |
| Tous les points | 100 % | 0,222 | 9,0° |

Autres contrôles (mesurés) :

- Nombre de vues par point : 39 en médiane, comme le compte fourni par MARTINE (corrélation de 0,96 entre les deux
  comptes). 0,36 % des points ne sont vus dans aucune vue.
- Ombres portées : dans l'ombre prédite, la mesure vaut 5 % de la prédiction mate en médiane. Hors de l'ombre, elle
  en vaut 100 %.
- 97,9 % des points visibles géométriquement tombent dans le masque. Le reste est le bord de la silhouette.
- Planche `runs/E007_dome/planche_mat.png` : 3 poses × 3 LED, image réelle contre image prédite par le modèle mat,
  la couleur de chaque pixel étant ajustée sur les 29 autres LED. Écart relatif de 0,13 à 0,28.

Limites connues :

- **Saturation.** Le seuil est 0,9 sur les 4 pixels voisins. En d8, un pixel est la moyenne de 64 pixels d'origine :
  une saturation partielle ne se voit pas. Aucune image lue n'atteint 1 (maximum 0,57 en d8 et 0,97 en d4, sur un
  échantillon de 40 images). Que la saturation du capteur vaille 1 est une supposition.
- **Rayon de lissage des normales.** L'erreur de normale baisse lentement quand le rayon augmente : 10,0° à 0,05 mm,
  8,1° à 0,25 mm, 7,3° à 1 mm (3 000 points, 6 poses). Il n'y a pas d'optimum net. On garde l'empreinte du pixel.
- **Inter-réflexions, plastique translucide, support de l'objet** : hors de la chaîne. Le support n'est pas dans le
  maillage, il ne projette donc aucune ombre prédite.
- La vérification porte sur un seul objet, placé au centre du dôme.

## Modèle mat amélioré (E008)

`matseg/diffus.py` reprend le contrôle du résidu mat avec deux ajouts : un diffus rugueux d'Oren-Nayar, de rugosité
commune à l'objet, et une normale par point recalculée par stéréophotométrie sur toutes ses vues, hors reflet. Il
donne aussi le plancher du résidu (une échelle libre par vue) et le gain mesure sur prédiction de chaque LED.

```
uv run python -m matseg.diffus --objet rock      # 6 minutes, 10 000 points tirés dans la table
```

Sur `rock`, galet mat d'une seule matière, le résidu médian passe de 0,136 à 0,071, pour un plancher de 0,060. Sur
`lego`, de 0,223 à 0,187. Détail et lecture dans la fiche E008 de `TRACKER.md`. La vérification porte maintenant sur
deux objets.

## Autres résolutions et autres objets (E009)

```
uv run python -m matseg.mesures --objet sneakers --tier d4 --points 50000 --rayon-normale 0.125
uv run python -m matseg.verification --objet sneakers --tier d4 --sortie runs/E009_dome/sneakers_d4
uv run python -m matseg.dome --objet lego --tier d4 --sortie runs/E009_dome/lego_d4 --comparer runs/E009_dome/lego_d8
```

- En d4, le pixel fait 0,25 mm : passer `--rayon-normale 0.125`. Le rayon n'est pas dans le nom du dossier de la
  table. Deux tables du même objet à la même résolution s'écrasent.
- `--comparer` donne l'écart point par point avec une autre analyse des mêmes points (même objet, même nombre de
  points, même graine).
- Tables existantes : `lego` en d8 et d4, `rock` en d8, `sneakers` en d4. Environ 3 Go chacune.
- Le maillage de `sneakers` a 27,9 millions de faces. Avec 11 Go de mémoire libre, la chaîne passe, la planche
  étant calculée par blocs de pixels. Le besoin exact n'a pas été mesuré.
- La chaîne est vérifiée sur trois objets (`lego`, `rock`, `sneakers`) et deux résolutions (d8, d4). Chiffres et
  lecture dans la fiche E009 de `TRACKER.md`.

## Ajustement à couleur éliminée (E010)

```
uv run python -m matseg.etape_b --objet rock --points 5000 --sortie runs/E010_etape_b    # 20 minutes
```

| Fichier | Rôle |
|---|---|
| `matseg/ajustement.py` | Coût de chaque matériau candidat pour chaque point, regroupement, nombre de matériaux, ARI |
| `matseg/etape_b.py` | Étape B : matériaux pièges plantés sur un objet, mesures simulées aux angles de sa table |

- Un candidat est un couple (rugosité GGX, force du reflet). Pour un point, sa couleur diffuse se calcule par
  moindres carrés, et le coût du candidat est le résidu qui reste. La couleur ne pèse donc jamais sur le choix.
- `couts(d, m, normales, ok, sigma, diffus_libre, plancher, rasant)` prend les mesures chargées par
  `matseg.diffus.charger`. Réglages retenus à l'étape B : `diffus_libre=True`, `plancher=0.02`, `rasant=0.2`,
  avec les normales affinées de `matseg.diffus.affiner_normales`.
- Les forces de reflet candidates sont à l'échelle de la simulation. Sur des images réelles, dont l'échelle est
  arbitraire, il faut les rapporter à l'échelle des mesures.
- Chiffres, réserves et lecture dans la fiche E010 de `TRACKER.md`.

## Chaîne de segmentation complète (E011 à E014)

```
uv run python -m matseg.spheres                                     # sphères au format des objets, 15 minutes
uv run python -m matseg.echelle                                     # échelle absolue et couleur des LED
uv run python -m matseg.etape_c moka_pot_d8 --points 20000 --chaine origine          # segmentation et planche, 5 minutes
uv run python -m matseg.etape_c sphere_lambertian sphere_specular --chaine origine   # plusieurs objets segmentés ensemble
uv run python -m matseg.tous_les_points                             # E011, 25 minutes
uv run python -m matseg.metaux                                      # E012, 25 minutes
uv run python -m matseg.nombre_de_materiaux                         # E014, 10 minutes
```

| Fichier | Rôle |
|---|---|
| `matseg/chaine.py` | La chaîne, commune à la simulation et au réel : rugosité du diffus, normales, coûts, nombre de matériaux, coupe de graphe |
| `matseg/ajustement.py` | Coûts des candidats (diélectriques et métaux), regroupement, coupe de graphe par α-expansion |
| `matseg/diffus.py` | Normales par le diffus et par le centre du reflet |
| `matseg/spheres.py` | Sphères de calibration : images réduites en d4, scène, table au format des objets |
| `matseg/echelle.py` | Échelle absolue (réflectance par unité de rvb/E) et couleur des LED |
| `matseg/etape_c.py` | Étape C : segmentation d'objets réels, planche des matériaux posés sur les photos |
| `matseg/tous_les_points.py`, `matseg/metaux.py`, `matseg/nombre_de_materiaux.py` | Expériences E011, E012, E014 |

- Avec les métaux, les mesures doivent être en réflectance absolue : `d["m"] * ECHELLE_RVB`.
- Les sphères vont dans `MATERIALS_SEG_DATA/derived/spheres/` (images réduites, 0,5 Go) et
  `derived/mesures/sphere_<cas>_d4_20000/` (tables).
- Nommer un objet réel `<objet>_<tier>` dans `etape_c`, par exemple `moka_pot_d8`. Sa table de 50 000 points doit
  exister (`matseg.mesures`).

## Revue, banc et chaîne révisée (E015 et E016)

```
uv run python -m matseg.banc --nom reference                          # chaîne d'origine sur les 35 scènes, 15 minutes
uv run python -m matseg.banc --version robuste --procs 2 --nom robuste   # chaîne révisée, une heure sans GPU
uv run python -m matseg.revue                                         # essais de la revue, maillon par maillon
uv run python -m matseg.etape_c moka_pot_d8                           # un objet réel, chaîne révisée, 6 minutes
uv run python -m matseg.bilan                                         # bilan.json et figures dans runs/E015_bilan/
```

| Fichier | Rôle |
|---|---|
| `matseg/banc.py` | Les 35 scènes de contrôle (E011, E012, hors famille), préparées une fois et mises en cache dans `runs/E015_cache/` |
| `matseg/hors_famille.py` | Simulateur de contrôle hors de la famille du modèle ajusté, calé sur des mesures réelles |
| `matseg/revue.py` | Essais de la revue critique : rugosité du diffus, nombre de matériaux, coût en nats, `lam`, graphe, pics des sphères, écarts réels, ablation |
| `matseg/calcul.py` | Les parties lourdes en PyTorch, pour processeur et GPU : `preparer` (chaîne d'origine, mêmes résultats) et `preparer_robuste` (chaîne révisée) |
| `matseg/chaine.py` | `segmenter` (chaîne d'origine) et `segmenter_revisee`, `etiqueter_par_energie`, `chemin_d_elagage` |
| `matseg/vitesse.py` | Extraits de mesures, chronométrage par étape, comparaison des sorties entre machines |
| `matseg/bilan.py` | Bilan de la revue : `bilan.json`, figure avant et après, figure des temps, planches des objets réels |
| `modal_vitesse.py` | Lanceur d'une commande de `matseg` sur un GPU de Modal |
| `tests/test_revisee.py` | 6 tests sans données : portage identique, lots, ombres manquées, saturation, graphe, élagage |

- La chaîne révisée est la chaîne par défaut depuis le 2026-12-12. `etape_c` la lance sans option et écrit dans
  `runs/E016_reel/`. `--chaine origine` rejoue E013 tel quel, dans `runs/E013_etape_c/`.
- La chaîne révisée met les mesures en réflectance absolue avec `ECHELLE_RVB` (canaux égalisés). La chaîne d'origine
  de `etape_c` applique l'échelle scalaire `ECHELLE`.
- Une scène du banc se nomme par sa clé, par exemple `e012 | rock d8 | quatre | queue 0.0 | graine 0`.
  `banc.plan()` les liste toutes.
- `annoter_moka` (`matseg/etape_c.py`) donne une annotation géométrique approximative de `moka_pot` : poignée et
  bouton en plastique contre le reste en métal. Elle n'a pas été relue par le groupe.

## Preuve par pics de reflet, par morceaux de surface (E018)

```
uv run python -m matseg.pics sphere_lambertian sphere_specular   # plusieurs objets traités ensemble, 10 secondes
uv run python -m matseg.pics rock_d8                             # un objet réel, 20 secondes
```

- Essai hors chaîne, non validé. `matseg/pics.py` lit la table des mesures, sans ajustement ni coupe de graphe.
- Écrit dans `runs/E018_pics_regions/` : le détail par morceau (`.json`), les étiquettes, le taux de pics par
  morceau (`*_taux.png`) et les groupes posés sur les photos.
- La statistique, la règle et leurs constantes sont décrites dans la fiche E018 de `TRACKER.md`.

## Descente au point (E019)

```
uv run python -m matseg.descente moka_pot_d8                     # un objet réel, 25 secondes
uv run python -m matseg.descente --chimere moitie_0              # les deux sphères réunies en un objet, 35 secondes
```

- Essai hors chaîne, critères non tenus. Part des groupes d'E018 et donne une étiquette par point, par la coupe de
  graphe et par une fenêtre glissante.
- `--chimere` prend `moitie_0`, `moitie_90`, `tache_boule` ou `tache_mate` : la frontière entre la boule et la
  sphère mate. Écrit dans `runs/E019_descente/`.
- `annoter_moka` met la soupape dorée de `moka_pot` « sans avis » depuis le 2026-12-13.

## Groupes sans morceaux fixes (E020)

```
uv run python -m matseg.groupes moka_pot_d8                      # un objet réel, 30 secondes
uv run python -m matseg.groupes --chimere quartier               # une sphère chimère, 30 secondes
```

- Essai hors chaîne, critères non tenus. Estime les groupes par les modes des taux de fenêtre et par un mélange
  sur les points, puis descend au point par fenêtre. Écrit dans `runs/E020_groupes/`.
- `--chimere` prend les frontières d'E019 et celles d'E020 : `moitie_45`, `quartier`, `bande_boule`,
  `tache_boule_10`, `tache_mate_10`, `tache_boule_3b`, `tache_mate_3b`.

## Profils du taux de pics (E021)

```
uv run python -m matseg.profil lego_d8                           # 25 secondes
```

- Ne décide rien. Recompte les pics d'E018 par classe d'angle au reflet, par classe de diffus du point, par
  masque de propriétés de MARTINE quand la table en porte, et par morceau. Écrit
  `runs/E021_pics_lego/<scène>_profil.json`.

## Temps de calcul, pleine densité et GPU (E017)

```
uv run python -m matseg.vitesse extraire rock_d8                                   # extrait des mesures d'une table
uv run python -m matseg.vitesse mesurer rock_d8 --moteur numpy                     # code d'origine, par étape
uv run python -m matseg.vitesse mesurer rock_d8 --moteur torch --device cpu        # code porté, sur ce PC
GPU=L40S modal run modal_vitesse.py python -m matseg.vitesse mesurer rock_d8 --moteur torch --suffixe _gpu_l40s
uv run python -m matseg.vitesse comparer rock_d8                                   # mêmes sorties ?
```

Mesuré le 2026-12-12 sur les mesures réelles de `rock` en d8, préparation seule (rugosité du diffus, normales,
coûts), en secondes. Le détail, `moka_pot` et les conditions sont dans la fiche E017 de `TRACKER.md`.

| Points | PC, code d'origine (numpy) | PC, code porté (PyTorch) | GPU T4 | GPU L40S | GPU A100 |
|---|---|---|---|---|---|
| 5 000 | 32,9 | 5,6 | 5,3 | 0,48 | 0,30 |
| 20 000 | 160,9 | 26,5 | 20,7 | 2,01 | 1,02 |
| 50 000 | 485,6 | 66,5 | 52,2 | 5,00 | 2,50 |

- Le code porté (`matseg/calcul.py`) donne les mêmes étiquettes que le code d'origine, sur processeur comme sur GPU.
- Le temps est proportionnel au nombre de points. Extrapolé à 300 000 points, soit un point par pixel en d8, non
  mesuré : 49 minutes avec le code d'origine, 7 minutes porté sur ce PC, 30 s sur L40S.
- La T4 n'apporte rien : le calcul est en double précision, qu'elle traite mal. Prendre une L40S ou une A100.
- Les points sont traités par lots de 300 000 observations (`calcul.LOT`) : 1,7 Go de mémoire de GPU quelle que
  soit la densité.
- Le lanceur `modal_vitesse.py` n'envoie que le dossier `matseg/`. Les données passent par un Volume, sous forme
  d'extraits (`matseg.vitesse extraire`). Sous Git Bash, exporter `MSYS_NO_PATHCONV=1` avant `modal volume put`,
  sinon le chemin distant est converti en chemin Windows.
- La table des mesures se construit une fois par objet, sur processeur : 1 min 46 s pour 50 000 points en d8
  (`lego`), 2 min 56 s en d4 (`lego`), 3 min 44 s en d4 (`sneakers`).

Reste à faire pour tourner à pleine densité :

- **Table allégée.** Elle fait 3,3 Go pour 50 000 points, donc environ 20 Go pour 300 000. Elle garde des colonnes
  redondantes : `rvb_E` se déduit de `rvb` et de `E`. Le lancer de rayons reste sur processeur.
- **Regroupement et étiquetage.** Ils restent en numpy et scipy sur processeur : 12 s à 50 000 points pour la
  chaîne d'origine, 23 à 92 s pour l'étiquetage par énergie de la chaîne révisée.
- **Simple précision.** Elle rendrait la T4 utile, mais demande de vérifier les lobes les plus étroits.
