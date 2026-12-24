# Règles de travail du groupe

Ces règles s'appliquent à tous les membres du groupe et à tous les agents qui travaillent dans ce dépôt (Claude Code,
Codex, Cursor, Copilot ou autre). `CLAUDE.md` renvoie ici. Elles visent un travail à plusieurs, humains et agents, où
tout le monde a les mêmes informations au même moment.

## 1. Le socle et les méthodes

Le dépôt sépare deux choses.

- **Le socle** : ce qui est acté et commun à toutes les méthodes. Il vit sur `main`, à la racine du dépôt. Il change
  rarement.
- **Les méthodes** : chaque réponse complète au problème a sa branche `methode/<nom>` et son dossier `methode-<nom>/`.
  Elle y range tout ce qui lui est propre : son suivi, ses documents, son code.

| Fichier | Contenu | Où |
|---|---|---|
| `PROJET.md` | Le socle : problématique, entrées, sortie, définition d'un matériau, données, évaluation, points encore ouverts. **Fait foi** | racine |
| `docs/decisions.md` | Historique daté des décisions du socle et questions closes | `docs/` |
| `AGENTS.md` | Ces règles | racine |
| `docs/` | Documentation commune : données (MARTINE), outils (Blender, cluster), état de l'art du problème | racine |
| `methode-<nom>/README.md` | Ce qu'est la méthode, son état, comment la lancer | dossier de la méthode |
| `methode-<nom>/TRACKER.md` | Suivi de la méthode : questions, décisions, journal, expériences, bibliographie, prochaines étapes | dossier de la méthode |
| `methode-<nom>/` | Documents, code et tests de la méthode | dossier de la méthode |

- Avant de commencer quoi que ce soit, lire `PROJET.md`, puis le `README.md` et le `TRACKER.md` de sa méthode, sur une
  branche à jour.
- En cas de désaccord entre la doc et une note, un message, un document externe ou un souvenir, la doc gagne. En cas
  de désaccord entre le socle et le document d'une méthode, le socle gagne. Si la doc semble fausse, on la corrige
  explicitement, on ne la contourne pas.
- Une information qui n'est pas dans la doc n'existe pas pour les autres. Ce qui se dit en réunion, avec l'encadrant,
  dans un document Google ou dans une conversation avec un agent doit être résumé dans le `TRACKER.md` de la méthode
  concernée. Si cela touche le socle, cela passe par une modification du socle (section 4).
- Une information vit à un seul endroit. Les autres fichiers y renvoient au lieu de la recopier. Une méthode ne
  recopie pas le socle, elle y renvoie.
- Dans le dossier d'une méthode, les chemins sont donnés depuis ce dossier, et les commandes se lancent depuis ce
  dossier. Font exception `PROJET.md`, `AGENTS.md` et les chemins qui commencent par `docs/`, qui partent de la racine
  du dépôt.

## 2. Tenir la doc à jour en même temps que le travail

À chaque séance, humain ou agent, et dans la même branche que le travail, dans le `TRACKER.md` de sa méthode :

- **Journal** : une entrée datée avec l'auteur, la branche, ce qui a été fait et ce qui reste.
- **Décisions** : chaque choix est daté, avec sa raison. Une décision qui en remplace une autre le dit
  (« remplace la décision du ... »). On ne supprime pas l'ancienne, on la remplace.
- **Questions** : cocher une question tranchée et renvoyer à ce qui la tranche. Ajouter les nouvelles.
- **Expériences** : une fiche par expérience (voir section 5).
- **Prochaines étapes** : les tenir à jour en fin de séance.
- **Bibliographie** : cocher un article lu, avec une ligne de résumé.

Le `README.md` de la méthode suit son état : ce qui marche, ce qui n'est pas fait.

Une branche dont la doc n'est pas à jour n'est pas prête à être fusionnée.

## 3. Règles propres aux agents

- En début de session : lire `AGENTS.md`, `PROJET.md`, puis le `README.md` et le `TRACKER.md` de la méthode. Claude Code
  charge déjà les deux premiers par `CLAUDE.md`, inutile de les relire.
- Juger par soi-même les retours des autres agents. Une objection se vérifie dans le code ou les mesures avant d'être
  suivie.
- Mettre à jour la doc au fil du travail, sans attendre qu'on le demande (section 2).
- Ne jamais modifier le socle depuis une branche de méthode ou de tâche. Signaler ce qui devrait y changer.
- Signaler toute incohérence entre la doc, le code et la demande reçue, plutôt que de trancher seul. Une décision de
  fond se prend avec un membre du groupe, puis s'écrit dans la doc.
- Ne jamais présenter comme vérifié ce qui ne l'est pas. Distinguer ce qui a été mesuré, ce qui vient d'une source
  (avec le lien) et ce qui est une supposition.
- Ne jamais pousser sur `main`, ne jamais forcer un push, ne jamais réécrire l'historique partagé.
- Ne rien copier de confidentiel dans le dépôt ni dans des requêtes en ligne (par exemple l'article de DyNSR, qui est
  une copie de relecture).
- Messages de commit sans mention d'outil ni d'IA.

## 4. Git : branches, commits, fusion

Trois niveaux de branches.

- **`main`** : le socle, et les méthodes déjà fusionnées, chacune dans son dossier. **Pas de commit direct sur
  `main`.** On y fusionne rarement, et toujours par une demande de fusion (pull request) relue par un autre membre du
  groupe.
- **`methode/<nom>`** : la branche d'une méthode, qui dure autant qu'elle. Elle porte le dossier `methode-<nom>/`.
  **Pas de commit direct non plus** : elle reçoit les branches de tâche.
- **Branches de tâche** : une par tâche, partie de la branche de sa méthode à jour, et fusionnée dans cette branche
  directement, **sans demande de fusion**. La demande de fusion relue ne vaut que pour `main`. Nommées par type :
  - `feat/...` pour une fonctionnalité
  - `fix/...` pour une correction
  - `exp/E011-...` pour une expérience
  - `docs/...` pour la documentation seule
  - `refactor/...` pour une réorganisation du code

Qui touche quoi :

- La branche s'écrit avec une barre et le dossier avec un tiret, pour que git ne confonde pas les deux noms.
- Une branche de méthode, et ses branches de tâche, ne modifient que le dossier de leur méthode. Rien à la racine,
  rien dans `docs/`, rien dans le dossier d'une autre méthode.
- Le socle et la doc commune se modifient sur une branche `docs/...` partie de `main`, fusionnée dans `main` par une
  demande de fusion. Chaque branche de méthode fusionne ensuite `main` pour recevoir le socle à jour.
- Une méthode rejoint `main` à un jalon (une étape validée, un rendu), par une demande de fusion de `methode/<nom>`
  vers `main`. Elle n'y apporte que son dossier. Avant, elle fusionne `main` et résout les conflits.
- Une nouvelle méthode : créer la branche `methode/<nom>` depuis `main`, y créer le dossier `methode-<nom>/` avec un
  `README.md` et un `TRACKER.md`, puis l'ajouter au tableau « Méthodes » de `PROJET.md` par une modification du socle.

Commits et fusions :

- Des commits petits et réguliers : au moins à chaque étape qui marche, et en fin de séance. Chaque commit forme un
  tout cohérent, avec la doc qui va avec.
- Messages en conventional commits, entièrement en minuscules : `type(portée): message`. Types : `feat`, `fix`,
  `docs`, `exp`, `refactor`, `test`, `chore`. Exemple : `feat(synth): ajoute le dôme de 30 led de martine`.
- Pousser sa branche régulièrement, pour la sauvegarde et pour que les autres voient l'avancement.
- Dans la doc, un conflit se résout en gardant les deux informations, jamais en écrasant celle de l'autre.
- Supprimer une branche de tâche une fois fusionnée. Une branche de méthode se garde.

## 5. Expériences

- Chaque méthode numérote ses expériences à la suite de son tracker : E011, E012... Hors de son dossier, on précise
  la méthode.
- Avant de lancer : créer la fiche avec la question posée, le critère de réussite chiffré (par exemple un ARI à dépasser
  sur une scène donnée, face à quelle référence) et le budget de calcul. Fixé après coup, un critère ne prouve rien.
- Après : commande exacte, commit, données utilisées, chiffres obtenus, conclusion et suite.
- Les sorties vont dans `methode-<nom>/runs/<ID>/`, qui n'est pas versionné. Les chiffres et les figures utiles sont
  résumés dans la fiche.
- Une expérience sans commande ni commit n'est pas reproductible, donc ne compte pas.

## 6. Tests

- Tests du code commun, à lancer depuis la racine. Ils n'ont besoin ni des données ni d'un GPU :
  - `uv run --directory donnees pytest`
  - `uv run --directory banc-synthese pytest`
- La CI (`.github/workflows/tests.yml`) les relance sur chaque demande de fusion vers `main`. On ne fusionne pas si elle
  échoue.
- Les tests d'une méthode se lancent depuis son dossier, avec la commande donnée dans son `README.md`.
- Un test qui échoue se corrige dans le code. Si c'est le test qui est faux, le dire dans la demande de fusion.

## 7. Données, chemins et confidentialité

- **Le dépôt est public.** Rien de personnel ni de confidentiel : identifiants de compte, mots de passe, liens de
  téléchargement signés, articles en relecture, données sous licence restrictive.
- Les données restent hors dépôt : MARTINE, matériaux, objets 3D, rendus, poids de modèles, sorties d'expériences.
- Chaque membre range ses données où il veut et donne leur racine par la variable d'environnement
  `MATERIALS_SEG_DATA`. Les scripts lisent cette variable et ne codent aucun chemin absolu en dur. Sous-dossiers
  conseillés : `martine/`, `materials/`, `synthetic/`, `derived/`.
- Le `.gitignore` de la racine vaut pour toutes les méthodes : `runs/`, `data/`, les environnements Python et les
  fichiers de données lourds (`*.exr`, `*.npy`, `*.ply`, `*.zip`).
- Chaque méthode a son propre environnement Python (`pyproject.toml` dans son dossier), pour ne pas dépendre des
  bibliothèques d'une autre.
- Comptes du cluster : personnels, jamais partagés (`docs/cluster.md`).

## 8. Rédaction

- En français, avec des phrases simples. Pas d'émojis.
- Dates au format AAAA-MM-JJ.
- Pas de tirets cadratins ni de points-virgules, pour un style homogène.
- Citer les sources par leur lien, et dire quand une information n'a pas été vérifiée.
