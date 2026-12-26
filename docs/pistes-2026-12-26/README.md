# Fréquences et pistes encore ouvertes, revue du 2026-12-26

Revue de `main`, des huit branches de méthode et des branches `exp/E047-gpu`, `exp/E076-simulateur` (commit `b5888ee`) et
`feat/annotation-incertitude` (commit `361a7f9`). C'est une analyse et des propositions, pas une décision du socle. Les scores cités viennent des suivis et
n'ont pas été recalculés. Seul le mini-essai de la section 2 est nouveau.

## 1. Les fréquences spatiales ont déjà servi, et elles aident

| Où | Ce qui a été fait | Résultat |
|---|---|---|
| `ajustement-physique`, E077a | Fourier, Gabor et ondelettes, pour séparer une impression d'un relief, en simulation | L'énergie seule confond les deux (AUC de 0,000 à 0,005). La variation d'une LED à l'autre, signe gardé, les sépare (0,998 à 1,000). La frontière déborde de 1 à 3 mm, les pentes d'E074b la placent mieux |
| `affinite-contexte`, E005 | `texture()` : énergie des pentes dans trois bandes, sens du relief | `s09_relief` passe de 0 à 0,497 d'ARI. Ces canaux sont dans tous les réseaux depuis, N et N2 compris |
| `spectral-physique`, E007 | Relief fin par échelles | Le retirer fait perdre 0,183 d'ARI en moyenne sur six scènes |
| `dino-microrelief`, E001 et E002 | Ondelettes orientées (WPHC) | Utiles à une vue, pas à huit. DINOv2 adapté fait mieux |
| `hybride-unifie`, E013 et E014 | Micro-pentes données au réseau | Aident `s09` et `s10`, abîment les objets lisses. Désactivées |

E076, E077 et E078 du plan S30 n'ont jamais été lancées. E078 devait mesurer l'apport propre des fréquences.

**Conclusion.** Une transformée de Fourier des photos brutes est à écarter : un motif imprimé y ressemble à une trame, et P1 dit que
l'impression ne compte pas. Les fréquences doivent porter sur ce qui change avec la LED.

```mermaid
flowchart LR
  P[8 photos par pose, 30 LED] --> S[Stéréophotométrie]
  S --> R[Reflet selon l'angle au miroir]
  S --> N[Pentes du relief fin, photo de référence seule]
  N --> T["texture() : 3 bandes de fréquence"]
  N --> C[Petites convolutions]
  R --> X[Transformeur]
  T --> X
  C --> X
  X --> A[Affinités] --> K[Partition et nombre de matières]
```

## 2. Ce qui manque aux bandes actuelles

Lu dans `affinite_contexte/descripteurs.py` : les bandes sont en pixels et non en millimètres, dans le plan de l'image et non de la
surface, et seule la photo de référence y entre. Les autres photos sont réduites à une mesure par cellule, donc leur relief est perdu.

**Mini-essai idéal** : plaque texturée, pentes parfaites plus un bruit, trois graines. Ni photo, ni reflet, ni ombre. Il borne ce qu'on
peut espérer, il ne prouve aucun gain de segmentation. Aucun critère n'était écrit avant.

```
python docs/pistes-2026-12-26/essai_bandes_frequence.py <dossier methode-affinite-contexte de la branche exp/E076-simulateur>
```

| Pixel, pente du relief, bruit | Tissages de 1,5 et 2,0 mm, AUC : actuel, 8 bandes | Tissage et grain, AUC : actuel, 8 bandes | Écart créé par l'inclinaison | Écart créé par un autre tissage |
|---|---|---|---|---|
| 0,24 mm, 0,10, 0,01 | 0,99, 0,99 | 0,95, 0,97 | 1,82 | 1,67 |
| 0,24 mm, 0,03, 0,02 | 0,99, 0,99 | 0,84, 0,94 | 1,48 | 1,45 |
| 0,49 mm, 0,10, 0,01 | 0,97, 0,97 | 0,98, 0,94 | 1,25 | 1,19 |
| 0,49 mm, 0,03, 0,02 | 0,72, 0,96 | 0,80, 0,87 | 0,56 | 0,39 |

Les deux dernières colonnes sont en écarts types internes de `texture()`, pour un même tissu vu de face puis à 50 à 60 degrés, et pour deux
tissages vus de face.

- **Sur un relief net, plus de bandes n'apporte presque rien.** Le gain n'existe que pour un relief faible et bruité, surtout en d8.
- **Pencher un tissu change ces canaux autant que changer de tissu.** Le réseau connaît la normale et peut apprendre à l'excuser. Rien ne
  montre qu'il y arrive. C'est une explication possible, non vérifiée, des cartes qui changent d'une pose à l'autre (question S15).
- **Ramener les fréquences au plan tangent ne suffit pas** : l'écart dû à l'inclinaison monte même à 4,1 en d4, car une vue penchée perd les
  bandes les plus fines. Il vaut mieux lire le relief dans la photo qui voit le point le plus de face.

**Deux raisons de rester prudent.** L'encodeur de relief en d4 essayé dans `DIRECTIONS.md` n'a tenu qu'un critère sur trois. Et la règle
des tissus proposée le 2026-12-26 dit qu'un même tissu dont le tissage change reste un matériau : un descripteur plus fin le couperait.

## 3. Pistes pas encore explorées

Recherche par mots-clés dans les suivis et le code de toutes les branches. Coûts calculés à 1,40 € HT par heure de L40S, tarif déduit des deux
missions précédentes (39,44 € pour 28,2 h). Les durées non mesurées sont marquées [estimé].

| Rang | Piste | Pourquoi | Risque | Coût |
|---|---|---|---|---|
| 1 | Relire et valider les annotations de `moka_pot`, `minotaur`, `buddha` et `sneakers` | Sans elles, aucun progrès sur le réel ne se mesure. Propositions prêtes sur `feat/annotation-incertitude` | Aucun | Pas de GPU |
| 2 | Une seule carte de surface avec N et N2 | E069 l'a faite avec R1 et R2 : accord entre poses de 0,37 à 0,93 sur `moka_pot`. Jamais refaite avec N et N2 | Grave l'erreur quand la majorité des vues se trompe | 1 à 2 h [estimé], moins de 3 € |
| 3 | 10 000 scènes au lieu de 1 000, à nombre de pas égal | N a relu 55 fois chaque scène. La variété n'a jamais été variée seule | Prolonger une même loi n'a rien donné (u04, E026) | 3 h 30 de production, 5 €, puis 2 h 30 par réseau |
| 4 | Relief lu dans la photo la plus de face, avec huit bandes en millimètres | Section 2. **Préparé : fiche E085 de `methode-affinite-contexte/`** | Peut couper un même tissu | Porte puis deux graines, environ 10 € |
| 5 | Apprendre sans étiquettes sur de vraies photos, par accord entre poses et entre LED | `moka_pot` et `sneakers` restent au bord de la loi simulée (E083) | Tout réunir satisfait l'accord. Décision du groupe | [non estimé] |
| 6 | Variation fine du reflet d'une LED à l'autre, par tranche d'angle | Les pentes supposent une surface mate. E077a montre un signal sur l'intensité brute, sensible à la saturation et aux reflets | Un métal brossé et un métal poli comptent pour un seul matériau dans la règle proposée | Processeur d'abord |
| 7 | Flou des bords d'ombre portée, pour les matières translucides | Aucune trace dans les suivis. Peut servir à `lego` | Forme et matière peuvent donner le même bord ([CVPR 2015](https://ri.cmu.edu/publications/on-the-appearance-of-translucent-edges)) | Processeur d'abord |

Hors classement : donner au réseau d'affinités le relief lu par DINOv2 n'a jamais été essayé, mais dépend de Q13. L'analyse fréquentielle dans le
domaine des angles ([Wiersma et al., SIGGRAPH 2025](https://arxiv.org/abs/2406.17774)) donne une incertitude par point. Elle viserait surtout la vue
unique, où les log-cotes sont trop sûres.

**Ordre proposé, corrigé le même jour.** Une première version de cette page testait les pistes 3 et 4 ensemble, sur 10 000 scènes neuves, pour 19 €. La lecture du code montre
mieux : les deux lots de 1 000 scènes de N et N2 sont publiés avec les pentes de quatre vues par scène, au pixel. La piste 4 se juge donc d'abord seule, contre N et N2 déjà entraînés,
sans refaire une scène. La piste 3 vient après, avec les canaux qui auront gagné. Une porte d'environ une heure vérifie avant tout entraînement que l'inclinaison est bien en cause.
Critères, budget et réserves : fiche E085 de `methode-affinite-contexte/TRACKER.md`.

## 4. Incohérences à trancher

- **Règle de vérité.** P1 sépare deux points qui réagissent différemment, rugosité comprise. Les branches récentes comptent un métal brut et poli pour un
  matériau, et un même tissu à deux tissages aussi, mais deux plastiques poli et mat pour deux. Le socle doit trancher avant tout nouvel entraînement.
- **Axe du support** (E049). Prendre pour verticale la direction moyenne des caméras penche de 1,5 à 7 degrés et déclare allumées des LED cachées. La même
  règle est dans le code de `reseau-regions` (`geometrie.py`), `dino-microrelief` (`io_scene.py`) et `hybride-unifie`. L'effet sur leurs scores n'est pas mesuré.
- **Séparabilité de 96 % dans `dino-microrelief`.** Les régions de test sont tirées au hasard dans la même photo que celles d'apprentissage (`diagnostics.py`), donc
  souvent voisines : ce taux est trop optimiste. Il repose aussi, comme l'ARI de 0,636, sur l'ancienne annotation de `sneakers`, que la nouvelle
  proposition déconseille pour juger une méthode.
- **`PROJET.md` est en retard** : il décrit encore t09 pour `affinite-contexte`. N et N2 sont sur `exp/E076-simulateur`, pas encore fusionnée dans sa méthode.
