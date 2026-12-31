# Ce que nous avons appris

Les faits utiles à toutes les méthodes du groupe, sans l'histoire des essais. Le détail et les commandes sont dans [`TRACKER.md`](TRACKER.md), à la fiche citée. **[mesuré]** vient
d'une commande de la mission, **[supposé]** n'a pas été vérifié.

## Sur les données

- **L'axe du support était faux dans notre extraction** (E049) [mesuré]. La direction de l'objet vers la moyenne des caméras penche de 1,5 à 7 degrés sur les poses de MARTINE et du
  banc. Des LED cachées sous le support étaient donc annoncées allumées. La bonne verticale est perpendiculaire aux axes horizontaux des caméras. **Toute méthode qui calcule la
  visibilité des LED avec cette règle a le même défaut.**
- **Les caméras de MARTINE ont environ 8 degrés de roulis** (E049) [mesuré]. Un algorithme qui les suppose droites doit moyenner sur toutes les poses.
- **Les modèles d'Objaverse ont des normales qui ne collent pas à leur géométrie** (E052) [mesuré] : plus de 15 degrés d'écart sur 10 % de la surface en moyenne. Un rendu fait avec ces normales montre un relief qu'aucun
  objet réel n'a. À corriger avant de rendre (`accorder` dans `maillages.py`). `s11` est un peu touchée (1 % de sa surface).

- **Les LED du bas du dôme de MARTINE éclairent 8 à 15 % de moins que leur calibration** (E063) [mesuré]. Même motif sur `rock`, `lego` et `sneakers`, stable d'une pose à l'autre. La calibration, faite sur les sphères, est juste sur elles. La
  corriger baisse le résidu photométrique mais n'améliore aucune de nos lectures. **Ne jamais estimer ce gain objet par objet** : sur `s07_bol`, dont les gains valent 1, l'ajustement en invente jusqu'à 9 %.
- **Le banc récompense une méthode qui coupe toute cavité** (E061) [mesuré]. Son seul récipient, `s07_bol`, a deux matières, et aucun de ses témoins homogènes n'est creux. t13 le réussit, mais coupe aussi un tiers des bols d'une seule matière (neuf
  lectures seulement). Une paire de récipients identiques, une matière puis deux, tranche mieux.

- **Le blanc des reflets de MARTINE est faux** (E066) [mesuré]. Les images sont divisées par la couleur de la sphère mate. Un reflet de vernis, qui devrait être neutre, y sort trop bleu de 0,14 et trop peu rouge de 0,11 en logarithme. À savoir pour toute méthode qui lit la couleur
  d'un reflet, par exemple pour séparer deux métaux.
- **Cycles rend noire une face opposée à ses normales** (cycle 4) [mesuré]. Environ 2 modèles d'Objaverse sur 60 sont touchés. `orienter` dans `maillages.py` les remet d'accord.

## Sur le rendu et les scènes de synthèse (mission du 2026-12-26)

- **Un même Blender qui enchaîne des scènes peut les mélanger** (E077) [mesuré]. Avec `use_persistent_data`, Cycles garde parfois une lampe ou une matière de la scène d'avant : 25 % d'énergie perdue sur une scène, 27 et 36 % en trop sur deux LED d'une autre. À vérifier dans toute usine de rendu : rendre
  une scène dans un Blender neuf et comparer. Le banc commun l'utilise aussi pour les scènes réalistes (`banc-synthese/blender/rendre.py`), mais dans une seule scène à la fois. Nous n'avons pas vérifié s'il est touché.
- **Le grain du rendu change les cartes à lui seul** (E076) [mesuré]. Deux rendus à 1 024 échantillons de la même scène donnent des cartes qui ne s'accordent qu'à 0,85 à 0,92.
- **Le grain d'un rendu peut trahir la matière** (E081) [mesuré]. Le métal et les translucides grésillent plus que le reste, davantage que ne le ferait un vrai capteur. Un réseau peut l'apprendre. Leur donner plus d'échantillons.
- **Cycles ne regarde qu'une LED par rebond** (E078) [lu dans le code et mesuré]. Avec 30 LED, 1 024 échantillons ne font que 34 mesures par LED. Éclairer chaque point touché par toutes les LED donne le même résultat bien plus vite. Le traceur est dans `labo/sim2/traceur.py`, au même format de scène que Blender.
- **Borner les reflets indirects, réglage courant de Cycles, efface jusqu'à 40 % du métal qui se reflète dans du métal** (E081) [mesuré].
- **Le même aluminium renvoie 0,38 sur le corps de `moka_pot` et 0,98 sur ses nervures** (E079) [ajusté sur les photos]. Le niveau d'un reflet ne suffit donc pas à séparer deux métaux gris.
- **Une réplique juste à 3 % en intensité reste loin dans nos canaux** (E079) [mesuré]. Sur la sphère mate, l'écart moyen vaut 0,8 fois la distance entre deux matières. Ce qui compte n'est pas de copier un objet, mais de tirer assez de défauts de prise de vue.

## Sur la lecture

- **Le choix des photos est un tirage au sort que nous n'avions jamais mesuré** (E054, E055) [mesuré]. 24 photos au lieu de 8 font passer S_synth de 0,879 à 0,927, mais deux cas en font 93 %, et huit autres photos
  suffisent à les réparer.
- **Lire à trois tailles aide t13 sans entraînement** (E045) [mesuré] : +0,027 en S_synth et +0,050 en S sur trois jeux d'essais. Le gain dépend du réseau : t09 y perd 0,037 et S1 0,013 en S_synth.
- **Un cas peut basculer pour un arrondi** (E040, E049) [mesuré]. La même scène `s09`, ré-extraite à l'identique, passe de 0,61 à 0,94. Un écart sur un seul cas ne prouve rien.

## Sur le simulateur et l'entraînement

- **Sur un objet convexe, notre simulateur vaut Cycles** à quelques centièmes [mesuré, cycle 1]. Dans une cavité brillante, il lui manque le reflet de l'objet sur lui-même. Sur un petit rayon, il lui manquait
  l'élargissement du reflet par la courbure (E052).
- **Reprendre un réseau à fort taux le défait d'abord** [mesuré sur douze journaux] : la perte ne repasse sous son départ qu'après 3 000 à 8 000 pas. Un essai court après une remontée du taux se lit dans le creux.
- **Le vieux banc et des objets neufs peuvent classer les versions à l'envers** (E047) [mesuré] : c'était le cas de t09, t13, S1 et T1. L2 est ensuite premier sur les deux, avec les photos par reflets. Aucun des deux lots ne suffit seul.
- **Un réseau excuse ce qu'il voit par la forme** (E057) [mesuré]. Il distingue l'intérieur et l'extérieur du bol, mais les réunit parce que l'un est creux. Sans les canaux de forme, il les sépare (M3 aux sept poses, trois autres réseaux à deux poses). Retirer la forme à la lecture ne
  sert qu'à ce bol (E061).
- **Vérifier le sens des faces d'un maillage fabriqué** (E057) [mesuré]. Nos formes de synthèse étaient à l'envers. Le rendu n'en montrait rien, mais tout ce qui lisait l'orientation (cavités, choix des caméras) échouait sans erreur.
- **Une seule partition de la surface répare les poses isolées** (E069) [mesuré] : `moka_pot` de 0,608 à 0,925, `dev2` de 0,889 à 0,917. **Elle grave l'erreur quand la majorité se trompe** (`lego` de 0,595 à 0,465, `d09` de 0,910 à 0,814) et trouve souvent
  trop de matières. Premier essai, sans critère d'avance, avec jusqu'à 56 photos. Réunir sur la lecture entière, pas sur les tuiles.
- **Demander la réflectance au réseau n'a pas aidé** (E064) [mesuré]. L'erreur sur la réflectance baisse de 40 %, `dev2` et les paires ne gagnent pas assez. Le témoin n'a pas été entraîné, donc l'effet propre reste inconnu.
- **Faire voter un réseau nettement plus faible n'aide pas** (E067, et E051 avec M3) [mesuré], même s'il répare les objets qui ont donné l'idée. Entre réseaux de même force, la moyenne stabilise sans rien créer (E072). Sur `moka_pot`, elle a fait moins bien que
  chacun de ses membres.
- **Un seul réseau, noté une fois, ne prouve pas une recette** (E064, E068) [mesuré]. Reprendre un réseau 6 000 pas avec une loi un peu changée lui a fait perdre 0,14 en S_synth. Une recette refaite d'un seul tenant donne 0,847 là où la première version
  donnait 0,949, avec les mêmes notes sur les lots larges.
- **Quand le GPU est partagé avec Blender, un entraînement va deux à trois fois moins vite** et saute des lots faute de mémoire [mesuré]. Rendre et entraîner l'un après l'autre.
- **Un niveau de coupe calé sur des scènes de synthèse ne va pas partout** (E070) [mesuré]. Nos trois réseaux y prennent 1,0. Sur les scènes réalistes de validation, 0 ferait 0,06 de mieux.
- **Le vieux banc et trois autres juges ne racontent pas la même histoire** (E068 à E075) [mesuré]. Cinq réseaux de même famille tiennent entre 0,910 et 0,923 sur douze objets neufs, et entre 0,670 et 0,949 en S_synth. Avec un cas qui pèse 3 %, un score mesure surtout la chance.
- **Les annotations de `moka_pot` et de `sneakers` ne suffisent pas à juger** (E073) [mesuré et regardé]. Les nervures du couvercle de `moka_pot` sont 2 à 3 fois plus brillantes que le corps, et certaines versions les isolent de la même façon à chaque pose. L'annotation les punit. Regarder les
  cartes, pas les scores. Une faute reste certaine : à la pose 60, les réseaux récents réunissent la poignée noire et l'aluminium, t13 non.

## Cinquième phase, 30 et 31 décembre 2026

- **Une chaîne choisie sur ses objets de développement les flatte** (E192) [mesuré]. Écart entre deux versions : +0,022 d'ARI sur dix-neuf objets regardés pendant deux jours, +0,005 sur dix scènes neuves. L'intervalle calculé sur les premiers (+0,009 à +0,039) ne le dit pas. Rejouée de bout en bout, la chaîne perd même ce gain chez eux (0,923 contre 0,936, E226). Garder un lot fermé, et ne l'ouvrir qu'une fois.
- **Une seule carte est un tirage** (E210) [mesuré]. Changer les poids des avis de 10 % fait bouger une note moyenne de 0,004, et bien plus sur un objet. Comparer des notes attendues sur vingt secousses communes, avec un intervalle par tirage des objets (`labo.reel.note_attendue`).
- **L'aire entre couples et la perte ne prédisent pas les cartes** (E202, E214, E215) [mesuré]. Trois fois, elles s'améliorent et les cartes stagnent ou tombent. Une seule grande réunion à tort efface cent couples mieux jugés.
- **La couleur d'un reflet, lue là où il est net, est une constante du métal** (E201) [mesuré]. Ne garder que les couples (pixel, lampe) où la lumière dépasse vingt fois la médiane du pixel, à moins de 25 degrés du miroir, sans les pixels saturés. On lit alors à 0,03 près la teinte physique du nickel, du cuivre et du laiton. Moyennée par zone, elle est inutilisable. Un double rebond la fait glisser sur la demi-droite partie du blanc, d'une à deux fois sa valeur. Elle ne distingue pas un acier d'un plastique ou d'un émail : tous trois ont un reflet blanc. **La mesure est bonne, le veto qu'on en a tiré ne l'est pas** (E226) : sur une relecture neuve des mêmes photos, il coupe l'émail peint de la lanterne en deux (0,54 au lieu de 0,96). Un émail coloré passe pour un métal.
- **Un estimateur public lit une rugosité juste sur de vraies photos** (E205) [mesuré]. LINO-UniPS (licence MIT), seize lampes d'une même vue à la fois : brillant 0,09 pour 0,08, satiné 0,34 pour 0,34, noyer 0,60 pour 0,60, caoutchouc 0,77 pour 0,80. À ne croire que là où une lampe est à moins de 4 degrés du miroir : ailleurs, il étend la valeur du voisin. Il lit mal l'aluminium brossé.
- **Huit poses et trente lampes groupées autour de la caméra laissent 35 % d'une surface sans lampe près du miroir** (E196) [mesuré]. Une façade plane peut n'avoir aucun reflet dans aucune photo d'une pose. Deux plastiques d'éclats différents y sont identiques, même pour une personne.
- **Un réseau physique appris sous des lampes proches de la caméra se perd sous des lampes placées derrière l'objet** (E225) [mesuré]. Mêmes photos, même chaîne, mais les trente lampes les plus proches de la caméra : `obj_18` de -0,01 à 0,95, hérisson de 0,02 à 0,97. Le champignon baisse, de 0,92 à 0,65, car nos têtes DINOv3 disent en plus trop facilement « même matière ». Avant d'accuser une matière, regarder où sont les lampes.
- **Une moyenne d'aire peut cacher une carte détruite** (E225) [mesuré]. Une perte de 0,08 d'aire sur deux réseaux fait tomber une carte de 0,94 à 0,33.
- **Donner toutes les poses, même si l'on n'en lit que huit** (E223, E226) [mesuré]. Chaque vue lit ses voisines les plus proches. Choisies parmi vingt-quatre poses, elles sont serrées. Parmi huit, elles sont loin, et la bouilloire tombe de 0,98 à 0,86.
- **Rejouer la chaîne figée de bout en bout sur ses propres objets avant d'annoncer ses notes** (E226) [mesuré]. Des étapes gardées d'une version à l'autre avaient masqué qu'une réparation tenait à un découpage précis.
- **Des photos plus fines n'affinent pas une carte dont les cellules ont une taille fixe sur l'objet** (E223) [mesuré]. `sneakers` en d2 donne 0,779 contre 0,778 en d4. Pour des contours plus fins, il faut aussi rétrécir les cellules.
- **Un clair et un sombre d'une même matière se ressemblent dans une seule couche de couleur** (E193, E200) [mesuré]. Un cuir rouge est aussi sombre qu'un cuir noir dans la couche verte. Toute photo en couleurs contient donc des couples clair et sombre gratuits.
- **Mesurer ce qu'un modèle fait d'un lot avant de l'apprendre** (E202, E209, E216) [mesuré]. Deux apprentissages ont porté sur des exemples déjà résolus à 0,95 et 0,97. Et une loi de scènes « voisines » n'avait aucun couple de même couleur : regarder les images et compter, avant de lancer.
- **Le serveur de MARTINE (Harvard Dataverse) refusait les téléchargements automatiques** le 2026-12-31 (erreur 403, y compris avec le script officiel) [mesuré]. La copie du groupe sur Hugging Face a maintenant `sneakers` en d2, en 17 archives.
