# Décisions actées et questions closes du socle

Historique du socle : ce qui a été décidé, quand et pourquoi. Ce document fait partie du socle et suit les mêmes règles
que `PROJET.md` (`AGENTS.md`, section 4). L'état en vigueur est dans le texte de `PROJET.md`, qui fait foi.

## Décisions actées

Chaque décision est datée, avec sa raison. Une décision qui en remplace une autre le dit. On ne supprime pas une
ancienne décision. Les décisions propres à une méthode sont dans son `TRACKER.md`.

| Date | Décision | Raison |
|---|---|---|
| 2026-12-04 | Données de synthèse avec Blender 4.2.8 (module du cluster, même version en portable sur le PC), Cycles, Principled BSDF en GGX simple, EXR linéaire, sans débruitage, sans échantillonnage adaptatif, sans écrêtage, graine par vue | Rendus reproductibles et photométrie non faussée |
| 2026-12-11 | Objectif recadré avec les encadrants : segmenter par matériau à partir des images multi-vues et multi-éclairages, et d'un modèle 3D, sans cartes de réflectance estimées au préalable. Remplace tous les caps précédents | Demande des encadrants |
| 2026-12-11 | Avant toute implémentation, délimiter la problématique (P1 à P7) et analyser l'état de l'art | Demande des encadrants et du groupe |
| 2026-12-11 | Développement sur un jeu de synthèse Blender qui ressemble au plus près à MARTINE pour les matériaux et le dispositif, sur des formes aléatoires | Vérité terrain exacte, cas pièges à volonté, entrées au plus près du réel. La forme importe peu en principe |
| 2026-12-11 | DyNSR mis de côté. À terme, une méthode qui fonctionne pourra y être intégrée | Demande des encadrants |
| 2026-12-11 | Délimitation : un matériau est défini par son comportement sous l'éclairage, couleur libre (P1). LED calibrées (P3). Nombre de matériaux toujours estimé (P4). Sortie sur une vue, puis sur le maillage (P7). Aucun matériau exclu au départ, transparents et translucides inclus mais à risque (P5) | Choix du groupe, avec l'encadrant pour P5 |
| 2026-12-11 | Données réelles : MARTINE (30 LED), pas le dispositif des encadrants (126 poses, 16 LED). Entrées de la méthode : uniquement les photos (avec caméras et LED calibrées) et un modèle 3D | Réponses de l'encadrant (Q2, Q7) |
| 2026-12-11 | Un même matériau en deux couleurs reste un seul matériau. Sortie : une carte abstraite (« matériau 1, matériau 2... »), sans noms ni propriétés. Réglages : 84 poses et 30 LED, comme MARTINE | Réponses de l'encadrant |
| 2026-12-11 | Scène piège du jeu de synthèse : 3 zones de couleur et 3 zones de matériau qui se croisent, chaque matériau sur 2 couleurs | Idée de l'encadrant : mesure directement si la méthode ignore l'albédo |
| 2026-12-11 | Tous les rendus Blender, leurs sorties et les scripts de rendu non commités supprimés. Restent les données sources et le savoir-faire écrit dans `docs/` | Repartir proprement sur la nouvelle problématique |
| 2026-12-11 | Alignement avec le document de Mathis (« Segmentation d'objets par matériaux : état de l'art et pipeline proposé »). On garde notre définition du matériau : l'albédo ne doit jouer aucun rôle, l'identité visuelle de SAMa et Materialistic est écartée | Choix du groupe |
| 2026-12-11 | Données : MARTINE et le jeu de synthèse Blender. OpenIllumination ou un autre jeu si MARTINE manque d'objets à plusieurs matériaux. Objaverse si la forme s'avère importer | Choix du groupe |
| 2026-12-11 | Annotation : quelques objets réels pourront être annotés à la main, sans que ce soit le gros du travail. Les chiffres viennent surtout du synthétique. Remplace « pas d'étiquettes pour MARTINE » | Choix du groupe |
| 2026-12-11 | Géométrie (P2, Q10) : pas encore tranchée. Provisoirement, maillage scanné de MARTINE et maillage exact du synthétique | Choix du groupe |
| 2026-12-11 | La documentation est versionnée dans le dépôt et fait foi. Remplace la décision du 2026-12-04 qui la gardait locale | Coordination du groupe : tout le monde a les mêmes informations |
| 2026-12-11 | Travail en branches, commits réguliers, revue avant fusion dans `main`, mise à jour de la doc dans la même branche que le travail (règles dans `AGENTS.md`) | Travail à plusieurs, humains et agents, sans perte d'information |
| 2026-12-11 | L'article de DyNSR (copie de relecture confidentielle) ne doit pas être dans le dépôt, qui est public | Confidentialité de la relecture |
| 2026-12-11 | Calcul sobre : environ 5 jours d'utilisation du cluster, nombre de L40S en parallèle à demander (Q17). Pas de ré-entraînement d'un gros modèle. Remplace « le réseau peut être gros, entraîné sur le cluster », décision de méthode du même jour | Le calcul est pris sur le quota de l'encadrant, à ne pas épuiser |
| 2026-12-11 | Le relief fin de la surface fait partie du matériau : un tissu et un caoutchouc de même couleur sont deux matériaux, même mats tous les deux. Un motif imprimé reste de la couleur et ne compte pas. Précise P1, **à confirmer avec les encadrants** (Q15) | Choix du groupe, à partir de `sneakers`, faite de plusieurs matières surtout blanches. Une définition limitée aux reflets les aurait réunies |
| 2026-12-11 | Indépendance au dispositif (P8) : une méthode doit fonctionner sur n'importe quel jeu multi-vues et multi-éclairages calibré, quelle que soit la disposition des lumières. À démontrer sur un second jeu | Exigence du groupe. MARTINE n'est que le jeu de développement |
| 2026-12-12 | Objets réels de test, dans cet ordre : `rock` (référence mate d'une seule matière), les deux sphères de calibration, `moka_pot`, `plate`, `sneakers`, puis `lego` en dernier, comme cas difficile. Remplace `lego` comme premier objet | Sur `lego`, le bon résultat est « un seul groupe », qu'une méthode qui ne sépare rien obtient aussi, et son plastique translucide sort du modèle |
| 2026-12-12 | Le dépôt sépare le socle et les méthodes. `main` porte le socle, chaque méthode a sa branche `methode/<nom>` et son dossier `methode-<nom>/`, avec son propre `TRACKER.md`. Le choix d'une méthode (P6) sort du socle. Précise la décision du 2026-12-11 sur le travail en branches | Demande d'un membre du groupe : `main` doit rester une référence sûre et stable, et le projet peut porter plusieurs méthodes |
| 2026-12-12 | Le relief fin fait partie du matériau : un tissu et un caoutchouc de même couleur sont deux matériaux. Confirme la décision du groupe du 2026-12-11 (Q15) | Réponse des encadrants |
| 2026-12-12 | Deux métaux de couleurs différentes et de même rugosité (or et acier polis) sont deux matériaux. Pour un métal, la couleur du reflet fait partie du matériau. Précise P1, qui disait « quelle que soit la couleur » (Q14) | Réponse des encadrants |
| 2026-12-12 | Une rugosité qui varie dans l'espace (veines du bois) reste un seul matériau. L'écart minimal entre deux matériaux n'est pas fixé, il est à mesurer (Q15) | Réponse des encadrants |
| 2026-12-12 | Tout point reçoit un matériau. Pas de zone « incertaine » ni « hors modèle » sans étiquette (Q16) | Réponse des encadrants |
| 2026-12-12 | L'ajustement physique reste une piste sur sa branche. `main` ne valide aucune méthode pour l'instant (P6) | Choix des encadrants |
| 2026-12-12 | Maillages des autres objets de MARTINE et BRDF MERL acceptés, téléchargés seulement au moment voulu | Réponse des encadrants. Place disque limitée |
| 2026-12-13 | Une branche de tâche se fusionne dans la branche de sa méthode sans demande de fusion. La demande de fusion relue ne reste obligatoire que vers `main`. Précise la décision du 2026-12-11 sur le travail en branches | Demande d'un membre du groupe |
| 2026-12-14 | Données partagées : un dépôt de données public sur Hugging Face porte le banc de synthèse et les labels des objets réels. MARTINE se télécharge depuis Harvard Dataverse, version 4.0 figée, sans être recopié. Le paquet `donnees/` fait les téléchargements à la demande. Chaque membre garde un cache local rempli à la demande (`docs/donnees-partagees.md`). Remplace, pour le banc, l'archivage sur Google Drive prévu dans `docs/banc-synthese.md` (branche `feat/banc-synthese`) | Place disque insuffisante, données identiques pour tous, accès depuis le cluster. Google Drive limite les requêtes et demande un accès OAuth à chacun |
| 2026-12-14 | Les éléments de MARTINE 4.0 utilisés par le groupe (images MVPS, maillages, calibration, docs) sont copiés sur le dépôt Hugging Face, source par défaut du paquet `donnees/`, avec Dataverse en secours. Remplace « sans être recopié » dans la décision précédente | Choix d'un membre du groupe : une seule source pour tout le groupe. Licence CC BY 4.0, attribution dans la fiche du jeu. Copies vérifiées contre les MD5 de Dataverse |
| 2026-12-14 | Résolutions : d8 et d4, d2 sur quelques objets et scènes, pas de d1 | MARTINE n'a pas de d1 en MVPS. Un rendu en d1 coûte 64 fois le d8 |
| 2026-12-14 | Annotation des objets réels : une seule fois, sur le maillage scanné, à partir de masques peints sur quelques vues. Les cartes par vue se calculent par projection. Format identique à la vérité du banc, publié et versionné (`docs/annotation.md`). Précise la décision du 2026-12-11 sur l'annotation (Q11) | Tout le groupe évalue sur la même vérité terrain. Une annotation 3D donne les 84 vues à toutes les résolutions |
| 2026-12-15 | P1. L'albédo peut intervenir à toute étape, y compris dans la décision finale. Remplace la restriction sur son usage dans la ligne du 2026-12-11 sur l'alignement avec le document de Mathis. Le contrôle par recoloration évalue la robustesse de la segmentation | Rectification de Mathis. La définition des classes à retrouver et le choix des indices pour les prédire sont deux questions distinctes |
| 2026-12-19 | Banc de synthèse : scènes réalistes en d4 (relief fin en vrai déplacement, basket multi-matières), rendues avec Blender 5.2.6 LTS. Les scènes paramétriques en d8 restent en 4.2.8. Précise la décision du 2026-12-04 sur Blender | Choix d'un membre du groupe, pour le réalisme (rugosité diffuse d'Oren-Nayar, diffusion sous la surface). Radiométrie et somme des LED identiques à 4.2.8, mesurées le 2026-12-19 (`docs/banc-synthese.md`) |
| 2026-12-19 | Calcul sobre : ordre de grandeur de 10 à 20 jours-GPU sur Vulcan (voire un peu plus), répartis sur plusieurs GPU sur environ 5 à 10 jours réels au maximum. La limite reste floue, sans plafond net, avec pour seule règle de ne pas abuser (par exemple, 300 jours-GPU serait excessif). Remplace la décision du 2026-12-11 sur les 5 jours d'utilisation du cluster | Recadrage du budget de calcul en jours-GPU cumulés plutôt qu'en jours calendaires, tout en préservant la priorité de l'allocation de l'encadrant |
| 2026-12-22 | L'historique des décisions et les questions closes passent de `PROJET.md` à `docs/decisions.md`. Chaque expérience fixe un critère de réussite chiffré avant d'être lancée. Une CI relance les tests du code commun à chaque demande de fusion vers `main` | Demande d'un membre du groupe. `PROJET.md` est chargé en entier à chaque session d'agent, l'historique y prenait plus d'un quart de la place |
| 2026-12-24 | Le code commun vit à la racine de `main` : `donnees/` et `banc-synthese/`, chacun avec son environnement et ses tests. Clôt le point ouvert « Code commun des données » | Déjà en place depuis les fusions du 2026-12-14 et du 2026-12-19. Les huit méthodes dépendent de `donnees/`, et `AGENTS.md` (section 6) en donne les tests |
| 2026-12-26 | Un même métal, brut à un endroit et poli à un autre avec une limite nette, fait un seul matériau. Une finition seule ne sépare pas deux matières. Une variante admise, « finitions séparées », est notée à côté : les deux scores se donnent toujours ensemble. Précise P1 et Q15 | Choix d'un membre du groupe, à partir des nervures de `moka_pot`. Le cas sera difficile pour nos méthodes : séparer les deux finitions est accepté si c'est le seul défaut d'un bon résultat |
| 2026-12-26 | La vérité des objets réels peut contenir des zones incertaines, avec leur raison. Elles valent 255 et sortent de la note. S'y ajoutent des paires de points et des variantes fixées avant toute note (`docs/annotation.md`). Ne change pas Q16, qui porte sur la sortie des méthodes. Complète la décision du 2026-12-14 sur l'annotation | Les annotations rangeaient aussi ce dont l'annotateur doutait, donc un score sur le réel ne prouvait rien |
| 2026-12-26 | Un même tissu dont le motif de tissage change reste un seul matériau, comme un métal brut et poli. Deux tissus différents restent deux matériaux, à cause de leur relief fin. Précise P1 | Choix d'un membre du groupe, avant d'annoter `sneakers` |
| 2026-12-26 | Une matière reste la même quelle que soit sa couleur et quel que soit son état : sale, rayée, usée ou ternie. Une couche posée sur une autre matière (peinture sur métal) reste une matière à part. Précise P1 | Choix d'un membre du groupe, avant d'annoter `buddha` et `sneakers`. La seconde phrase est l'interprétation retenue pour annoter, à confirmer |

## Questions closes

- **Q2. Entrées.** Répondu le 2026-12-11 : uniquement les photos et le modèle 3D. Les caméras et la calibration des
  LED accompagnent les photos de MARTINE (P3).
- **Q3. Segmentation de référence des objets réels.** Répondu le 2026-12-11 : il n'y en a pas. C'est un sujet de
  recherche, l'objectif est de faire mieux que les solutions existantes.
- **Q7. Dispositif.** Répondu le 2026-12-11 : celui des encadrants a 126 poses et 16 LED, mais le projet part sur les
  données de MARTINE (30 LED).
- **Q9. Étiquettes de matériau de MARTINE.** Répondu le 2026-12-11 : l'encadrant n'en a pas (voir Q11).
- **Q11. Annotation.** Tranché le 2026-12-11 : on pourra annoter à la main quelques objets, mais ce n'est pas le gros
  du travail. Les chiffres viennent surtout du jeu de synthèse, et le reste de MARTINE sert à une vérification à
  l'œil.
- **Q14. Deux métaux de couleurs différentes.** Répondu le 2026-12-12 par les encadrants : l'or et l'acier polis, de
  même rugosité, sont deux matériaux. Pour un métal, la couleur du reflet fait partie du matériau.
- **Q16. Zones incertaines.** Répondu le 2026-12-12 par les encadrants : non. Tout point reçoit un matériau, même
  quand la méthode hésite.
