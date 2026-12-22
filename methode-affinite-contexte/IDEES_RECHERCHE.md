# Idées de recherche

Écrit le 2026-12-22, avant tout entraînement. Les faits sur les autres méthodes viennent de
`docs/eval-realistes-s09-s15.md` et des trackers de leurs branches. Les liens ont été trouvés par recherche, seuls les
résumés ont été lus.

## Ce qui bloque les méthodes actuelles

1. **La décision, plus que la mesure.** Toutes regroupent des régions par des décisions locales (arête par arête) avec
   un seuil. L'usure éclate alors un matériau en dizaines de groupes (`s11` : K = 62, `s12` : K = 57), et un Multicut
   sur graphe local fusionne ou détache des rubans dès que trop peu d'arêtes sont sûres.
2. **La couleur entre par le découpage.** Les frontières de régions suivent l'albédo, donc une recoloration change les
   régions et tout ce qui en dépend (|ΔARI| = 0,23 sur `s03_croisement` avec `exr_v1`).
3. **Brillance et micro-relief sont deux branches** choisies par le nom de la scène, alors que ce sont deux échelles du
   même phénomène : la distribution des pentes de la surface.
4. **En vue unique, 5 % de la surface seulement voit son reflet.** L'étiquette du reste ne peut venir que du contexte.

## Hypothèse principale : affinités prédites en contexte de scène

Un réseau lit toute la scène d'un coup et prédit, pour chaque paire de zones, la probabilité que ce soit le même
matériau **dans cette scène**. La partition est celle qui maximise la vraisemblance de toutes les paires, y compris
éloignées (regroupement par corrélation dense). K n'est ni donné ni réglé : une fusion est gagnante quand la somme des
log-cotes est positive.

- Le contexte apprend ce qu'est une variation interne (usure, veines) face à un vrai changement. Aucun seuil par scène.
- Le découpage en cellules est une grille fixe, aveugle à la couleur. La couleur n'est qu'un canal d'entrée, avec des
  permutations et des recolorations tirées au hasard à l'entraînement.
- Brillance et relief entrent ensemble : profil du reflet selon l'angle au miroir, en unités absolues (F0 = 0,04), et
  carte des pentes de la normale photométrique, lue par un petit réseau de convolution.
- Entraînement sur des scènes 3D procédurales calculées à la volée sur GPU, avec dispositifs d'éclairage tirés au hasard
  (P8), et avec exactement le même code de descripteurs que sur les vraies images.

Appuis : Set Transformer (http://proceedings.mlr.press/v97/lee19d/lee19d.pdf), Deep Amortized Clustering
(https://arxiv.org/abs/1909.13433), Neural Clustering Processes (https://proceedings.mlr.press/v119/pakman20a.html),
GASP (CVPR 2022) pour la liaison moyenne sur graphe signé, LEAN mapping
(https://userpages.cs.umbc.edu/olano/papers/lean/lean.pdf) pour le lien entre pentes et rugosité, sous-espaces de
couleur de Mallick et al. (IJCV 2008) pour l'excès spéculaire absolu.

**Réfutée si**, après deux essais courts : un homogène du palier 0 se divise, ou `exr_v1` fait bouger l'ARI de plus de
0,03 sur `s03` ou `s15`, ou l'ARI moyen à huit vues sur `s09` à `s15` ne dépasse pas 0,596 (meilleur score publié).

## Piste orthogonale A : requêtes de matériau

Remplacer les affinités par des requêtes apprises qui prédisent chacune un masque et une existence (Mask2Former,
AdaSlot). K devient le nombre de requêtes actives. À essayer si le regroupement des affinités est instable sur les
petites classes. Réfutée si K exact et ARI ne gagnent rien à entrées égales.

## Piste orthogonale B : ajustement par scène au moment du test

Affiner les affinités par auto-cohérence : mêmes pixels, sous-ensembles de LED et de vues différents, permutations de
couleur, puis moyenne des log-cotes (consensus par stabilité). Sans vérité, donc permis. Réfutée si les partitions sont
stables mais fausses, c'est-à-dire si l'accord entre sous-ensembles ne prédit pas l'erreur.

## Ce qu'on ne refait pas

Seuils sur RAG, Multicut à garde positive, BIC sur mélanges, GGX mono-lobe par objet, DINOv2 sans adaptation, choix des
vues par les reflets : essayés et abandonnés (trackers des autres méthodes).

## Risques connus d'avance

- **Écart simulateur-réel**, surtout sur l'usure texturée, les tissus et les inter-réflexions fortes.
- **Le banc sert de jeu de développement** : les scores de `s00` à `s15` guident les choix entre versions. Ce n'est pas
  une évaluation aveugle. Les lois du simulateur ne reprennent aucune scène, aucun matériau ni aucun maillage du banc.
- **Augmentation par recoloration** : l'entraînement tire des transformations de la même famille que `exr_v1` (couleur
  diffuse remplacée, excès gardé), avec des permutations, gains et courbes au hasard. Le contrôle mesure donc une
  invariance apprise, pas une invariance par construction.
