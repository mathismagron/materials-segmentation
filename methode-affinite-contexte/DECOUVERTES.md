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

## Sur la lecture

- **Le nombre de photos compte plus que le réseau** (E054) [mesuré]. Sans rien réentraîner, 24 photos au lieu de 8 font passer S_synth de 0,879 à 0,927 et le bol de 0,82 à 0,96. Montrer les huit mêmes photos comme huit
  vues de référence ne suffit pas : c'est bien l'information nouvelle qui aide.
- **Lire à trois tailles aide sans entraînement** (E045) [mesuré] : +0,027 en S_synth et +0,050 en S sur trois jeux d'essais.
- **Un cas peut basculer pour un arrondi** (E040, E049) [mesuré]. La même scène `s09`, ré-extraite à l'identique, passe de 0,61 à 0,94. Un écart sur un seul cas ne prouve rien.

## Sur le simulateur et l'entraînement

- **Sur un objet convexe, notre simulateur vaut Cycles** à quelques centièmes [mesuré, cycle 1]. Dans une cavité brillante, il lui manque le reflet de l'objet sur lui-même. Sur un petit rayon, il lui manquait
  l'élargissement du reflet par la courbure (E052).
- **Reprendre un réseau à fort taux le défait d'abord** [mesuré sur douze journaux] : la perte ne repasse sous son départ qu'après 3 000 à 8 000 pas. Un essai court après une remontée du taux se lit dans le creux.
- **Le vieux banc et des objets neufs classent les versions à l'envers** (E047) [mesuré]. t13, choisi sur le banc, y est loin devant, et dernier ou presque sur `dev2`.
