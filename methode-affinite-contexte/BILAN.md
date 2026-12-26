# Bilan de la mission GPU des 24 et 25 décembre 2026

Lisible sans avoir rien suivi. Le détail, échecs compris, est dans [`TRACKER.md`](TRACKER.md), fiches E045 à E075. Les faits utiles à toutes les méthodes du groupe sont dans [`DECOUVERTES.md`](DECOUVERTES.md). Le bilan de la mission précédente reste dans l'historique git de ce fichier.

## En bref

La méthode reçoit les photos d'un objet sous plusieurs éclairages et rend une carte de ses matières, sans connaître leur nombre. Une carte graphique L40S a été louée 28,2 heures (39,44 € HT sur 60 permis) pour chercher la meilleure segmentation possible.

**Le verdict gelé donne une avance, petite et fragile.** Huit scènes neuves, scellées avant tout essai et notées une seule fois : la version finale fait **0,850** d'ARI contre 0,818 pour la version d'avant (+0,031, intervalle de +0,010 à +0,059). Elle trouve le bon nombre de matières 15 fois sur 24, contre 10. Une scène porte presque la moitié du gain, et on ne sait pas quelle part vient des réseaux ou de la nouvelle lecture.

**Sur les objets neufs de la mission, le progrès est plus grand.** Douze objets réalistes ont été fabriqués pour elle. Sur 96 poses, l'ARI passe de 0,803 à **0,932** entre l'ancien réseau (t13) et la version finale.

**Ailleurs, l'avance ne tient pas.** Sur la validation, notée une seule fois, la version finale fait 0,752 contre 0,763 pour la version d'avant. Sur le score principal, S_synth, elle fait 0,741 contre 0,923 pour t13 lu avec la nouvelle lecture et les mêmes photos.

**Sur les vraies photos, l'ancien réseau reste le plus sûr.** Ses cartes de `moka_pot` changent peu d'une pose à l'autre, celles des nouveaux réseaux beaucoup.

![Objets neufs](figures/objets_neufs.png)

*De gauche à droite : photo, vérité, t13, réseau sans scène tracée, meilleur réseau du vieux banc (L2), version finale.*

![Verdict gelé 2](figures/verdict2.png)

*Les huit scènes du verdict : photo, vérité, t09, version d'avant, version finale.*

## Que choisir

| Usage | Version conseillée |
|---|---|
| Objets de synthèse variés, vrais modèles 3D | version finale (R1 et R2 moyennés, décalage 1,0) |
| Vraies photos | t13, lecture à trois tailles, photos choisies par les reflets |
| Une seule carte cohérente pour tout l'objet | partition de surface (`labo/surface.py`), avec l'une ou l'autre |

## Ce qui marche

1. **Une recette d'entraînement plus riche** (E062, E068). Des scènes rendues par un vrai lancer de rayons, des tuiles à pleine résolution et des récipients en double, une matière puis deux. Deux graines battent un entraînement au simulateur seul, de même durée, de 0,07 sur 88 scènes de contrôle. On ne sait pas dire quelle part
   revient à chaque ingrédient.
2. **Lire l'objet entier et ses détails ensemble** (E048). Les clous, les anneaux et les cadres fins reviennent.
3. **Lire à trois tailles** (E045), sans aucun entraînement : +0,027 en S_synth pour t13 sur trois jeux d'essais.
4. **Une seule carte pour toute la surface** (E069). Une même matière porte le même numéro dans toutes les vues, et les vues ratées se corrigent : `moka_pot` passe de 0,41 à 0,95. Si la majorité des vues se trompe, l'erreur est gravée partout.
5. **Ouvrir les données plutôt que chercher des idées.** Les corrections les plus utiles viennent d'erreurs trouvées en regardant : une verticale fausse de 1,5 à 7 degrés dans l'extraction, des normales fausses sur les modèles 3D, des formes de synthèse aux faces à l'envers.

## Ce qui surprend

- **Le meilleur score de la mission était un tirage heureux.** L2 fait 0,949 en S_synth. La même recette avec d'autres graines donne 0,772 (E075). Sur les lots larges, les deux se valent.
- **Le score principal est fait de quelques cas qui basculent.** Un seul bol y pèse un quart. Deux graines à 0,002 l'une de l'autre sur 88 scènes sont à 0,18 l'une de l'autre en S_synth.
- **Il récompensait un mauvais réflexe.** Son seul récipient a deux matières. Une version qui coupe toute cavité y gagne sans rien comprendre. t13 réussit ce bol, mais coupe un tiers des bols d'une seule matière.
- **Le réseau excuse ce qu'il voit par la forme** (E057). Il distingue l'intérieur brillant du bol de son extérieur mat, puis les réunit parce que l'un est creux.
- **`moka_pot` est peut-être mal annoté.** Les nervures du couvercle sont 2 à 3 fois plus brillantes que le corps, et certains réseaux les isolent à chaque pose. À trancher sur l'objet lui-même.

![Vraies photos](figures/vraies_photos_gpu.png)

*Photo, annotation, t13, L2, R1, R2, puis les cartes de surface de t13 et de L2.*

- **Les tuiles coûtent cher sur la vraie photo** (E074). La même recette sans tuiles sépare la poignée de `moka_pot` du corps à six poses sur sept, contre quatre avec, et ses cartes sont bien plus stables d'une pose à l'autre (accord de 0,65 contre 0,36). Elle perd en revanche le bol.

## Ce qui est mort, et pourquoi

| Idée | Résultat |
|---|---|
| Observations brutes et requêtes, sans tranches d'angle ni paires (E059) | 0,248 contre 0,498 pour un réseau actuel entraîné aussi longtemps |
| Prédire les photos, compter les matières par la longueur de description (E060) | 0,195. Chaque variation d'une matière devient une matière de plus |
| Lire deux fois, dont une sans la forme (E061) | Répare le bol du banc, rien d'autre |
| Demander au réseau la réflectance de chaque cellule (E064) | Il l'apprend, le partage ne s'améliore pas |
| Choisir les photos par les reflets (E055, E058, E070) | Aide le bol et les vraies photos, rien sur les objets neufs ni sur la validation. Gardé par prudence, car il ne coûte rien |
| Corriger les gains des LED (E063) et le blanc des reflets (E066) de MARTINE | Les deux erreurs sont réelles, les corriger n'aide pas |
| Faire voter t13 à côté du meilleur réseau (E067) | -0,041 sur 88 scènes |
| Réunir les petits groupes (E065) | Nombre de matières juste de 36 à 56 %, mais une petite tache du banc se perd |
| Moyenner des réseaux (E051, E072) | Stabilise, ne crée rien |

## Les limites

- **La part propre au lancer de rayons est mal mesurée.** Le témoin n'avait ni tuile ni plusieurs vues. Un dernier réseau, avec scènes tracées mais sans tuiles, garde tout le gain sur les objets neufs (0,916). Cela désigne les scènes tracées, sur une seule graine.
- **`dev2` a guidé la mission.** Il a servi une cinquantaine de fois, et la loi des matières a été corrigée en regardant sa théière. Sans elle, l'avance sur t13 reste nette (+0,06), l'avance sur le témoin non (+0,01).
- **Le niveau de coupe choisi sur les scènes tracées ne convient pas aux scènes réalistes du banc.** Au décalage 0, la version finale ferait 0,809 sur la validation au lieu de 0,752. On ne le choisit pas après coup.
- **Le nombre de matières reste juste dans une petite moitié des cas.**
- **82 notes complètes ou partielles du banc** ont été faites depuis le début de son compteur.

## La suite

1. **Annoter à nouveau `moka_pot`** après avoir tranché les nervures, et deux ou trois vrais objets de plus. Aucun progrès sur le réel ne peut être prouvé sans eux.
2. **Repartir du réseau sans tuiles** (Tl) : une seconde graine, puis des tuiles qui ne votent que pour les pièces fines. C'est la piste la plus prometteuse pour les vraies photos. Environ 5 heures de L40S.
3. **Un meilleur juge que S_synth** : 300 scènes de contrôle lisibles, des récipients en double, et un score par objet et non par cas.
4. **Caler le niveau de coupe sur des scènes réalistes** qui ne servent à rien d'autre.
5. **Lire plusieurs poses par défaut** quand elles existent. MARTINE en a 84.
6. **Au socle** : signaler l'axe du support, les gains et le blanc de MARTINE aux autres méthodes, et mettre à jour la ligne de cette méthode dans `PROJET.md`.
