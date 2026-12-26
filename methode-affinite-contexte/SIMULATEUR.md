# Le nouveau simulateur

Lisible sans avoir rien suivi. Mission de nuit du 2026-12-26, fiches E076 à E084 de [`TRACKER.md`](TRACKER.md). Code dans `labo/sim2/`.

## En bref

Nous avons remplacé l'ancien simulateur par un vrai lancer de rayons sur carte graphique, et construit une usine à scènes autour.

- **Il peut remplacer Blender pour fabriquer des scènes d'entraînement.** Il est plus près d'un Blender très soigné que ne l'est un second rendu de Blender à notre qualité habituelle.
- **Il est 6,6 fois plus rapide** que la chaîne Blender, mesures comprises : 2 900 scènes par heure en production, avec quatre vues lues par scène.
- **Il est beaucoup plus varié** : 16 familles de scènes, 73 matières, 105 familles de reliefs et d'états fabriqués, 476 vraies textures libres, des chaussures.
- **Ce qui n'est pas atteint** : les vraies mesures ne sont que 7 % mieux couvertes, loin des 10 à 20 % voulus. Et la division par 2 de l'écart brut demande quatre fois plus d'échantillons que le réglage de production.

## Avant et après

![Mêmes scènes, trois moteurs](figures/sim2_jumelles.jpg)

*Les mêmes scènes dans l'ancien simulateur, le nouveau et Blender. En haut, l'intérieur d'une coupe de cuivre : l'ancien simulateur ne savait pas qu'un métal se reflète dans lui-même.*

![Vraies photos](figures/sim2_reel.jpg)

*Contre de vraies photos de MARTINE. La réflectance est réglée sur une partie des poses et des LED. Ces images-ci sont d'autres poses.*

## Les cinq objectifs

Les seuils ont été écrits et enregistrés avant toute mesure du nouveau moteur (fiche E076).

| Objectif | Avant | Après | Seuil | Verdict |
|---|---|---|---|---|
| 1. Écart à Blender, 15 scènes de contrôle | 1,323 | 0,737 en production, 0,676 à 128 échantillons, **0,633** à 256 | 0,661 | **atteint à 256 échantillons seulement** |
| 1 bis. Même écart sans le grain (`biais`) | 0,666 | **0,174** en production | 0,333 | atteint, divisé par 3,8 |
| 1 ter. Scènes devenues pires | | **0 sur 15** | 0 | atteint |
| 2. Accord entre les cartes du réseau sur les deux versions | 0,771 | **0,877** | 0,80 | atteint |
| 3. Scènes par heure, même machine | 506 (Blender) | **3 350** | 2 530 | atteint, 6,6 fois |
| 4. Familles de textures ou d'états | une dizaine | **105** fabriquées, plus 476 vraies textures | 40 | atteint |
| 4 bis. Familles de scènes | non nommées | **16** | 12 | atteint |
| 4 ter. Distance des vraies mesures aux nôtres | 1 | 0,88 à 0,96 (médiane), 0,88 à 0,98 (neuvième décile) | 0,90 et 0,80 | **manqué** |
| 5. Peut-il remplacer Blender ? | | oui, sauf quatre cas ci-dessous | | répondu |

L'écart se lit ainsi : 1 est la distance typique entre deux matières que le réseau doit séparer. Un second rendu de Blender, avec un autre tirage du grain, est lui-même à 0,772 de la référence.

**Où il remplace Blender** : creux, métaux, tissus, chaussures, petites pièces, blancs, vernis, velours, cire. **Où il ne le remplace pas** :

- le verre épais, qui dévie la lumière. Notre verre laisse passer tout droit
- un relief qui bouge vraiment la surface. Comme dans nos scènes Blender, le relief fin n'est qu'une inclinaison
- la fumée, les liquides, les poils
- une très belle image. Nous ne calculons que ce que le réseau lit

## Comment ça marche

**L'idée.** Blender fabrique huit images entières, puis l'extraction n'en lit qu'une petite partie. Et à chaque rebond de lumière, il ne regarde qu'une LED sur trente. Notre traceur fait l'inverse :

- il ne suit que les pixels et les cellules que le réseau lira
- à chaque point touché, il allume **toutes** les LED à la fois. Trente-quatre échantillons donnent alors la précision de 1 024 dans Blender, qui les partage entre trente LED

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

Une analyse ajoutée après coup nuance ce résultat. On compare chaque objet réel à nos propres scènes : `rock`, les sphères et `lego` sont bien au milieu de la nouvelle loi. `moka_pot` et `sneakers` sont au bord, comme une de nos scènes sur dix. Ce qui les éloigne : la teinte des reflets, et la
lumière qui rebondit dans les tissus blancs.

![Scènes au hasard](figures/sim2_hasard.jpg)

*Trente scènes tirées au hasard, sans tri. Pour chacune : toutes les LED, deux LED seules, et la vérité.*

![Chaussures](figures/sim2_chaussures.jpg)

*À gauche de chaque paire, le scan d'origine. À droite, les pièces.*

**La règle de vérité.** Une matière est une substance. Un métal, un bois, un cuir, une pierre ou une céramique garde son étiquette brut, poli, rayé, usé ou sale, même avec une limite nette. Deux matières ne sont mises dans une même scène que si leur reflet ou leur
trame diffère plus que ce qu'un état peut changer. Sans cela, deux scènes aux mêmes mesures auraient des réponses opposées. Un test le vérifie.

## Ce qu'on a découvert en route

1. **Blender mélangeait des scènes.** Quand un même Blender enchaîne plusieurs scènes, il garde parfois une lampe ou une matière de la précédente. Une scène a perdu 25 % de sa lumière. Nos 3 948 scènes tracées d'avant (celles qui ont entraîné R1 et R2) sont rendues ainsi : une part inconnue
   est fausse. Corrigé dans `labo/trace/rendre.py`.
2. **Le réseau est sensible au seul grain du rendu.** Deux rendus Blender de la même scène, avec deux graines, donnent des cartes qui ne s'accordent qu'à 0,85 à 0,92.
3. **Le grain peut trahir la matière.** Le métal simulé grésille plus qu'une vraie photo. Un réseau pourrait apprendre ce raccourci. On trace donc trois fois plus d'échantillons sur le métal.
4. **Les vraies matières ont deux lobes** : un reflet fin posé sur une base large. C'est vrai des deux sphères, de `rock` et de `moka_pot`. L'ancienne loi en tirait rarement.
5. **L'aluminium de `moka_pot` est terne et taché** : il renvoie 0,36 à 0,56 et non 0,9, et sa teinte varie d'un endroit à l'autre.

## Les échecs, et ce qui reste faux

- **Couverture du réel** : objectif manqué, voir plus haut.
- **Écart brut** : divisé par 1,8 au réglage rapide, par 2,09 à 256 échantillons. À ce réglage, la vitesse n'est plus que 1,8 fois celle de Blender. On ne tient donc pas les deux objectifs avec un seul réglage.
- **`moka_pot` reste imparfaite** : 20 à 22 % d'erreur, contre 37 à 44 % avec l'ancien simulateur. Ses coulures et ses taches manquent, chaque panneau y est uniforme.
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

Vingt scènes refaites depuis leur recette seule ont donné les mêmes étiquettes, les mêmes points et le même masque, vingt fois sur vingt. Il faut `OMP_NUM_THREADS=1`, et le commit écrit dans la recette.

| Ce qu'on garde | Par scène | Pour 30 000 scènes | Ce qu'on peut encore changer |
|---|---|---|---|
| la recette | 0,8 Ko | 25 Mo | tout |
| les mesures avant descripteurs | 19 Mo par vue lue | 1,1 To à deux vues | les descripteurs et le réseau |
| la lecture d'entraînement | 6,6 Mo par vue lue | 390 Go à deux vues | le réseau |

**Conseil : ne garder que les recettes**, et refaire les scènes quand il le faut. 30 000 scènes demandent environ dix heures d'une L40S.

Rien ne dépend d'un chemin fixe : `SIM2` et `TEXTURES` donnent les dossiers. Sur Vulcan, télécharger d'abord depuis le nœud de connexion.

## Le nouveau réseau

@@RESEAU@@

## La suite proposée

@@SUITE@@

## Sources et licences

- Formules et tables d'albédo : Cycles 5.2 (Apache-2.0), https://github.com/blender/cycles. Diffus EON : https://jcgt.org/published/0014/01/06/paper.pdf
- Lancer de rayons : Mitsuba 3 et Dr.Jit (BSD-3), https://github.com/mitsuba-renderer/mitsuba3
- Textures : ambientCG et Poly Haven, CC0. Scans de chaussures : Google Scanned Objects, CC BY 4.0, https://arxiv.org/abs/2204.11918. Modèles : Objaverse 1.0, seulement CC BY et CC0, chacun cité dans `ATTRIBUTIONS.csv`
- Idées de variété : PS-Mix et SDM-UniPS (https://arxiv.org/abs/2303.15724), LINO-UniPS et PS-Verse (https://arxiv.org/abs/2506.18882), MatSeg (https://arxiv.org/abs/2403.03309), SAMa (chaque matière apparaît plusieurs fois)
- États de surface : OpenPBR pour la poussière et l'humidité, Bosch 2004 pour les rayures, SYNOSIS pour l'usinage
- Tout est sur le dépôt de données public, dossier [`simulateur-e076/`](https://huggingface.co/datasets/Xelema/materials-segmentation/tree/main/simulateur-e076)

## Coût

@@COUT@@
