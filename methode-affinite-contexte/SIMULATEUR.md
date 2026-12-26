# Le nouveau simulateur

Lisible sans avoir rien suivi. Mission de nuit du 2026-12-26, fiches E076 à E084 de [`TRACKER.md`](TRACKER.md). Code dans `labo/sim2/`.

## En bref

@@BREF@@

## Avant et après

![Mêmes scènes, trois moteurs](figures/sim2_jumelles.jpg)

*Les mêmes scènes dans l'ancien simulateur, le nouveau et Blender. En haut, l'intérieur d'une coupe de cuivre : l'ancien simulateur ne savait pas qu'un métal se reflète dans lui-même.*

![Vraies photos](figures/sim2_reel.jpg)

*Contre de vraies photos de MARTINE. La réflectance est réglée sur une partie des poses et des LED. Ces images-ci sont d'autres poses.*

## Les cinq objectifs

@@OBJECTIFS@@

## Comment ça marche

**L'idée.** Blender fabrique huit images entières, puis l'extraction n'en lit qu'une petite partie. Et à chaque rebond de lumière, il ne regarde qu'une LED sur trente. Notre traceur fait l'inverse :

- il ne suit que les pixels et les cellules que le réseau lira
- à chaque point touché, il allume **toutes** les LED à la fois. Trente-quatre échantillons donnent alors la précision de 1 024 dans Blender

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

@@VARIETE@@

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

@@ECHECS@@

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

@@STOCKAGE@@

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
