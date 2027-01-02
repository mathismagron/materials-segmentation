# Septième mission : des photos de synthèse aussi vraies que les vraies

**Provisoire, 2027-01-02.** L'essai qui compte (E274, ancien contre nouveau simulateur) attend une carte. Les fiches complètes sont dans [`TRACKER.md`](TRACKER.md), E258 à E275.

## L'idée

Notre méthode apprend sur des objets simulés, puis doit trier les matières de vrais objets. Si elle se trompe sur le réel, est-ce que nos images simulées ne ressemblent pas assez à des photos ? Pour le savoir, on a refait de vraies photos en simulation : même forme, mêmes lampes, même caméra, avec des couleurs et des reflets lus sur les photos. On appelle ces images des copies, ou des jumeaux.

![À gauche de chaque couple la photo, à droite la copie. MARTINE, CC BY 4.0](figures/nuit7_jumeaux.jpg)

Il reste des défauts visibles : des points noirs au bord des ombres de l'assiette, et des reflets bleutés de l'aluminium que la copie n'a pas.

## Ce qu'on a appris, et sur combien d'objets

| Constat | Mesuré sur | Fiche |
|---|---|---|
| Une copie fidèle trompe la méthode presque comme la photo : 0,746 contre 0,710 | `sneakers` seule, donc à confirmer | E266 |
| Passer du simulé au réel coûte environ 0,09. Ce que la méthode rate déjà en simulation, environ 0,20 | `sneakers` seule, donc à confirmer | E267 |
| Nos scènes d'apprentissage trompent P9 autant que le réel : 0,21 de couples confondus contre 0,24 | des lots entiers, plusieurs objets | E265 |
| Les pièces sont bonnes, le niveau de coupe ne l'est pas : 0,956 au meilleur niveau de chaque objet, 0,878 avec notre règle | onze objets simulés, autre version de la chaîne | E271 |
| Une même cote ne dit pas la même chose d'un objet à l'autre, en vrai comme en simulation | huit objets | E275 |

## Le juge de ressemblance

Un petit programme doit dire laquelle de deux images est la copie. 0,50 veut dire qu'il ne sait pas. Il est jugé sur un objet qu'il n'a jamais vu. Cinq objets de réglage, appareils de MARTINE et de Bonn. **Les objets de contrôle n'ont pas encore été jugés.**

| Ce que le juge regarde | avant | après |
|---|---|---|
| nos mesures de reflet | 0,73 | 0,78 |
| le relief | 0,73 | 0,63 |
| les photos, lampe par lampe | 0,71 | 0,60 |
| la description de P9 | 0,62 | 0,60 |
| un petit réseau qui voit les images | 0,52 | 0,54 |
| témoin, photo contre photo | 0,51 à 0,54 | 0,51 à 0,54 |

Le but de 0,50 n'est pas atteint. Deux observateurs neufs, à l'aveugle et avant la dernière correction, trouvaient la photo 35 fois sur 36. Seule la pierre les faisait hésiter.

## Ce qui a été corrigé dans le simulateur

- Les reflets, réglés sur 158 matières mesurées en laboratoire (E260, E263).
- Le bruit de l'appareil, couleur par couleur (E263).
- Le grain du calcul sur les plastiques et les pierres où la lumière entre : cinq à sept fois plus faible, sans changer la clarté (E272).
- La couleur qui varie dans une même matière (E264).

**On ne sait pas encore si cela améliore les notes sur de vrais objets.** C'est la question d'E274.

## Ce qui a échoué

- Deux règles pour trouver le niveau de coupe (E270, E271). La seconde gagnait sur les objets qui l'avaient réglée, et rien sur onze autres.
- Élargir les reflets des copies (E259).
- Deux explications des écarts sur l'appareil d'OpenIllumination, toutes deux fausses (E273).

## Reste à écrire

Notes sur le réel avant et après, ce qui reste à corriger trié par effet, dépense réelle.
