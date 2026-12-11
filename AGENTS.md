# Règles de travail du groupe

Ces règles s'appliquent à tous les membres du groupe et à tous les agents qui travaillent dans ce dépôt (Claude Code,
Codex, Cursor, Copilot ou autre). `CLAUDE.md` renvoie ici. Elles visent un travail à plusieurs, humains et agents, où
tout le monde a les mêmes informations au même moment.

## 1. La documentation fait foi

| Fichier | Contenu |
|---|---|
| `PROJET.md` | État de référence : problématique, choix qui la délimitent, données, évaluation. **Fait foi** |
| `TRACKER.md` | Questions ouvertes, décisions datées, journal, expériences, bibliographie, prochaines étapes |
| `AGENTS.md` | Ces règles |
| `docs/` | Savoir-faire technique (Blender, sources de données, cluster) |
| `docs/etat-de-l-art/` | Rapports de recherche bibliographique, datés |

- Avant de commencer quoi que ce soit, lire `PROJET.md` et `TRACKER.md` sur une branche à jour de `main`.
- En cas de désaccord entre la doc et une note, un message, un document externe ou un souvenir, la doc gagne. Si la
  doc semble fausse, on la corrige explicitement (voir plus bas), on ne la contourne pas.
- Une information qui n'est pas dans la doc n'existe pas pour les autres. Ce qui se dit en réunion, avec l'encadrant,
  dans un document Google ou dans une conversation avec un agent doit être résumé dans `TRACKER.md`, et dans
  `PROJET.md` si cela change l'état de référence.
- Une information vit à un seul endroit. Les autres fichiers y renvoient au lieu de la recopier.

## 2. Tenir la doc à jour en même temps que le travail

À chaque séance, humain ou agent, et dans la même branche que le travail :

- **Journal** (`TRACKER.md`) : une entrée datée avec l'auteur, la branche, ce qui a été fait et ce qui reste.
- **Décisions** (`TRACKER.md`) : chaque choix est daté, avec sa raison. Une décision qui en remplace une autre le dit
  (« remplace la décision du ... »). On ne supprime pas l'ancienne, on la remplace.
- **Questions** (`TRACKER.md`) : cocher une question tranchée et renvoyer à ce qui la tranche. Ajouter les nouvelles.
- **Expériences** (`TRACKER.md`) : une fiche par expérience (voir section 5).
- **État de référence** (`PROJET.md`) : le mettre à jour dès qu'une décision change la problématique, les données,
  la méthode ou l'évaluation.
- **Prochaines étapes** (`TRACKER.md`) : les tenir à jour en fin de séance.
- **Bibliographie** (`TRACKER.md`) : cocher un article lu, avec une ligne de résumé.

Une branche dont la doc n'est pas à jour n'est pas prête à être fusionnée.

## 3. Règles propres aux agents

- En début de session : lire `AGENTS.md`, `PROJET.md` et `TRACKER.md`.
- Mettre à jour la doc au fil du travail, sans attendre qu'on le demande (section 2).
- Signaler toute incohérence entre la doc, le code et la demande reçue, plutôt que de trancher seul. Une décision de
  fond se prend avec un membre du groupe, puis s'écrit dans la doc.
- Ne jamais présenter comme vérifié ce qui ne l'est pas. Distinguer ce qui a été mesuré, ce qui vient d'une source
  (avec le lien) et ce qui est une supposition.
- Ne jamais pousser sur `main`, ne jamais forcer un push, ne jamais réécrire l'historique partagé.
- Ne rien copier de confidentiel dans le dépôt ni dans des requêtes en ligne (par exemple l'article de DyNSR, qui est
  une copie de relecture).
- Messages de commit sans mention d'outil ni d'IA.

## 4. Git : branches, commits, fusion

- `main` contient l'état validé. **Pas de commit direct sur `main`.**
- Une branche par tâche, partie de `main` à jour, nommée par type :
  - `feat/...` pour une fonctionnalité
  - `fix/...` pour une correction
  - `exp/E007-...` pour une expérience
  - `docs/...` pour la documentation seule
  - `refactor/...` pour une réorganisation du code
- Des commits petits et réguliers : au moins à chaque étape qui marche, et en fin de séance. Chaque commit forme un
  tout cohérent, avec la doc qui va avec.
- Messages en conventional commits, entièrement en minuscules : `type(portée): message`. Types : `feat`, `fix`,
  `docs`, `exp`, `refactor`, `test`, `chore`. Exemple : `feat(synth): ajoute le dôme de 30 led de martine`.
- Pousser sa branche régulièrement, pour la sauvegarde et pour que les autres voient l'avancement.
- Fusion dans `main` par une demande de fusion (pull request), relue par un autre membre du groupe. Avant la fusion,
  mettre sa branche à jour avec `main` et résoudre les conflits. Dans la doc, un conflit se résout en gardant les deux
  informations, jamais en écrasant celle de l'autre.
- Supprimer la branche une fois fusionnée.

## 5. Expériences

- Identifiants à la suite du tracker : E007, E008...
- Avant de lancer : créer la fiche avec la question posée.
- Après : commande exacte, commit, données utilisées, chiffres obtenus, conclusion et suite.
- Les sorties vont dans `runs/<ID>/`, qui n'est pas versionné. Les chiffres et les figures utiles sont résumés dans la
  fiche.
- Une expérience sans commande ni commit n'est pas reproductible, donc ne compte pas.

## 6. Données, chemins et confidentialité

- **Le dépôt est public.** Rien de personnel ni de confidentiel : identifiants de compte, mots de passe, liens de
  téléchargement signés, articles en relecture, données sous licence restrictive.
- Les données restent hors dépôt : MARTINE, matériaux, objets 3D, rendus, poids de modèles, sorties d'expériences.
- Chaque membre range ses données où il veut et donne leur racine par la variable d'environnement
  `MATERIALS_SEG_DATA`. Les scripts lisent cette variable et ne codent aucun chemin absolu en dur. Sous-dossiers
  conseillés : `martine/`, `materials/`, `synthetic/`.
- Avec le premier code, ajouter au `.gitignore` au moins `runs/`, `data/`, les environnements Python et les fichiers
  de données lourds (`*.exr`, `*.npy`, `*.ply`, `*.zip`).
- Comptes du cluster : personnels, jamais partagés (`docs/cluster.md`).

## 7. Rédaction

- En français, avec des phrases simples. Pas d'émojis.
- Dates au format AAAA-MM-JJ.
- Pas de tirets cadratins ni de points-virgules, pour un style homogène.
- Citer les sources par leur lien, et dire quand une information n'a pas été vérifiée.
