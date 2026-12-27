# Le nouveau simulateur

Lisible sans avoir rien suivi. Mission du 2026-12-26, fiches E076 à E084 de [`TRACKER.md`](TRACKER.md). Code dans `labo/sim2/`.

## En bref

Nous avons remplacé l'ancien simulateur par un vrai lancer de rayons sur carte graphique, et construit une usine à scènes autour.

- **Il peut remplacer Blender pour l'entraînement.** Deux réseaux nourris par lui seul valent ceux nourris par Blender, et commencent à découper `sneakers`, ce qu'aucun ne faisait.
- **Ses mesures valent celles de Blender.** Sur 15 scènes de contrôle, le réseau dessine les mêmes cartes sur notre scène que sur celle de Blender, aussi bien que si on refaisait le rendu Blender avec un autre tirage du hasard.
- **Il est 6,6 fois plus rapide** que la chaîne Blender sur les mêmes scènes, mesures comprises. En production, avec plus de vues, 2 900 scènes par heure.
- **Il est beaucoup plus varié** : 16 familles de scènes, 72 matières, 105 familles de reliefs et d'états fabriqués, 476 vraies textures libres, des chaussures.
- **Ce qui n'est pas atteint** : l'écart brut à Blender est divisé par 1,87 et non par 2, et les vraies mesures ne sont que 7 % mieux couvertes, loin des 10 à 20 % voulus.

**Quelques mots utiles.** Une scène *jumelle* est la même scène donnée à deux moteurs. Un *échantillon* est un rayon tiré au hasard dans un pixel : moins il y en a, plus l'image a du *grain*. Une *vue lue* est la photo que le réseau découpe, les autres vues l'aident. *t13*, *V*, *R1* et *R2* sont nos réseaux
d'avant : t13 et V n'ont appris que sur l'ancien simulateur, R1 et R2 aussi sur des scènes de Blender. L'*écart* mesure la différence entre ce que le réseau lit sur deux versions d'une scène. **1 est la distance typique entre deux matières à séparer.**

## Avant et après

![Mêmes scènes, trois moteurs](figures/sim2_jumelles.jpg)

*Les mêmes scènes dans l'ancien simulateur, le nouveau et Blender. En haut, l'intérieur d'une coupe de cuivre : l'ancien simulateur ne savait pas qu'un métal se reflète dans lui-même.*

![Vraies photos](figures/sim2_reel.jpg)

*Contre de vraies photos de MARTINE. La réflectance est réglée sur une partie des poses et des LED. Ces images-ci sont d'autres poses. Pour `rock`, la couleur de chaque point vient de la photo elle-même, avec la moitié des LED.*

## Les cinq objectifs

Les seuils ont été écrits et enregistrés avant toute mesure du nouveau moteur (fiche E076).

| Objectif | Avant | Après | Seuil | Verdict |
|---|---|---|---|---|
| 1. Écart à Blender divisé par 2, avec et sans le grain, 15 scènes de contrôle | 1,323 avec, 0,666 sans | 0,708 avec, **0,163** sans | 0,661 et 0,333 | **manqué de peu** : 1,87 fois avec le grain, 4,1 fois sans |
| 1, suite. Scènes devenues pires | | 0 sur 15 | 0 | atteint |
| 2. Accord entre les cartes du réseau sur les deux versions | 0,771 | **0,889** | 0,80 | atteint |
| 3. Scènes par heure, même machine, mêmes scènes | 506 (Blender) | **3 350** | 2 530 | atteint, 6,6 fois |
| 4. Familles de textures ou d'états, et de scènes | une dizaine, et non comptées | **105** fabriquées plus 476 vraies textures, et **16** | 40 et 12 | atteint |
| 4, suite. Distance des vraies mesures aux nôtres | 1 | 0,88 à 0,96 en médiane, 0,88 à 0,98 au neuvième décile | 0,90 et 0,80 | **manqué** |
| 5. Peut-il remplacer Blender ? | | voir dessous | | répondu |

Tous ces nombres sont pris au même réglage, celui de la production. À 256 échantillons, l'écart tombe à 0,633 et passe le seuil, mais on ne va plus que 1,8 fois plus vite que Blender. Un second rendu de Blender, avec un autre tirage, est lui-même à 0,772 de la référence, et l'accord de ses cartes vaut 0,889. Ces 15 scènes ont
été lues plusieurs fois, sans rien régler dessus.

**Où il remplace Blender pour fabriquer des mesures** : métaux, tissus, chaussures, petites pièces, blancs, vernis, velours, cire. Sur les creux aussi, avec une réserve : l'erreur y est divisée par 3,6, mais l'accord des cartes de t13 y baisse sur trois scènes. **Où il ne le remplace pas** :

- le verre épais, qui dévie la lumière. Notre verre laisse passer tout droit
- un relief qui bouge vraiment la surface. Comme dans nos scènes Blender, le relief fin n'est qu'une inclinaison
- la fumée, les liquides, les poils
- une très belle image. Nous ne calculons que ce que le réseau lit

## Comment ça marche

**L'idée.** Blender fabrique huit images entières, puis l'extraction n'en lit qu'une petite partie. Et à chaque rebond de lumière, il ne regarde qu'une LED sur trente. Notre traceur fait l'inverse :

- il ne suit que les pixels et les cellules que le réseau lira
- à chaque point touché, il allume **toutes** les LED à la fois. Trente-quatre échantillons donnent alors autant de mesures par LED que 1 024 dans Blender

Les matières reprennent les formules de Blender : reflet, diffus, vernis, velours, lumière qui entre sous la surface. Les rayons passent par les circuits dédiés de la carte graphique (OptiX, avec Mitsuba 3 et Dr.Jit).

**L'extraction** des vraies photos est refaite sur la carte graphique, pas à pas : mêmes cellules, mêmes ombres, mêmes drapeaux.

**Les défauts de prise de vue** entrent là où ils naissent : dans la LED, la caméra, le maillage donné ou le capteur.

## Les approches comparées

| Approche | Ce qu'on a essayé | Résultat | Verdict |
|---|---|---|---|
| Garder Blender, n'accélérer que l'extraction | 1 024, 256 et 64 échantillons sur six scènes | 3,7, 1,9 et 1,8 s de carte graphique par scène. Le reste est un coût fixe | 3 fois plus vite au mieux, avec bien plus de grain. Insuffisant |
| Corriger l'ancien simulateur avec un petit réseau | validé sur des scènes qu'il n'avait pas vues | erreur de 0,83 à 0,81, et 9 scènes sur 25 empirent | abandonné |
| Tracer deux couleurs et en déduire toutes les autres | diffus noir et clair, puis un calcul | 0,6 à 6 % d'erreur | marche. Utile pour recolorer des scènes déjà stockées |
| **Traceur aux seuls points utiles** | 40 scènes jumelles, sphères, `rock`, `moka_pot` | voir plus haut | **retenu** |

## La variété

| | Avant | Maintenant |
|---|---|---|
| Reliefs et états de surface | une dizaine | 105 familles fabriquées par le calcul, 476 textures réelles d'ambientCG et de Poly Haven en 105 familles, 500 imprimés |
| Un même matériau dans tous ses états | non | neuf, rayé, poli, usé, sale, touché, craquelé, taché d'eau |
| Chaussures | non | 162 vrais scans découpés en pièces, patrons de cordonnerie tracés dessus, et modèles inventés. 26 % des scènes |
| Autres objets | formes simples et maillages | 3 000 modèles libres, récipients, natures mortes, galets, plaques d'échantillons |
| Prise de vue | parfaite, ou presque | 4 à 32 vues, 14 à 40 LED, LED décalées et teintées, flou, bruit, maillage abîmé, photos manquantes |
| Pièges | recoloration | même matière en plusieurs couleurs, matières différentes de même couleur, damiers imprimés, métaux ternes, métaux qui se reflètent l'un dans l'autre |

**La preuve par les mesures est mitigée.** Pour chaque point de quatre objets réels, on cherche le point le plus proche dans nos scènes. Il est plus proche qu'avant sur les quatre, mais de 4 à 12 % seulement. Même chose pour `lego` et `sneakers`, regardés une seule fois à la fin (5 à 7 %).

Une analyse ajoutée après coup aide à le lire. Les six objets réels tombent à l'intérieur de nos scènes : `rock` et les sphères près du centre, `lego` un peu plus loin, `moka_pot` et `sneakers` au bord, comme une de nos scènes sur dix. Ce qui les éloigne : la teinte des reflets, et la lumière qui
rebondit dans les tissus blancs.

![Les 105 familles](figures/sim2_familles.jpg)

*Les 105 familles fabriquées par le calcul, à 0,3 mm par pixel. 82 laissent une trace nette à cette taille. Les autres sont locales, comme des rayures fines, ou presque lisses par nature.*

![Scènes au hasard](figures/sim2_hasard.jpg)

*Trente scènes tirées au hasard, sans tri. Pour chacune : toutes les LED, deux LED seules, et la vérité.*

![Chaussures](figures/sim2_chaussures.jpg)

*À gauche de chaque paire, le scan d'origine. À droite, les pièces.*

**La règle de vérité.** Une matière est une substance. Un métal, un bois, un cuir, une pierre ou une céramique garde son étiquette brut, poli, rayé, usé ou sale, même avec une limite nette. Deux matières ne sont mises dans une même scène que si leur reflet ou leur
trame diffère plus que ce qu'un état peut changer. Sans cela, deux scènes aux mêmes mesures auraient des réponses opposées. L'usine refuse une scène qui ne respecte pas cette règle.

## Ce qu'on a découvert en route

1. **Blender mélangeait des scènes.** Quand un même Blender enchaîne plusieurs scènes, il garde parfois une lampe ou une matière de la précédente. Une scène a perdu 25 % de sa lumière. Nos 3 948 scènes tracées d'avant (celles qui ont entraîné R1 et R2) sont rendues ainsi : une part inconnue
   est fausse. Corrigé dans `labo/trace/rendre.py`.
2. **Le réseau est sensible au seul grain du rendu.** Deux rendus Blender de la même scène, avec deux graines, donnent des cartes qui ne s'accordent qu'à 0,85 à 0,92.
3. **Le grain peut trahir la matière.** Le métal simulé grésille plus qu'une vraie photo. Un réseau pourrait apprendre ce raccourci. On trace donc trois fois plus d'échantillons sur le métal.
4. **Les vraies matières ont souvent deux reflets superposés** : un fin, posé sur un large. Le réglage le trouve sur la sphère mate, `rock` et presque toutes les pièces de `moka_pot`, pas nettement sur la sphère brillante. L'ancienne loi en tirait rarement.
5. **Un même aluminium peut renvoyer 2,6 fois plus ici que là** : 0,36 à 0,57 sur le corps, le couvercle, la bague et la charnière de `moka_pot`, 0,98 sur ses nervures. Le simulateur ne fait donc plus de deux métaux gris deux matières.
6. **Même une boule mate n'est pas parfaite.** À 3 % près en intensité, ses mesures restent loin de celles de la vraie photo, car certaines amplifient de toutes petites erreurs. Seuls des défauts tirés au hasard peuvent couvrir cela.

## Les échecs, et ce qui reste faux

- **Couverture du réel** : objectif manqué, voir plus haut.
- **Écart brut** : 1,87 fois moins et non 2 au réglage de la production. Le seuil n'est passé qu'à un réglage trop lent.
- **Notre réplique de `moka_pot` reste imparfaite** : 20 à 22 % d'erreur en intensité, contre 37 à 44 % avec l'ancien simulateur. Dans les mesures que lit le réseau, le gain n'est que de 7 à 10 %. Ses coulures et ses taches manquent, chaque panneau y est uniforme.
- **Une règle de vérité était fausse** jusqu'à la fin de la nuit : deux aciers de brillance très différente pouvaient compter pour deux matières. Trouvé par un relecteur neuf, corrigé. Le lot témoin, fait avant, contient une scène touchée sur 1 000.
- **Pas de verre épais, pas de feuilles, pas de liquides.** Le verre fin existe, sans déviation.
- **Des scènes parfois absurdes** : une pelle rayée, une plante à deux matières. C'est voulu, le réseau ne doit pas deviner la matière d'après l'objet. Mais certaines découpes en bandes ne ressemblent à rien de réel.
- **La correction de l'ancien simulateur par un petit réseau** : essayée, abandonnée.
- **Rien n'a tourné sur Vulcan.** Le script est prêt, jamais essayé.
- **Une imprudence** : une planche de vérification m'a montré trois scènes de contrôle avant l'heure, sans leurs mesures. C'est noté dans E076.

## Refaire, produire, stocker

```bash
python -m labo.sim2.modeles ~/s/glb --n 3000                 # modèles 3D libres, licences relues
python -m labo.sim2.textures cataloguer                      # 476 textures CC0
python -m labo.sim2.banque && python -m labo.sim2.banque --imprimes 500
python -m labo.sim2.chaussures preparer ~/s/chaussures
python -m labo.sim2.produire ~/s/lot --graines 1000-1999     # des scènes
python -m labo.sim2.refaire ~/s/lot --n 20                   # les refait depuis leur seule recette et compare
python -m labo.sim2.planche ~/s/p.jpg --graines 0-29         # planche au hasard
```

Vingt scènes refaites depuis leur recette seule ont donné les mêmes étiquettes, les mêmes points et le même masque, vingt fois sur vingt. Les mesures sont les mêmes à un arrondi près, sauf sur quelques cellules isolées. Il faut `OMP_NUM_THREADS=1`, et le commit écrit dans la recette.

| Ce qu'on garde | Par scène | Pour 30 000 scènes | Ce qu'on peut encore changer |
|---|---|---|---|
| la recette | 0,8 Ko | 25 Mo | tout |
| les mesures avant descripteurs | 19 Mo par vue lue | 1,1 To à deux vues | les descripteurs et le réseau |
| la lecture d'entraînement | 6,6 Mo par vue lue | 390 Go à deux vues | le réseau |

**Conseil : ne garder que les recettes**, et refaire les scènes quand il le faut. 30 000 scènes demandent environ dix heures d'une L40S.

Rien ne dépend d'un chemin fixe : `SIM2` et `TEXTURES` donnent les dossiers. Sur Vulcan, télécharger d'abord depuis le nœud de connexion.

## Le nouveau réseau

Deux réseaux ont été entraînés 2 h 40 et 2 h 19 sur les seules scènes du nouveau simulateur, 1 000 chacun, sans une image de Blender ni de l'ancien simulateur. N2 diffère de N par le tirage au sort, par le lot, et par la règle corrigée des métaux.

| Accord avec la vérité, 1 est parfait | 12 objets de synthèse jamais vus | les mêmes sans la théière | nombre de matières juste |
|---|---|---|---|
| t13, le point de départ | 0,822 | 0,829 | 49 % |
| V, ancien simulateur seul | 0,857 | 0,878 | 39 % |
| R1 et R2 ensemble, avec 3 948 scènes de Blender | 0,902 | 0,893 | 49 % |
| **N**, nouveau simulateur seul | 0,911 | 0,915 | 50 % |
| **N2**, nouveau simulateur seul | 0,874 | 0,908 | 57 % |
| **N et N2 ensemble** | **0,915** | **0,930** | 45 % |

**Ce que cela prouve, et ce que cela ne prouve pas.**

- Le nouveau simulateur suffit à entraîner un réseau aussi bon que ceux nourris par Blender.
- Un avantage sur l'ancien simulateur est probable, pas établi. N le dépasse de 0,054, au-dessus du seuil de 0,02 fixé d'avance. N2 de 0,017, juste en dessous. Une seule théière, que chaque réseau coupe ou réunit au hasard, fait toute la différence entre les deux.
- La moyenne des deux n'était pas prévue au départ. Elle est donnée après coup.

![Vraies photos](figures/sim2_vrais.jpg)

*De vraies photos. `sneakers` et `lego` n'ont servi à rien régler. Une couleur est une matière trouvée.*

- **`sneakers`** : les réseaux d'avant n'y voyaient presque qu'une matière. N, et les deux ensemble, y séparent la toile, les renforts autour des lacets, la bande lisse de la languette, la semelle et la doublure. Les lacets restent avec la toile. C'est la première fois qu'un de nos réseaux découpe cette chaussure. Personne ne peut encore dire à quel point c'est juste, faute d'annotation sûre.
- **`lego`** : un seul plastique en vingt couleurs et des vitres, à presque toutes les poses.
- **`moka_pot`** : la poignée noire se sépare enfin de l'aluminium, à cinq ou six poses sur sept, contre deux pour V et R1. La règle corrigée semble avoir servi : N2 ne coupe presque plus l'aluminium. t13 reste le plus stable sur cet objet.
- **Le défaut qui reste** : les cartes changent beaucoup d'une pose à l'autre.

## La suite proposée

Pour le but de départ, segmenter seul un objet réel :

1. **Annoter deux ou trois vrais objets**, dont `sneakers`. Sans cela, plus aucun progrès sur le réel ne peut être mesuré.
2. **Fabriquer 10 000 à 30 000 scènes sur Vulcan** (3 h 30 à 10 h 30 d'une carte) et entraîner trois réseaux plus longtemps. Nos deux réseaux ont relu 55 fois les mêmes 1 000 scènes : c'est le frein le plus probable.
3. **Une seule carte par objet**, en réunissant les poses, puisque les cartes changent encore d'une vue à l'autre.
4. **Rapprocher encore les scènes du réel** : métaux tachés, lumière dans les tissus blancs, teinte des reflets.
5. **Valider la règle** : un plastique poli et un plastique mat comptent pour deux matières, deux métaux gris pour une seule. Est-ce bien ce que veut le groupe ?

## Sources et licences

- Formules et tables d'albédo : Cycles 5.2 (Apache-2.0), https://github.com/blender/cycles. Diffus EON : https://jcgt.org/published/0014/01/06/paper.pdf
- Lancer de rayons : Mitsuba 3 et Dr.Jit (BSD-3), https://github.com/mitsuba-renderer/mitsuba3
- Textures : ambientCG et Poly Haven, CC0. Scans de chaussures : Google Scanned Objects, CC BY 4.0, https://arxiv.org/abs/2204.11918. Modèles : Objaverse 1.0, seulement CC BY et CC0, chacun cité dans `ATTRIBUTIONS.csv`
- Idées de variété : PS-Mix et SDM-UniPS (https://arxiv.org/abs/2303.15724), LINO-UniPS et PS-Verse (https://arxiv.org/abs/2506.18882), MatSeg (https://arxiv.org/abs/2403.03309), SAMa (chaque matière apparaît plusieurs fois)
- États de surface : OpenPBR pour la poussière et l'humidité, Bosch 2004 pour les rayures, SYNOSIS pour l'usinage
- Tout est sur le dépôt de données public, dossier [`simulateur-e076/`](https://huggingface.co/datasets/Xelema/materials-segmentation/tree/main/simulateur-e076)

## Coût

13,95 € HT sur 40 permis : une L40S d'OVHcloud pendant 9,97 heures, calculé sur la durée. Rien sur Modal. La machine est supprimée, vérifié par l'API.

## Seconde nuit

Du 2026-12-26 au 27, fiches E085 à E094 du [suivi](TRACKER.md) et [`BILAN_NUIT2.md`](BILAN_NUIT2.md). Les chiffres ci-dessus sont ceux de la première.

- Loi v2 (par défaut dans `produire.py`) : 40 % de scènes en vraies pièces, métaux à leur vrai niveau, états, couleur liée à l'emplacement. L'ancienne loi se refait à l'identique.
- Couverture : `moka_pot` à -10 %, sphère mate à +5 %, critère manqué.
- Métaux : une réplique de `moka_pot` les montrait environ deux fois trop sombres (E087). Le grain ne trompe pas le réseau, seule la stratification est gardée (E088).
- Production environ 1,38 fois plus rapide. 9 973 scènes à trois lectures, 10 000 recettes, 500 scènes et les contrôles sur le dépôt de données, dossier `surface-e085/` (9,7 Go). Cinq scènes sur cinq se refont à l'identique.
- De 1 000 à 10 000 scènes, les trois objets réels de développement passent de 0,49 à 0,64 (P1) et 0,61 (P2) par vue. À 1 000 scènes, la nouvelle loi vaut l'ancienne. 10 000 scènes de l'ancienne loi n'ont pas été essayées.
- `sneakers` et `minotaur` ne progressent pas. Des scènes très sombres comblent le manque en simulation, pas sur la photo (E093).
- Coût : 20,14 € HT, une L40S pendant 14 h 23 (calculé sur la durée). Machine supprimée.
