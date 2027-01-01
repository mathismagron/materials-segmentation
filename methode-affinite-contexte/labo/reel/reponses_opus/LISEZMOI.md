# Réponses d'Opus 5.6 (E255)

Une réponse par objet et par tirage, `t<k>.json` : le tirage `k` fixe les numéros des pièces et l'ordre des vues (`labo.vlm planches --tirage k`). Des agents neufs ont répondu le 2027-01-01, sans autre fichier que leurs images et `consigne.txt`.

Pour refaire la version G6o sur un objet : copier `t0.json`, `t1.json`, `t2.json` dans `<S>/finale_j60/<objet>/G6o_j60/vlm/opus/`, puis lancer `labo/reel/chaine.sh` avec `chaine_G6o.env`. Les tirages 3 à 5 sont la seconde graine : les copier **sous leur nom**, et lancer avec `VLM_PREMIER=3`. Ne jamais les renommer, chaque tirage a sa propre numérotation. Objets à un seul tirage : `VLM_TIRAGES=1`.

Ces réponses valent pour les pièces de la version G de ce jour. La chaîne refuse des planches faites sur d'autres pièces. Deux objets à vérité privée n'y sont pas.
