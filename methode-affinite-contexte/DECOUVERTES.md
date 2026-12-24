# Ce que nous avons appris

Les faits utiles à toutes les méthodes du groupe, sans l'histoire des essais. Le détail et les commandes sont dans [`TRACKER.md`](TRACKER.md), à la fiche citée. **[mesuré]** vient
d'une commande de la mission, **[supposé]** n'a pas été vérifié.

## Sur les données

- **L'axe du support était faux dans notre extraction** (E049) [mesuré]. La direction de l'objet vers la moyenne des caméras penche de 1,5 à 7 degrés sur les poses de MARTINE et du
  banc. Des LED cachées sous le support étaient donc annoncées allumées. La bonne verticale est perpendiculaire aux axes horizontaux des caméras. **Toute méthode qui calcule la
  visibilité des LED avec cette règle a le même défaut.**
- **Les caméras de MARTINE ont environ 8 degrés de roulis** (E049) [mesuré]. Un algorithme qui les suppose droites doit moyenner sur toutes les poses.
