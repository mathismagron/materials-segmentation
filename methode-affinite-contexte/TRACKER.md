# Suivi de la méthode « affinités en contexte »

Règles communes dans `AGENTS.md`, socle dans `PROJET.md`. Idées et risques dans `IDEES_RECHERCHE.md`. Les commandes se
lancent depuis `methode-affinite-contexte/`.

## Critères visés

Fixés par la demande du 2026-12-22, avant tout entraînement.

| Palier | Critère |
|---|---|
| 0 | `verite_open_count = 0`, couverture 100 %, aucune constante de dispositif ni nom d'objet dans la méthode |
| 0 | K = 1 sur `rock`, les deux sphères, `s04_facettes`, `s06b_rugosite_variable`. Les deux sphères séparées entre elles |
| 0 | `exr_v1` sur `s03_croisement` et `s15_tore_croisement` : \|ΔARI\| ≤ 0,03 et K = 3 dans les trois modes |
| 1 | `moka_pot` à plusieurs poses : ARI et mSym ≥ 0,94, K = 3 |
| 1 | `banc_poses` (43 cas) : ARI et mSym ≥ 0,90, K exact sur au moins 41 cas |
| 1 | `s09` à `s15`, huit vues : ARI moyen ≥ 0,78, mSym moyen ≥ 0,70, et planchers par scène (0,70, 0,70, 0,45, 0,65, 0,93, 0,93, 0,93) |
| 1 | Vue unique : ARI moyen ≥ 0,55 sur `s09` à `s15`, ≥ 0,70 en d8 |
| 1 | `sneakers`, huit vues : ARI ≥ 0,55 |
| 2 | `lego` : briques opaques en un seul groupe. Verre à la pose 24 : double notation |

## Questions

- [ ] S1. Un réseau entraîné sur des scènes simulées seulement se transfère-t-il aux vraies photos ?
- [ ] S2. L'invariance à la recoloration tient-elle sur `s03` et `s15` sans découpage par la couleur ?
- [ ] S3. K sort-il juste du regroupement par corrélation, sans pénalité ni seuil par scène ?
- [ ] S4. Que gagne le contexte de scène sur des affinités calculées paire par paire ?
- [x] S5. Les LED de MARTINE s'écartent-elles de leur calibration ? Non : 1 % au plus sur la sphère mate, contre 5 à 15 %
  sur `rock`. L'écart vu sur `rock` ne vient donc sans doute pas des LED, sauf dérive entre les deux séances
  (`affinite_contexte/calibration.json`).

## Décisions

| Date | Décision | Raison |
|---|---|---|
| 2026-12-22 | Affinités prédites en contexte de scène, puis regroupement par corrélation dense | Les méthodes précédentes échouent sur la décision, pas sur la mesure |
| 2026-12-22 | Un seul code de descripteurs pour les vraies images et le simulateur | Un écart de calcul entre les deux serait un écart simulateur-réel de plus |
| 2026-12-22 | Grille fixe de cellules, sans découpage par la couleur | Une recoloration ne doit pas changer les régions |
| 2026-12-22 | Gains de LED laissés à 1, échelle RVB lue sur la sphère mate (albédo supposé 0,95) | S5. La teinte trouvée est celle que le banc avait supposée |
| 2026-12-22 | La vérité ne quitte pas le PC : cartes prédites sur Modal, notées en local | Aucune fuite possible pendant la prédiction |

## Expériences

### E001. Première version, entraînement court

- **Hypothèse** : 13 min d'entraînement sur L40S suffisent pour voir si les affinités apprises en simulation se
  transfèrent.
- **Réfutée si** : ARI de `moka_pot` (pose 0) sous 0,5 et ARI de `s03_croisement` sous 0,5 après cet essai et un second.
- **Commande** : `modal run modal_app.py::train --nom t01 --options '{"minutes":13,"reserve":160,"eval_toutes":4}'`
- **Résultat** : à venir.

## Journal

- **2026-12-22** (branche `feat/affinite-contexte-socle`) : lecture, caches, `exr_v1` contrôlé au bit près contre la
  branche d'origine, descripteurs, simulateur, réseau, partition, lanceur Modal, tests.
