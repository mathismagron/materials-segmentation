# Comprendre le projet de segmentation des matériaux

**État du dépôt au 2026-12-23** · BE de problèmes inverses pour la 3D, INP-ENSEEIHT, 2026-2027

Sur une chaussure blanche, le tissu, le cuir et le caoutchouc peuvent avoir la même couleur.
Sur un assemblage de briques, un même plastique peut être rouge, bleu ou jaune.
**Comment séparer les trois matières de la chaussure et réunir les plastiques de même finition ?**
Le groupe étudie des photos prises en changeant la lumière, puis le point de vue. La façon dont un reflet
se déplace ou dont une trame se révèle donne des indices sur la matière.

Le dépôt contient **huit pistes**. Quatre ont été comparées sur les mêmes scènes inédites,
deux ont fait l'objet d'essais ultérieurs et deux sont arrêtées ou gelées. Aucune méthode n'est
encore retenue comme solution finale. Pour voir concrètement les erreurs, ouvrir les
[segmentations de sept objets][images] et les [exemples d'échecs][echecs] de la piste par affinités.

[Le problème](#le-problème) · [Les huit pistes](#les-huit-pistes) · [Les résultats](#les-résultats)
· [Nos derniers essais](#nos-derniers-essais) · [Le dépôt Git](#le-dépôt-git) · [La reprise](#la-reprise)

## Le problème

À chaque position de caméra, appelée **pose**, on allume les LED une par une. Une expérience
« à une vue » utilise donc déjà plusieurs images. À huit vues, on peut observer le même point
sous d'autres angles grâce au modèle 3D. Aujourd'hui, on utilise un maillage scanné pour les objets
réels et la géométrie exacte pour les rendus. La robustesse à une reconstruction 3D approximative
reste une question ouverte.

1. **En entrée**, on dispose des images linéaires, du masque de l'objet, des paramètres des caméras
   et des lumières calibrées et de la géométrie 3D. La méthode estime la brillance et la rugosité
   à partir de ces observations.
2. **La difficulté vient de l'ambiguïté des images.** Un point sombre peut être en plastique noir, dans l'ombre ou sur une surface
   tournée à l'opposé de la LED. La géométrie aide à distinguer ces causes. Un voisinage est utile
   pour voir le relief fin qu'un pixel isolé ne révèle pas.
3. **En sortie**, on veut une étiquette par pixel de l'objet, puis par point de la surface. Les numéros sont
   arbitraires. La méthode estime le nombre de matériaux **K** et attribue une étiquette à chaque
   point, même en cas de doute. À terme, ces groupes pourraient guider le rendu inverse dans DyNSR.

Les exemples suivants illustrent la définition d'un matériau retenue dans le [socle scientifique][projet].

| Exemple | Regroupement attendu | Indice utile |
|---|---|---|
| Plastique mat avec un motif imprimé | Un matériau | Seule la couleur diffuse, ou albédo, change. |
| Plastique mat et plastique verni de même teinte | Deux | Largeur et intensité du reflet |
| Tissu blanc et caoutchouc blanc | Deux | Petites ombres de la trame qui varient avec la LED |
| Or poli et acier poli | Deux | La couleur du reflet fait partie de l'identité d'un métal. |
| Bois dont la rugosité varie progressivement | Un | La variation reste continue à travers la zone. |

La couleur diffuse est autorisée à toutes les étapes. **Le test décisif consiste à croiser couleur
et matière.** Sur le tore `s15`, les limites de peinture et de finition se croisent. Suivre la
peinture peut donner le bon K tout en plaçant les frontières au mauvais endroit.

### Trois façons de tester une idée

| Support | Ce qu'on peut apprendre | Limite |
|---|---|---|
| Simulateurs propres aux méthodes | Isoler l'effet d'un angle, de la rugosité ou du bruit. Entraîner un réseau sur de nombreux dispositifs. | Certaines simulations fournissent déjà des régions pures et évitent la difficulté du découpage. |
| [Banc Blender][banc] | Connaître la matière exacte de chaque zone. Tester une bande fine, un bol, des métaux ou des objets plus complexes. | Les scènes dites « réalistes » `s09` à `s15` sont des rendus. |
| [MARTINE][martine] | Confronter la méthode à des photos de 28 objets, avec jusqu'à 84 poses et 30 LED par pose. | Seuls certains objets ont des [annotations de matériaux][annotations] du groupe. Leur [version et leur degré de relecture][donnees] comptent. |

Sur MARTINE, `rock` et les deux sphères servent souvent à calibrer les seuils. La cafetière
`moka_pot` permet de chercher l'aluminium, le plastique et le laiton. La chaussure réelle
`sneakers` est distincte du rendu `s10_sneaker`. L'indépendance au dispositif reste à démontrer
sur un autre jeu réel, avec une disposition différente des lumières.

## Les huit pistes

Plusieurs méthodes utilisent un **graphe**. On représente chaque petite zone par un point et on relie
les zones à comparer. Les méthodes diffèrent par les informations utilisées pour les comparer et par
la façon de trancher quand les indices se contredisent.

Les liens de la première colonne ouvrent le dossier sur la branche courante de la méthode.
Les deux derniers liens de chaque ligne donnent la présentation et le carnet d'expériences
**à la date du guide**. Le [tableau du socle][projet] recense six méthodes au commit
`1c22e9c`. Les branches `spectral-physique` et `affinite-contexte` complètent cet inventaire.

| Branche et dossier | Idée | État | Documents |
|---|---|---|---|
| [`methode/ajustement-physique`][physique] | Ajuster des reflets partagés | Référence analytique, E085 | [Présentation][physique-presentation] · [Suivi][physique-suivi] |
| [`methode/champ-neuronal-brdf`][brdf] | Ajuster un modèle par objet | Piste autonome gelée | [Présentation][brdf-presentation] · [Suivi][brdf-suivi] |
| [`methode/spectral-physique`][spectral] | Regrouper par similarité physique | Essais E007 terminés | [Présentation][spectral-presentation] · [Suivi][spectral-suivi] |
| [`methode/reseau-voisinage`][voisinage] | Détecter les frontières locales | V1 arrêtée | [Présentation][voisinage-presentation] · [Suivi][voisinage-suivi] |
| [`methode/reseau-regions`][regions] | Comparer des régions sur un graphe | V4.5, masque en simulation | [Présentation][regions-presentation] · [Suivi][regions-suivi] |
| [`methode/affinite-contexte`][affinite] | Comparer toutes les zones en contexte | Version t09 en développement | [Présentation][affinite-presentation] · [Suivi][affinite-suivi] |
| [`methode/dino-microrelief`][dino] | Lire les textures en relief | Évaluée, module réutilisable | [Présentation][dino-presentation] · [Suivi][dino-suivi] |
| [`methode/hybride-unifie`][hybride] | Combiner physique, réseau et relief | Essais jusqu'à E020 | [Présentation][hybride-presentation] · [Suivi][hybride-suivi] |

### Expliquer les images par la physique

- **Ajustement physique.** Pour un point donné, on rassemble ses mesures sous les différentes
  LED et vues. On cherche quelles formes de reflet peuvent expliquer plusieurs points en laissant
  varier leur couleur diffuse. La version E085 compare de petites régions. Elle fragmente encore
  certains objets usés, jusqu'à 62 groupes pour 4 matériaux visibles sur la caméra de cinéma `s11`.
- **Champ neuronal BRDF.** Une BRDF décrit comment une surface renvoie la lumière selon les
  directions d'éclairage et d'observation. Ici, on ajuste un modèle à chaque objet, avec un champ
  de rugosité qui peut évoluer doucement. La version finale de phase 2 conserve le dégradé `s06b`
  en un groupe, mais atteint seulement 0,535 d'ARI moyen à huit vues sur six cas de développement.
  La piste autonome est gelée.
- **Spectral physique.** Cette voie fonctionne sur processeur, sans réseau entraîné. On décrit
  le reflet et le relief de chaque région, puis on analyse le graphe de leurs ressemblances pour
  former des groupes. Dans [l'essai E007][spectral-suivi], retirer le relief fait passer l'ARI moyen
  de 0,610 à 0,427 sur six cas. La cafetière et certaines recolorations restent difficiles.

### Apprendre quelles zones réunir

- **Réseau de voisinage.** La V1 cherchait les frontières entre voisins, puis découpait le graphe.
  Trop peu de frontières résistaient au passage du simulateur aux images. À huit vues, elle rendait
  un seul groupe sur 10 des 16 scènes. Son [bilan d'arrêt][autopsie] explique pourquoi un bon
  détecteur local en simulation peut donner une mauvaise carte finale.
- **Réseau de régions.** On regroupe d'abord les pixels en petites zones pour accumuler davantage
  de mesures par zone. Le réseau `RegionPhysGNN` compare les régions voisines, puis le solveur peut
  réunir deux morceaux éloignés. C'est la piste approfondie dans [nos derniers essais](#nos-derniers-essais).
- **Affinités en contexte.** Le réseau examine l'objet entier avant d'estimer si deux cellules,
  même éloignées, appartiennent au même matériau. La partition cherche à satisfaire l'ensemble
  de ces comparaisons. La version `t09` regroupe bien les briques opaques multicolores de `lego`,
  mais confond l'intérieur et l'extérieur du bol `s07` aux sept poses testées.

### Exploiter le relief et combiner les méthodes

- **DINO microrelief.** Un réseau de vision adapté, DINOv2, lit une carte du relief fin extraite
  des variations d'éclairage. On combine cette information avec les reflets. Sur la chaussure réelle
  à 16 vues, [E004][dino-suivi] obtient un ARI de 0,636 avec 19 groupes pour 15 matériaux visibles.
  La méthode distingue des textiles proches, mais crée aussi des groupes en trop.
- **Hybride unifié.** Cette branche rassemble l'analyse physique, le réseau de régions et le
  traitement du microrelief. La version de la comparaison commune utilisait le réseau et la physique
  à huit vues, sans sélection automatique du module textile. Les [essais E015 à E020][hybride-suivi]
  ont aussi étudié une décision 3D commune à plusieurs poses. Elle corrige des erreurs qui varient
  selon la vue. Si toutes les vues coupent la même pièce en deux, le vote conserve l'erreur.

D'autres idées sont étudiées au sein de ces branches. Dans l'ajustement physique,
le [plan S30][s30] étudie aussi les fréquences spatiales et la qualité du découpage avant fusion.
[L'essai E077a][e077a] distingue une impression d'un relief en simulation, grâce aux changements de
lumière, mais localise mal les frontières. Deux autres propositions consistent à [prédire la réponse
à des éclairages cachés][jepa] ou à [faire proposer au réseau un masque par matériau possible][idees].

## Les résultats

### Comment lire les chiffres

- **L'indice de Rand ajusté (ARI)** mesure si les paires de points sont regroupées ou séparées
  comme dans la référence. Un score de 1 indique la même partition. Un score de 0 correspond au niveau attendu
  par hasard. On peut renommer les groupes sans changer le score.
- **K exact** compte les scènes où la méthode retrouve le nombre de matériaux visibles.
  Sur une surface uniforme, rendre un seul groupe réussit automatiquement ce test.
- **mSym** mesure le recouvrement des groupes avec les matériaux après appariement et pénalise
  les groupes en trop ou manquants. Le **F1 des frontières** évalue où les transitions sont placées.

Sur le [tore à trois matériaux][tore], le témoin couleur et l'hybride trouvent tous deux **K = 3**
à huit vues. Leurs ARI valent pourtant **0,424 et 0,991**. À l'inverse, le réseau de régions
atteint 0,981 tout en ajoutant un quatrième groupe. Ces trois sorties expliquent pourquoi
il faut lire les indicateurs ensemble.

### Comparaison commune du 2026-12-21

Le [rapport de référence][comparaison] compare quatre méthodes et deux témoins sur les sept
rendus `s09` à `s15` en résolution `d4`. Les versions ont été fixées avant l'essai. Les méthodes
ont reçu une ou huit vues et la notation porte sur **la seule pose cible 0**. Les étiquettes
de référence sont restées fermées pendant la prédiction.

| Version évaluée | ARI moyen à 1 vue | ARI moyen à 8 vues | mSym à 8 vues | K exact à 8 vues |
|---|---:|---:|---:|---:|
| Un groupe partout | 0,000 | 0,000 | 0,171 | 0/7 |
| Couleur seule | 0,366 | 0,372 | 0,364 | 1/7 |
| Ajustement physique | 0,336 | 0,496 | 0,171 | 0/7 |
| Réseau de régions | 0,390 | **0,596** | 0,355 | 1/7 |
| DINO microrelief | **0,414** | 0,515 | 0,253 | 0/7 |
| Hybride unifié | 0,290 | 0,526 | **0,476** | 1/7 |

À huit vues, les quatre méthodes dépassent la couleur seule en ARI moyen. Aucune ne retrouve
le bon nombre de matériaux sur plus d'une scène. Sur la caméra `s11`, la couleur seule reste
devant les quatre en ARI.

Le verre est invisible sur la pose 0 des trois scènes qui en contiennent. Pour juger la transparence,
il faut regarder une autre pose, par exemple la 24.

### Résultats publiés ensuite

| Piste et version | ARI moyen à 1 vue | ARI moyen à 8 vues | mSym à 8 vues | Sur quoi poursuivre |
|---|---:|---:|---:|---|
| [Spectral physique, E007][spectral-suivi] | 0,3246 | 0,5655 | 0,4649 | Séparer métal et plastique sur la cafetière. |
| [Affinités en contexte, t09][bilan-affinite] | 0,738 | 0,785 | 0,611 | Préserver les petites pièces et mieux traiter les surfaces creuses. |

Ces deux pistes ont utilisé des résultats sur `s09` à `s15` pour orienter leur développement.
**Il faudra des scènes inédites pour savoir si l'avantage apparent de la version t09 se confirme.**
La sélection d'une version à partir des scores peut favoriser ces scènes, même si les images
n'ont jamais servi à entraîner le réseau.

## Nos derniers essais

Sur [`methode/reseau-regions`][regions], les expériences [E005 à E010][rugosite] posent une
question précise. Peut-on distinguer une rupture de finition d'une variation progressive de
rugosité ? Dans la simulation, un saut de 0,50 à 0,70 entre deux zones grises doit donner deux
groupes. Une transition progressive entre ces mêmes valeurs doit en donner un seul.

Les premiers essais montrent que l'écart de rugosité, la finition de départ et l'orientation
de la frontière influencent la séparation. Rééquilibrer le nombre de mesures par vue ne suffit
pas. E009 teste alors les angles utilisés par le réseau. L'option `--masque-29` garde, pour la
décision locale, les mesures proches du reflet miroir. Les 29° désignent l'angle entre la normale
et la bissectrice des directions vers la lumière et la caméra. Toutes les LED restent disponibles
pour les autres étapes.

[La confirmation E010][e010] porte sur 48 nouveaux tirages simulés, chacun avec deux orientations
de frontière, à huit vues. La moitié des tirages utilise 24 LED, l'autre 40. Un succès exige deux
groupes avec un ARI d'au moins 0,80 sur la rupture, et un seul groupe sur le dégradé et sur
la surface uniforme.

| Rugosités de part et d'autre | Réseau complet | Avec le masque à 29° |
|---|---:|---:|
| 0,20 et 0,30 | 85/96 | 95/96 |
| 0,50 et 0,70 | 6/96 | **90/96** |
| 0,50 et 0,90 | 96/96 | 96/96 |

Ces 96 comparaisons par couple reposent sur des régions simulées sans mélange de matériaux.
La variante reste **désactivée par défaut**. Le gain doit encore être vérifié sur des rendus
Blender et sur des photos, en particulier aux frontières obliques et sur les métaux.

## Le dépôt Git

### Pourquoi les méthodes sont invisibles sur main

Au 2026-12-23, [`main`][main] contient les règles, les documents et les outils communs.
Aucun des huit dossiers de méthode n'y est encore fusionné. Dans GitHub, le sélecteur de branches
change les fichiers affichés. Dans un clone local, `git switch` fait de même.

```text
main
├── PROJET.md             question scientifique et règles de l'expérience
├── AGENTS.md             règles de travail collectif
├── docs/                 décisions, données, outils et comparaisons
├── donnees/              téléchargement, annotations et mesures
└── banc-synthese/        génération et contrôle des rendus

methode/reseau-regions    exemple de branche de méthode
└── methode-reseau-regions/    dossier ajouté au socle
    ├── README.md              principe, état et commandes
    ├── TRACKER.md             décisions, expériences et suites
    ├── src/ et tests/         code et vérifications
    └── runs/                  sorties locales ignorées par Git
```

Une branche s'écrit avec une barre (`methode/reseau-regions`), son dossier avec un tiret
(`methode-reseau-regions/`). Les [données et poids partagés][hf] restent hors de Git. La variable `MATERIALS_SEG_DATA`
désigne leur cache local. Chaque méthode a son propre environnement Python.

### Comment circulent les changements

| Travail | Point de départ | Où vont les changements |
|---|---|---|
| Expérience, fonctionnalité, correction ou note propre à une méthode | `methode/<nom>` à jour | Branche de tâche `exp/E…`, `feat/…`, `fix/…`, `refactor/…` ou `docs/…`, puis fusion dans la méthode sans demande de fusion. |
| Documentation commune, comme ce guide | `main` à jour | Branche `docs/…`, puis demande de fusion relue vers `main`. |
| Méthode prête pour un jalon | `methode/<nom>` | Intégration du dernier `main` dans la méthode, puis demande de fusion relue vers `main` limitée à son dossier. |

Selon les [règles du groupe][regles], on travaille sur une branche de tâche et on la supprime
après fusion. Les branches de méthode durent. Un numéro d'expérience est **local à sa méthode**.
Ainsi, E010 de l'hybride concerne le choix des vues et E010 du réseau de régions le masque à 29°.

### Les cinq autres branches de travail observées

L'état ci-dessous provient de l'historique distant avant l'ajout du guide. Les liens pointent
sur les commits consultés pour rester utilisables après suppression des branches de tâche.

| Branche | Ce qu'on y retrouve | Intégration vérifiée |
|---|---|---|
| [`feat/banc-scenes-realistes`][banc-realiste] | Générateur des scènes réalistes, dont le tore | Le rapport est sur `main`. Le commit du générateur reste séparé. |
| [`exp/E086-invariance-rvb`][e086] | Variante du découpage de l'ajustement physique. Gain sur la cafetière, recul sur la bande fine. | Deux commits hors de `methode/ajustement-physique`. |
| [`fix/hybride-controle-permutation`][permutation] | Correction du contrôle de recoloration | Déjà intégrée à `methode/hybride-unifie`. Le contrôle corrigé révèle toujours une sensibilité à la couleur. |
| [`exp/E010-vues-informatives`][vues] | Choix des vues qui exposent les reflets | Déjà intégrée à l'hybride. |
| [`exp/E013-micro-pentes`][pentes] | Effet du relief fin dans le réseau | Déjà intégrée à l'hybride. L'option reste désactivée. |

**Pour reproduire les rendus**, le [socle][projet] prescrit Blender 4.2.8. Le [rapport des scènes
réalistes][rapport] indique Blender 5.2.6 sur la branche du générateur. Cette différence est à
vérifier avec le groupe avant de relancer des rendus comparatifs.

Le [tag Git `reseau-voisinage-v1-arret`][tag] conserve la V1 abandonnée. Pour retrouver les
raisons d'un choix commun, consulter [l'historique des décisions][decisions]. Le [socle][projet]
fait foi pour les règles scientifiques. Les carnets de chaque branche donnent le détail des essais.

### Lire une autre méthode sans interrompre son travail

Depuis la racine du dépôt, ces commandes actualisent les références et affichent des fichiers
d'une autre branche tout en conservant la branche de travail.

```powershell
git fetch origin
git branch -r
git show origin/methode/affinite-contexte:methode-affinite-contexte/README.md
git show origin/methode/reseau-regions:methode-reseau-regions/TRACKER.md
```

Pour reprendre le code local du réseau de régions dans ce clone, vérifier que les modifications
en cours sont sauvegardées, puis changer de branche et se placer dans le dossier de la méthode.

```powershell
git status --short --branch
git switch methode/reseau-regions
git pull --ff-only
Set-Location methode-reseau-regions
```

Le guide est sur `docs/guide-du-projet`. Tant qu'il reste sur cette branche, il disparaît du dossier
`docs/` au changement de branche. On peut le relire avec `git show origin/docs/guide-du-projet:docs/guide-du-projet.md`.

## La reprise

Trois questions permettent de choisir la prochaine expérience en fonction de l'objectif.

1. **Le gain du masque à 29° survit-il au passage aux images ?** Comparer les deux variantes sur
   les mêmes rendus Blender, puis sur MARTINE. Inclure les surfaces uniformes et les métaux.
2. **Quelle méthode généralise le mieux ?** Figer les versions avant d'ouvrir des scènes nouvelles.
   Mesurer aussi K et les frontières, sur plusieurs poses cibles. Les protocoles récents réservent
   `plate`, `straw_hat` et le lot S30 à une validation décidée par le groupe.
3. **La carte tient-elle en 3D ?** Vérifier qu'un même point reçoit la même étiquette entre vues
   et que les petites pièces restent distinctes. Une erreur commune à toutes les vues serait
   parfaitement stable.

Ces pistes de reprise sont des propositions. Avant le prochain calcul, la fiche du `TRACKER.md`
de la méthode doit préciser la question, le critère chiffré et le budget. Après l'essai, on ajoute
la commande, le commit, les données, les résultats et les limites.

[physique]: https://github.com/mathismagron/materials-segmentation/tree/methode/ajustement-physique/methode-ajustement-physique
[physique-suivi]: https://github.com/mathismagron/materials-segmentation/blob/0abfafa88fb91ba8cd0e69fb04dcab11738f1597/methode-ajustement-physique/TRACKER.md
[physique-presentation]: https://github.com/mathismagron/materials-segmentation/blob/0abfafa88fb91ba8cd0e69fb04dcab11738f1597/methode-ajustement-physique/README.md
[brdf]: https://github.com/mathismagron/materials-segmentation/tree/methode/champ-neuronal-brdf/methode-champ-neuronal-brdf
[brdf-suivi]: https://github.com/mathismagron/materials-segmentation/blob/1da7312af7609c2d5606008d1b4d91b87a777fbb/methode-champ-neuronal-brdf/TRACKER.md
[brdf-presentation]: https://github.com/mathismagron/materials-segmentation/blob/1da7312af7609c2d5606008d1b4d91b87a777fbb/methode-champ-neuronal-brdf/README.md
[spectral]: https://github.com/mathismagron/materials-segmentation/tree/methode/spectral-physique/methode-spectral-physique
[spectral-suivi]: https://github.com/mathismagron/materials-segmentation/blob/5e24ed885898d1569e53a7f73cb19989540969ea/methode-spectral-physique/TRACKER.md
[spectral-presentation]: https://github.com/mathismagron/materials-segmentation/blob/5e24ed885898d1569e53a7f73cb19989540969ea/methode-spectral-physique/README.md
[voisinage]: https://github.com/mathismagron/materials-segmentation/tree/methode/reseau-voisinage/methode-reseau-voisinage
[voisinage-suivi]: https://github.com/mathismagron/materials-segmentation/blob/82b9003652345c081541bba690b6162442b018e5/methode-reseau-voisinage/TRACKER.md
[voisinage-presentation]: https://github.com/mathismagron/materials-segmentation/blob/82b9003652345c081541bba690b6162442b018e5/methode-reseau-voisinage/README.md
[regions]: https://github.com/mathismagron/materials-segmentation/tree/methode/reseau-regions/methode-reseau-regions
[regions-suivi]: https://github.com/mathismagron/materials-segmentation/blob/d4c293ae9b7ba675cb1b05071e819de6c01e6e63/methode-reseau-regions/TRACKER.md
[regions-presentation]: https://github.com/mathismagron/materials-segmentation/blob/d4c293ae9b7ba675cb1b05071e819de6c01e6e63/methode-reseau-regions/README.md
[affinite]: https://github.com/mathismagron/materials-segmentation/tree/methode/affinite-contexte/methode-affinite-contexte
[affinite-suivi]: https://github.com/mathismagron/materials-segmentation/blob/9a1b403e19292deb5d3160675ad6b859d9782427/methode-affinite-contexte/TRACKER.md
[affinite-presentation]: https://github.com/mathismagron/materials-segmentation/blob/9a1b403e19292deb5d3160675ad6b859d9782427/methode-affinite-contexte/README.md
[dino]: https://github.com/mathismagron/materials-segmentation/tree/methode/dino-microrelief/methode-dino-microrelief
[dino-suivi]: https://github.com/mathismagron/materials-segmentation/blob/08647527cc41ee9a8893efbbed116991ac8eded2/methode-dino-microrelief/TRACKER.md
[dino-presentation]: https://github.com/mathismagron/materials-segmentation/blob/08647527cc41ee9a8893efbbed116991ac8eded2/methode-dino-microrelief/README.md
[hybride]: https://github.com/mathismagron/materials-segmentation/tree/methode/hybride-unifie/methode-hybride-unifie
[hybride-suivi]: https://github.com/mathismagron/materials-segmentation/blob/3676053feda3861c9c276da1acca5997e9c35cfb/methode-hybride-unifie/TRACKER.md
[hybride-presentation]: https://github.com/mathismagron/materials-segmentation/blob/3676053feda3861c9c276da1acca5997e9c35cfb/methode-hybride-unifie/README.md
[projet]: https://github.com/mathismagron/materials-segmentation/blob/1c22e9c9d90cb8e0bc93b448b6cb9d9067c020ce/PROJET.md
[main]: https://github.com/mathismagron/materials-segmentation/tree/main
[regles]: https://github.com/mathismagron/materials-segmentation/blob/1c22e9c9d90cb8e0bc93b448b6cb9d9067c020ce/AGENTS.md
[decisions]: https://github.com/mathismagron/materials-segmentation/blob/1c22e9c9d90cb8e0bc93b448b6cb9d9067c020ce/docs/decisions.md
[banc]: https://github.com/mathismagron/materials-segmentation/blob/1c22e9c9d90cb8e0bc93b448b6cb9d9067c020ce/docs/banc-synthese.md
[martine]: https://github.com/mathismagron/materials-segmentation/blob/1c22e9c9d90cb8e0bc93b448b6cb9d9067c020ce/docs/martine.md
[annotations]: https://github.com/mathismagron/materials-segmentation/blob/1c22e9c9d90cb8e0bc93b448b6cb9d9067c020ce/docs/annotation.md
[donnees]: https://github.com/mathismagron/materials-segmentation/blob/1c22e9c9d90cb8e0bc93b448b6cb9d9067c020ce/docs/donnees-partagees.md
[images]: https://github.com/mathismagron/materials-segmentation/blob/9a1b403e19292deb5d3160675ad6b859d9782427/methode-affinite-contexte/figures/realistes.png
[echecs]: https://github.com/mathismagron/materials-segmentation/blob/9a1b403e19292deb5d3160675ad6b859d9782427/methode-affinite-contexte/figures/echecs.png
[autopsie]: https://github.com/mathismagron/materials-segmentation/blob/82b9003652345c081541bba690b6162442b018e5/methode-reseau-voisinage/autopsie-v1.md
[s30]: https://github.com/mathismagron/materials-segmentation/blob/0abfafa88fb91ba8cd0e69fb04dcab11738f1597/methode-ajustement-physique/plan-s30-idees-mathis.md
[e077a]: https://github.com/mathismagron/materials-segmentation/blob/0abfafa88fb91ba8cd0e69fb04dcab11738f1597/methode-ajustement-physique/impression-et-relief-e077a.md
[jepa]: https://github.com/mathismagron/materials-segmentation/blob/0abfafa88fb91ba8cd0e69fb04dcab11738f1597/methode-ajustement-physique/TRACKER.md?plain=1#L1681-L1696
[idees]: https://github.com/mathismagron/materials-segmentation/blob/9a1b403e19292deb5d3160675ad6b859d9782427/methode-affinite-contexte/IDEES_RECHERCHE.md
[tore]: https://github.com/mathismagron/materials-segmentation/blob/1c22e9c9d90cb8e0bc93b448b6cb9d9067c020ce/docs/eval-realistes-s09-s15.md?plain=1#L124-L128
[rapport]: https://github.com/mathismagron/materials-segmentation/blob/1c22e9c9d90cb8e0bc93b448b6cb9d9067c020ce/docs/eval-realistes-s09-s15.md
[comparaison]: https://github.com/mathismagron/materials-segmentation/blob/1c22e9c9d90cb8e0bc93b448b6cb9d9067c020ce/docs/eval-realistes-s09-s15.md?plain=1#L66-L88
[bilan-affinite]: https://github.com/mathismagron/materials-segmentation/blob/9a1b403e19292deb5d3160675ad6b859d9782427/methode-affinite-contexte/TRACKER.md?plain=1#L534-L572
[rugosite]: https://github.com/mathismagron/materials-segmentation/blob/d4c293ae9b7ba675cb1b05071e819de6c01e6e63/methode-reseau-regions/TRACKER.md?plain=1#L337
[e010]: https://github.com/mathismagron/materials-segmentation/blob/d4c293ae9b7ba675cb1b05071e819de6c01e6e63/methode-reseau-regions/TRACKER.md?plain=1#L624-L685
[hf]: https://huggingface.co/datasets/Xelema/materials-segmentation
[banc-realiste]: https://github.com/mathismagron/materials-segmentation/blob/da554461098760c04244a32d070853ffcd4f0c15/docs/banc-synthese.md
[e086]: https://github.com/mathismagron/materials-segmentation/blob/fc14690005337a0c2c15667a64a397131400cf7c/methode-ajustement-physique/README.md?plain=1#L26-L32
[permutation]: https://github.com/mathismagron/materials-segmentation/blob/6cbe4b61539b0a20e1d1af68bf53940670f23940/methode-hybride-unifie/README.md
[vues]: https://github.com/mathismagron/materials-segmentation/blob/f989d2a762a91c89928b106da89f62f8b1965b39/methode-hybride-unifie/TRACKER.md
[pentes]: https://github.com/mathismagron/materials-segmentation/blob/b138cdb3880d99e9fd49b10dbb79ba1ef9400c09/methode-hybride-unifie/TRACKER.md
[tag]: https://github.com/mathismagron/materials-segmentation/tree/reseau-voisinage-v1-arret
