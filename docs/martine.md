# MARTINE : données téléchargées, conventions et pièges

Relevé du 2026-12-11 sur le PC de développement, dans `MATERIALS_SEG_DATA/martine/` (sur ce PC,
`D:/materials-seg-data/martine/`). Les faits viennent des fichiers eux-mêmes et des README fournis avec les données.
Ce qui a été mesuré par le groupe est signalé. Le format complet du jeu est décrit dans `docs/DATA_FORMAT.md`,
copié à côté des données. La présentation générale de MARTINE est dans `PROJET.md`.

## Ce qui est téléchargé : 21,5 Go

| Élément | Contenu | Taille |
|---|---|---|
| `lego/mvps/d4` | 84 poses × 30 LED, 2 520 images EXR en 2 392 × 1 594, 84 images noires, masques, `sfm.json` | 3,2 Go |
| `lego/mvps/d8` | les mêmes en 1 196 × 797 | 890 Mo |
| `lego/mvs/d4` et `d8` | 84 vues sous une seule lumière | 116 Mo |
| `lego/gt` | maillage scanné `gt.ply`, 7,2 millions de points de référence, attributs, masques de propriétés | 781 Mo |
| `sneakers/mvps/d4` | 84 poses × 30 LED, 2 520 images EXR en 2 392 × 1 594, 84 images noires | 7,3 Go |
| `sneakers/mvs/d4` | 84 vues sous une seule lumière | 220 Mo |
| `sneakers/gt` | maillage scanné, 15,9 millions de points de référence, attributs, masques | 2,0 Go |
| `calibration/lights` | `anisotropic.json` (recommandé), `isotropic.json`, README, schéma des LED | 168 Ko |
| `calibration/spheres/lambertian` | sphère mate, 20 vues × 30 LED en pleine résolution, images noires, masques, `sphere.json` | 3,5 Go |
| `calibration/spheres/specular` | sphère brillante, même contenu | 3,5 Go |
| `calibration/color_checker` | mire de couleur, deux images développées | 16 Mo |
| `docs/` | `DATA_FORMAT.md`, `mvps_led_exclusions.json` | 16 Ko |

Non téléchargé : les 26 autres objets, et les résolutions d1 et d2 des objets.

### Ce que disent les vérités terrain (mesuré)

| | `lego` | `sneakers` |
|---|---|---|
| Vues qui voient un point, en médiane | 39 sur 84 | 39 sur 84 |
| Points jamais vus | aucun | aucun |
| Masques de propriétés fournis | `specular` 45,8 %, `transparent` 11,4 % | `lambertian` 44,1 %, `excluded` 5,5 % |
| Images noires propres à l'objet | LED 23 à la pose 69, LED 26 aux poses 34 et 72 | aucune |

Les masques ne sont pas les mêmes d'un objet à l'autre : `lego` n'a pas de masque « lambertien », `sneakers` n'a ni
« spéculaire » ni « transparent ». Un test de pureté contre ces masques ne vaut donc que là où ils existent.

## Conventions à retenir

- **Caméras** : `sfm.json` d'AliceVision, sténopé, images sans distorsion. Repère caméra : x à droite, y vers le
  bas, z vers l'avant. `X_cam = Rᵀ (X − C)`, avec `R` la rotation de la pose (caméra vers monde, rangée ligne par
  ligne) et `C` son centre, en mm.
- **Maillage** : `gt.ply` est dans le repère de `sfm.json` à `W = diag(1, −1, −1)` près. Pour utiliser les caméras
  avec le maillage : `C' = W C` et `R' = W R`.
- **LED** : positions dans le repère de la caméra, en mm, les mêmes pour tous les objets et toutes les poses.
  `leds[LL]` éclaire `lighting_LL.exr`, indices à partir de 0. Une LED dans le repère du maillage :
  `X_gt = W (C + R · S_cam)`.
- **Modèle d'une LED** (anisotrope, recommandé) : `I = albédo · I0 · max(0, a·(−l))^mu · max(0, n·l) / d²`, avec
  `l` la direction du point vers la LED, `d` leur distance et `a` l'axe de la LED. `l` et `d` se calculent par
  point : les LED sont à 200 à 450 mm de l'axe optique et à environ 0,75 m des objets.
- **Intensités** : `I0` est relatif. Les 30 valeurs partagent une échelle commune arbitraire, seuls leurs rapports
  ont un sens.
- **Image noire** : `dark/pose_KK.exr` n'est pas soustraite des images. C'est à nous de le faire.
- **Exposition** : f/20, 1 s, 100 ISO, pour toutes les images de `lego` et de `sneakers` (lu dans `sfm.json`) comme
  pour les sphères (README). Les mesures sont donc comparables entre poses, entre ces objets et avec les sphères.
- **Disposition des LED** (mesuré sur la calibration) : trois anneaux de 10 LED, à environ 18°, 32° et 44° de l'axe
  de visée pour un objet à 700 mm. Les LED tirent anneau par anneau, par pas de 36°.

## Pièges

- **LED 24 et 25.** À ne pas utiliser aux 40 poses listées dans `mvps_led_exclusions.json` (caméra à moins de 41°
  au-dessus du plateau). Selon la documentation, elles y sont noires à 30 poses environ et faiblement allumées dans
  une zone de transition, ce qui explique les deux chiffres qu'elle donne. Aux autres poses, la LED 24 reste plus sombre et plus jaune que les autres,
  avec un `I0` à environ 57 % de la médiane.
- **Images noires par objet.** Liste dans le même fichier, sous `per_object`. Elle vaut pour toutes les résolutions.
- **Repère de la calibration.** Il diffère de celui de chaque objet d'environ 1° (focale estimée à 10 898 pixels
  pour la calibration contre 11 130 à 11 250 pour les objets). C'est du même ordre que la précision de la
  calibration : 0,63° d'erreur de normale sur la sphère brillante pour le modèle anisotrope, 1,82° pour l'isotrope.
  Les positions des LED ont un résidu médian de 2,0 mm.
- **Sphères.**
  - Pleine résolution seulement (9 568 × 6 376). À réduire nous-mêmes avant usage.
  - Leur `sfm.json` est en unités arbitraires, pas en mm. L'échelle vient du rayon nominal : 547,59 mm par unité
    (README de la calibration des LED).
  - La sphère est posée hors du centre du plateau, sur un support noir.
  - Le rapport des rayons ajustés (1,019) ne colle pas au rapport nominal (1,005) : le bord des sphères est sombre,
    le rayon peut être faux de quelques pixels.
  - La sphère mate est imprimée en 3D (60,5 mm), la brillante est une boule de billard vernie (60,2 mm).
- **Mire de couleur.** Deux images PNG 8 bits déjà développées, sans réglages connus. Celle sous les LED est prise
  sous une seule LED non identifiée et tire fortement sur le vert, sans qu'on sache si cela vient de la LED ou du
  développement. Elle ne peut pas servir de référence pour la couleur des LED.
- **Fond des images.** Noirci au-delà d'une marge autour du masque : 18 pixels en d8, 37 en d4.
- **Focale.** Elle diffère un peu d'un objet à l'autre (41,79 mm pour `lego`, 42,22 mm pour `sneakers`) : toujours
  lire le `sfm.json` de l'objet.

## À quoi sert chaque élément dans la proposition de méthode

| Élément | Usage (étapes de `docs/proposition-methode.md`) |
|---|---|
| Calibration des LED, maillage et caméras de `lego` | Mesures par point. Étape A (ce que le dôme distingue) et étape B (matériaux pièges simulés) |
| Images de `lego`, d8 pour prototyper, d4 ensuite | Étape C : ajustement physique sur le réel. Les briques opaques de toutes couleurs doivent former un groupe, les pièces transparentes sortir « hors modèle » (masque `transparent` pour le vérifier) |
| Sphères mate et brillante | Étape C : deux objets réels à forme et matériau connus. Séparer mat et brillant, et regarder ce que le modèle n'explique pas sur la sphère mate (S12) |
| `sneakers` | Second objet, à plusieurs matériaux, candidat à l'annotation à la main (Q11, Q12) |
| `mvps_led_exclusions.json` | Mesures à écarter |

Supposition à vérifier : la couleur des LED, utile pour distinguer un métal d'un diélectrique, pourrait se mesurer
sur les reflets de la sphère brillante, puisque la mire de couleur ne le permet pas.
