# materials-segmentation

Le but est de réaliser une segmentation des matériaux d'un objet, avec en entrée des images multi-vues et
multi-éclairages. L'objectif final est d'utiliser cette segmentation en amont de DyNSR pour améliorer les résultats
de cette méthode.

notes doc https://docs.google.com/document/d/1vOA9jRHQ_TxMgqlBoD63_tzVADYqYC_gAWGBmmT2CGY/edit?usp=sharing

## Données

Les données du projet sont sur le dépôt Hugging Face https://huggingface.co/datasets/Xelema/materials-segmentation :
la copie de MARTINE utilisée par le groupe, le banc de synthèse et les labels des objets réels. Leur organisation et
leur téléchargement sont décrits dans `docs/donnees-partagees.md`.

## Organisation du dépôt

Le dépôt sépare le socle du projet et les méthodes.

- **Le socle**, sur `main`, à la racine. C'est ce qui est acté et commun à toutes les méthodes. Il change rarement.
  - `PROJET.md` : problématique, entrées, sortie, définition d'un matériau, données, évaluation, décisions actées,
    points encore ouverts. Il fait foi.
  - `AGENTS.md` : règles de travail communes, pour les membres du groupe et les agents (branches, commits, mise à
    jour de la doc).
  - `docs/` : documentation commune (données MARTINE, partage des données, banc de synthèse, annotation des objets
    réels, Blender, cluster, état de l'art du problème).
  - `donnees/` : paquet commun de téléchargement des données et d'annotation des objets réels (`docs/donnees-partagees.md`).
  - `banc-synthese/` : générateur et vérifications du banc de synthèse Blender (`docs/banc-synthese.md`).
- **Les méthodes**, chacune sur sa branche `methode/<nom>` et dans son dossier `methode-<nom>/`, avec son suivi
  (`TRACKER.md`), ses documents et son code. Une méthode rejoint `main` par une demande de fusion qui n'apporte que
  son dossier.

| Méthode | Branche | Dossier | État |
|---|---|---|---|
| Ajustement physique | `methode/ajustement-physique` | `methode-ajustement-physique/` | En cours, non validée par les encadrants |

Tant qu'une méthode n'est pas fusionnée dans `main`, son dossier ne se trouve que sur sa branche.

## Pour commencer

1. Lire `PROJET.md`.
2. Passer sur la branche de sa méthode, lire son `README.md` puis son `TRACKER.md`.
3. Travailler sur une branche de tâche partie de la branche de la méthode, et mettre la doc de la méthode à jour dans
   la même branche.
