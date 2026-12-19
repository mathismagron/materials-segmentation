# S30. Manifeste du lot synthétique réservé

2026-12-15 · Écrit avant tout calcul de la série S30, en application du
[plan S30](plan-s30-idees-mathis.md#jeux-de-données-et-séparation-des-essais).
Aucune scène de ce lot n'a été rendue ni consultée à la date du commit qui l'introduit.
Les fiches E076 à E082 du [suivi](TRACKER.md#expériences) renvoient ici pour les lots et les graines.

Ce document est une proposition expérimentale. Les valeurs réservées ci-dessous ont été
choisies pour ne recouvrir aucune configuration déjà rendue dans les essais E069 à E075b.
Elles n'ont pas été vérifiées par un rendu, par construction. Les points à confirmer avec
Mathis sont listés à la fin.

## Règles du lot

1. **Deux lots seulement.** Toute scène synthétique de S30 appartient soit au développement,
   soit au lot réservé décrit ici. Une scène absente des deux tableaux n'est pas utilisable
   avant d'avoir été ajoutée au développement par un commit.
2. **Unité de séparation.** Une géométrie réservée, avec toutes ses recolorations, poses,
   résolutions, densités et répétitions de bruit, reste dans le lot réservé. Une valeur
   réservée (période, orientation, phase, position d'inclusion, couple de finitions,
   dispositif) ne sert à aucune scène de développement, même sur une autre géométrie.
3. **Fermeture.** Aucune scène du lot n'est rendue, affichée ou notée avant le gel d'E081.
   Le code de S30 se teste uniquement sur les paramètres de développement. Un test
   automatique peut vérifier que le manifeste se lit et qu'aucune valeur réservée
   n'apparaît dans les configurations de développement, sans rendre de scène.
4. **Ouverture unique.** Le lot s'ouvre une fois, dans E081, après le commit qui gèle la
   candidate, les témoins, les seuils et la règle de notation. Le commit du gel est noté
   dans la fiche avant la première lecture.
5. **Contamination.** Si une scène du lot est consultée pour modifier la méthode, ou rendue
   avant le gel, tout le lot rejoint le développement. Il faut alors écrire un nouveau lot
   avec un nouveau bloc de graines avant toute nouvelle sélection. L'incident est noté dans
   le journal du suivi.
6. **Production séparée de la notation.** Les cartes sont écrites sous `runs/E081/reserve/`
   avant que le script de notation ne lise les références.
7. **Aucun nombre de matériaux.** Les chaînes évaluées ne reçoivent ni K, ni frontière,
   ni masque de matière. Les références servent seulement à la notation.

## Graines

Les graines du lot réservé forment le bloc 30001 à 30999, que S29 et les essais
antérieurs n'utilisent pas. Les essais de développement prennent le bloc de leur numéro
(E076 utilise 7601 à 7699, et ainsi de suite jusqu'à E082 avec 8201 à 8299).

| Usage | Lot réservé | Règle |
|---|---|---|
| Tirage des points, géométries C (1 800 points) | R0 30001, R1 30002, R2 30003, R3 30004 | Un tirage par géométrie, partagé par toutes les variantes |
| Tirage des points, inclusions (3 000 points) | R1 30012, R2 30013 | Idem |
| Bruit des acquisitions | 30110, 30120, 30130 | Trois répétitions par configuration, mêmes graines pour toutes les variantes |
| Bruit de l'acquisition de type A2 | graine du bruit + 50 000 | Voir ci-dessous |
| Partages des poses en deux moitiés | 30301, 30302, 30303 | Appariés avec les trois graines de bruit, dans cet ordre |
| Champ d'erreur des normales | aucune | Champ déterministe d'E069, inchangé |

Les simulateurs actuels tirent le bruit de A2 avec la graine + 1 (surfaces d'E069) ou
la graine + 100 (plaques d'E074). Avec trois graines voisines, ces règles feraient
partager un même tirage de bruit à deux acquisitions censées être indépendantes. Par
exemple 7401 + 100 donne 7501, graine déjà prise par E075. Le code de S30 passe donc la
graine de A2 en paramètre explicite, égale à la graine du bruit + 50 000. Les rejeux
d'E069 à E075 gardent leur ancienne règle.

## Supports de simulation

- **Support C, surfaces.** Simulateur d'E069 (`matseg/courbes_s29.py`) : carreau de
  96 × 96 mm vu de 24 poses en calotte, 30 LED proches par pose, visibilité et ombres
  analytiques, Fresnel de Schlick à F0 = 0,04, lobe GGX. Condition principale `large`
  (élévation minimale 18°, erreur de normale 1,5°, bruit, plafond 0,65). Condition
  `ideal` en diagnostic, rapportée à part.
- **Support P, plaques.** Simulateur d'E074 (`matseg/trame_s29.py`) : plaque lambertienne
  de 48 × 24 mm, vue orthographique, 30 LED directionnelles, pas de 0,25 et 0,50 mm,
  bruit comme en E074.
- Les géométries à arêtes, les décors fins, les orientations obliques, les métaux et le
  dispositif réservé demandent du code nouveau. Il s'écrit et se teste sur les
  équivalents de développement listés ci-dessous.

## Développement

Tout ce qui a été rendu en S27 à S29 est du développement, y compris les anciennes
réserves déjà ouvertes (cas réservés d'E061e, périodes de 1,6 et 2,4 mm d'E074b, grille
d'E074c).

| Famille | Scènes de développement | Graines déjà utilisées |
|---|---|---|
| Surfaces courbes | Cuvette (0,012, 0,010) et selle (0,014, −0,009), 1 800 points | 6901 (points), 6902 (bruit), 7501 à 7503 (E075) |
| Finitions | Diélectriques α = 0,08 et 0,34, frontière `x + 8 cos(y/14) > 0` | E069 |
| Peintures | A (`y > 0,2 x`), B (`sin((x+y)/9) > 0`), gris 0,38, A2 | E069 |
| Inclusions | Centre (6, −9), 9, 30, 90 et 300 points sur 3 000, deux sens | 7301 à 7304, 7311 à 7314 |
| Rugosité continue | α de 0,08 à 0,34 selon x | E073 |
| Secteurs de vues | Azimuts ±25° autour de 0° et 180°, 12 poses chacun à 38° | 7501 à 7503 |
| Plaques | Périodes lentes 16 et 24 mm, fines 1,6, 2 et 2,4 mm, pentes 2°, 3,5° et 7°, phases 0 à 2,8 radians, orientations 0°, 30° (vue en E077a) et 90°, dômes `serre` et `ouvert` | 7401 à 7403, 7411 à 7413, 7421, 7701 à 7703, 7711 à 7713, 7721 à 7723 (E077a), 7901 à 7903 (E079) |
| Nouvelles géométries de développement | Plan horizontal D0 et toit symétrique D3 (deux pans à 20°, arête selon y). Prévues pour E079, non utilisées : E079 n'emploie que la cuvette et la selle | Aucune graine consommée. 7921 et 7922 restent réservées à leur tirage futur |
| Pièces disjointes | Deux disques de 9 mm de rayon en (−15, −15) et (15, 15), sur cuvette et selle | Bruit de l'essai qui les utilise |
| Métaux | Or et acier d'E012 | E012 |

Un nouvel essai de développement ajoute ses scènes à ce tableau dans sa fiche, avec
ses graines, avant de les rendre.

## Lot réservé

### Géométries et dispositif réservés

| Code | Support | Définition |
|---|---|---|
| R0 | C | Plan incliné de 15°, normale vers l'azimut 40°. Lisse |
| R1 | C | Dôme convexe, courbures (−0,011, −0,013) |
| R2 | C | Gouttière, courbures (0,017, 0,002) |
| R3 | C | Toit asymétrique, pans à 28° et 12°, arête orientée à 35° de x, chanfrein de 4 mm. Convexe, donc sans ombre propre entre pans |
| CR | C | Calotte réservée : 28 poses, élévation de 24° à 80°, LED sur trois cercles de 150, 300 et 450 mm, phases décalées de 0,4 par cercle. Utilisée seulement par la famille F10 |
| PR | P | Dôme de plaque réservé : élévations 14°, 32° et 52°, azimuts décalés de 0,4 × π/5 par cercle |

### Valeurs réservées

| Grandeur | Valeurs réservées | Valeurs de développement à ne pas réutiliser |
|---|---|---|
| Couples de finitions diélectriques | (0,06, 0,30) fort, (0,10, 0,20) moyen, (0,14, 0,20) faible | (0,08, 0,34) |
| Trio de finitions | 0,06, 0,16, 0,34 avec F0 = 0,04 | (0,08, 0,34) |
| Finitions uniformes | 0,06 et 0,22 | 0,08 et 0,34 |
| Frontière de matière | `0,866 x + 0,5 y + 6 sin(x/11) > 4` | `x + 8 cos(y/14) > 0`, `x = 0`, `y = 0` |
| Peintures | C : damier de 4 couleurs, pas de 7 mm, tourné de 20°. D : 3 couleurs en bandes de 12 mm, à 75°. Gris 0,30. C2 : C avec bruit renouvelé | A, B, gris 0,38, A2 |
| Décalage des contours couleur et matière | Translation de 6 mm selon la normale à la frontière | aucun |
| Croisement | Contour de couleur tourné de 90° autour du centre du carreau | aucun |
| Inclusions | R1 en (−18, 21), R2 en (27, 8), mêmes effectifs 9, 30, 90 et 300 points | (6, −9) |
| Pièces disjointes | Disques de 8 mm de rayon en (−22, 15) et (24, −18) | (−15, −15), (15, 15) |
| Gradient de rugosité | α de 0,06 à 0,30, radial sur R1, selon y sur R2, selon la diagonale sur R3 | Selon x, 0,08 à 0,34 |
| Périodes de plaque | Fines 1,2 et 3,2 mm, lente 20 mm | 1,6, 2, 2,4, 16 et 24 mm |
| Orientations de plaque | 30° et 120° | 0° et 90° |
| Phases relatives motif et relief | 0,35 et 1,75 radian | 0, 0,7, 1,4, 2,1 et 2,8 |
| Pente maximale de plaque | 5° | 2°, 3,5° et 7° |
| Décor imprimé fin | Bandes de 0,9 mm et de 4 mm, à 30°, contraste 0,12 et 0,68 | Bandes `v > 0` et `cos(π v) > 0`, 0,08 et 0,72 |
| Métaux | Acier et cuivre polis, α = 0,12 | Or et acier d'E012 |

### Familles et nombre de cas

Un cas est une géométrie, des matériaux, une condition et une graine de bruit. Il réunit
plusieurs acquisitions qui ne diffèrent que par la peinture ou le bruit renouvelé.

| Famille | Cas indispensable du plan | Support et géométries | Facteurs croisés | Acquisitions par cas | Cas |
|---|---|---|---|---|---|
| F1 | Plastique multicolore, décor grossier. Même matière lisse, courbe puis à arêtes | C, R0 à R3 | 4 géométries × 2 finitions uniformes × 3 graines | C, D, gris, C2 | 24 |
| F2 | Plastique multicolore, décor imprimé fin | P, PR | Plaque lisse ou à trame uniforme de 1,2 mm × 2 décors × 2 pas × 3 graines | décor, gris, décor A2 | 24 |
| F3 | Deux finitions de même couleur, contraste variable | C, R1 à R3 | 3 géométries × 3 couples × 3 graines | coïncident, décalé, croisé, gris, A2 | 27 |
| F4 | Trois zones de couleur croisées avec trois matières | C, R1 à R3 | 3 géométries × trio × 3 graines | croisé, coïncident, gris, A2 | 9 |
| F5 | Motif peint et relief de mêmes orientation et période | P, PR | 2 périodes fines × 2 orientations × 2 pas × 3 graines, puis 9 scènes (ci-dessous) | une par scène, plus A2 | 216 |
| F6 | Deux pièces disjointes de même matière | C, R1 et R2 | 2 géométries × 2 sens (disques mats sur fond brillant ou l'inverse, couple fort) × 3 graines | C, gris, C2 | 12 |
| F7 | Inclusions de 0,3 %, 1 %, 3 % et 10 % | C à 3 000 points, R1 et R2 | 2 géométries × 4 tailles × 2 sens (couple fort) × 3 graines | C, gris, C2 | 48 |
| F8 | Rugosité qui varie continûment | C, R1 à R3 | 3 géométries × 3 graines | C, gris, C2 | 9 |
| F9 | Série distincte, deux métaux de reflets différents | C, R1 et R2 | 2 géométries × 3 graines | C, gris, C2 (diffus seul repeint, reflet conservé) | 6 |
| F10 | Dispositif réservé (P8) | C sous CR, R1 | 3 couples × 3 graines | coïncident, gris, A2 | 9 |

Les neuf scènes de F5, pour chaque combinaison de période, orientation, pas et graine :
lisse unie, lisse imprimée, en relief unie, en relief imprimée aux deux phases,
frontière où seule la peinture change aux deux phases, frontière où seul le relief change
aux deux phases. La lente de 20 mm porte une pente de 5° sur toute la plaque dans les
scènes en relief.

Total : 384 cas. F1 à F8 forment le classement principal, chaque famille pesant autant
dans la moyenne. F9 et F10 sont rapportées à part. Les cas à la condition `ideal` ne sont
pas comptés : ils servent au diagnostic, sur les mêmes graines, après la notation principale.

## Données réelles réservées

Le lot réservé MARTINE reste celui de S29 : `plate` et `straw_hat` en d8. Il ne s'ouvre
que dans E082, après le gel d'E081 et la double relecture des références (fiche E082).
Aucune note de validation tant que la double relecture n'est pas faite. Leurs labels sont en
version 1 (`labels-v4`) depuis le 2026-12-16, relus par un seul membre du groupe, gardés
sans correction.

## Points à confirmer avec Mathis

1. **Dispositif réservé d'E077.** Le plan demande à E077 de rejouer « un dispositif
   réservé ». Le dôme PR doit rester fermé jusqu'à E081. Proposition : E077 utilise un
   troisième dôme interne, D77 (élévations 18°, 36° et 55°, décalage 0,15 × π/5), qui
   rejoint le développement dès sa lecture. PR reste intact.
2. **Taille du lot.** 384 cas, dont 216 plaques peu coûteuses. Le temps de rendu des
   surfaces n'a pas été mesuré pour les nouvelles géométries. À relever en développement
   avant le gel, et réduire le nombre de graines plutôt que de familles si besoin.
3. **Métaux.** F9 demande un modèle de métal dans le simulateur de surfaces. À retirer
   du lot si ce code n'est pas prêt au gel, en le notant ici avant l'ouverture.
4. **Règle de A2.** Graine + 50 000 pour tout le code nouveau de S30.
5. **Orientation 30° déjà vue.** L'essai exploratoire E077a (2026-12-15, [bilan](impression-et-relief-e077a.md))
   a rendu et lu des plaques d'impression et de relief à 30°, avec les périodes 1,6, 2 et 2,4 mm,
   des pentes de 3,5° et 7°, les dômes `serre` et `ouvert` et les graines 7701 à 7703, 7711 à 7713
   et 7721 à 7723. Aucun cas du lot réservé n'a été rendu (ni périodes 1,2 et 3,2 mm, ni pente de 5°,
   ni dôme PR, ni graine du bloc 30001 à 30999). Mais la valeur 30° n'est plus inédite pour les
   plaques. Proposition : la remplacer par une autre orientation, par exemple 60°, avant le gel.
   À trancher avec Mathis.
