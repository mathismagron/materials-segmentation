# E077a. Impression ou relief de même période, essai exploratoire

2026-12-15 · Essai 1B du [plan S30](plan-s30-idees-mathis.md), idée de Mathis sur les fréquences spatiales.
Fiche avant calcul, protocole et critère : [suivi, E077a](TRACKER.md#e077a-s30-essai-exploratoire-impression-contre-relief).
E076 n'est pas fait. E077a a été lancé d'abord, à la demande de Mathis, avec sa propre fiche, écrite en même
temps que la fiche E077 du [manifeste du lot réservé](lot-reserve-s30.md) et différente d'elle. Décision de Mathis
du 2026-12-15 : cet essai est exploratoire, numéroté E077a, et la fiche E077 du manifeste reste à faire. Il a
utilisé l'orientation 30°, que le manifeste réserve (voir ses points ouverts).

## Résumé

Tout est mesuré en simulation idéale : plaque lambertienne, lumières lointaines, sans ombre portée.

- **Ce qui sépare l'impression du relief, c'est la variation selon la LED, pas la fréquence.** À même période,
  l'énergie de texture moyennée sur les LED classe l'impression comme du relief. Son AUC face au relief vaut
  0,000 à 0,005 sur la réserve, quelle que soit la représentation. L'albédo estimé ou exact ne voit que
  l'impression, comme prévu.
- **Il faut garder la phase ou le signe.** Sur l'intensité brute, sans modèle 3D, la part qui varie d'une LED
  à l'autre sépare parfaitement les deux cas avec Gabor complexe (AUC 1,000 sur la réserve) et avec les
  ondelettes signées (0,998 à 1,000). Les mêmes mesures sur l'énergie seule (Fourier local, énergie de Gabor)
  tombent à 0,85 à 0,88, et à 0,53 à 0,62 sur le couple impression contre relief.
- **Le résidu après retrait du diffus prédit sépare tout**, avec toutes les représentations (AUC 1,000). Une
  impression seule ne crée aucune fausse frontière avec Gabor ou Fourier sur le résidu (192/192).
- **La frontière est trouvée mais mal placée.** Le piège (lisse imprimé contre relief uni) et le relief seul
  donnent toujours deux classes, mais la zone de relief déborde de 1 à 3 mm côté lisse. Avec le critère fixé
  avant calcul (ARI et F-score à 0,50 mm au moins 0,90), la meilleure mesure fréquentielle réussit 225 cas
  sur 1 152, le témoin E074b 454.
- **Critère de retenue non tenu.** Aucune mesure fréquentielle ne bat le témoin des pentes d'E074b, qui
  détecte aussi bien et place mieux la frontière.
- **Faux reliefs.** Une saturation ou un recalage d'un pixel de la moitié des LED font prendre l'impression
  seule pour du relief, avec toutes les mesures fréquentielles. Le témoin E074b résiste au recalage, mais
  seulement parce que ses deux moitiés de LED suivent le même découpage pair et impair que le défaut simulé.

## Ce qui a été mesuré

Scènes, facteurs, signaux et représentations : voir la fiche. 2 616 cas de développement (P = 2 mm) et 5 208 de
réserve (P = 1,6 et 2,4 mm), 30 LED, deux dômes, deux pas. Un seuil par mesure, fixé sur les scènes uniformes
du développement, appliqué tel quel à la réserve. Une scène uniforme réussit si toute la plaque reçoit la bonne
classe à 1 % près. Une scène à frontière réussit si elle a deux classes, un ARI et un F-score à 0,50 mm d'au moins
0,90. La réserve n'a été lue qu'une fois, après le calcul complet.

### Réserve, mesures principales

AUC sur les pixels des scènes uniformes, pour P = 1,6 / 2,4 mm. Réussites par scène.

| Mesure | AUC | AUC impression contre relief | Lisse imprimée | Relief uni | Impression seule, lisse | Relief seul | Piège |
|---|---|---|---|---|---|---|---|
| Énergie de Gabor, intensité (aveugle à la LED) | 0,560 / 0,448 | 0,000 / 0,000 | 0/192 | 192/192 | 0/192 | 0/1152 | 0/1152 |
| Énergie de Gabor, albédo estimé | 0,541 / 0,428 | 0,000 / 0,000 | 0/192 | 59/192 | 0/192 | 0/1152 | 0/1152 |
| Variation, Fourier local, intensité | 0,876 / 0,853 | 0,571 / 0,565 | 150/192 | 24/192 | 156/192 | 192/1152 | 11/1152 |
| Variation, énergie de Gabor, intensité | 0,880 / 0,878 | 0,532 / 0,617 | 150/192 | 24/192 | 150/192 | 129/1152 | 17/1152 |
| Variation, Gabor complexe, intensité | 1,000 / 1,000 | 1,000 / 1,000 | 170/192 | 192/192 | 170/192 | 144/1152 | 145/1152 |
| Variation, ondelettes signées, intensité | 1,000 / 0,998 | 1,000 / 0,999 | 96/192 | 181/192 | 105/192 | 205/1152 | 233/1152 |
| Variation, Fourier local, résidu | 1,000 / 1,000 | 1,000 / 1,000 | 192/192 | 192/192 | 192/192 | 133/1152 | 144/1152 |
| Variation, Gabor complexe, résidu | 1,000 / 1,000 | 1,000 / 1,000 | 192/192 | 192/192 | 192/192 | 182/1152 | 160/1152 |
| Variation, ondelettes signées, résidu | 1,000 / 1,000 | 1,000 / 1,000 | 150/192 | 180/192 | 165/192 | 225/1152 | 216/1152 |
| Témoin E074b, covariance des pentes | 1,000 / 1,000 | 1,000 / 1,000 | 192/192 | 192/192 | 192/192 | 454/1152 | 452/1152 |

Les tableaux complets (21 mesures, huit scènes, détail par facteur) se recalculent avec `matseg/bilan_e077a.py`.
Le développement donne les mêmes conclusions.

### Pourquoi les frontières échouent

Sur le piège et le relief seul, toutes les mesures donnent deux classes dans 100 % des cas. L'échec vient du
placement. La part classée relief vaut en moyenne 0,52 à 0,54 au lieu de 0,50 : le relief déborde de 1 à 3 mm.
Le débordement croît avec le contraste de la mesure. Au développement, avec Gabor complexe sur le résidu, aucun
cas ne réussit à 7° ni avec le dôme ouvert, alors que le dôme serré à 3,5° réussit 36 à 63 cas sur 72. Le seuil
est placé au milieu de l'écart entre les scènes uniformes, donc près du plancher de bruit. Un signal fort passe ce
seuil loin du bord, à travers le support des filtres (jusqu'à 1,9 mm pour Gabor) et le lissage de 1 mm. Le témoin
E074b a le même défaut pour la moitié des phases, comme dans E074c.

### Faux reliefs

Piège, impression seule, lisse imprimée et relief uni, P = 2 mm, 3,5°, dôme serré, 0,25 mm, trois graines.
Réussites sur 3 pour chaque scène, dans cet ordre.

| Défaut | Gabor complexe, intensité | Ondelettes, intensité | Gabor complexe, résidu | Ondelettes, résidu | Fourier, résidu | Témoin E074b |
|---|---|---|---|---|---|---|
| aucun | 0 3 3 3 | 3 3 3 3 | 0 3 3 3 | 3 3 3 3 | 0 3 3 3 | 3 3 3 3 |
| bruit additif seul | 0 3 3 3 | 3 3 3 3 | 0 3 3 3 | 2 3 3 3 | 0 3 3 3 | 3 3 3 3 |
| bruit proportionnel seul | 0 3 3 3 | 3 3 3 3 | 0 3 3 3 | 3 3 3 3 | 0 3 3 3 | 3 3 3 3 |
| saturation à 80 % du 99e centile | 0 0 0 0 | 0 0 0 0 | 0 0 0 0 | 0 0 0 0 | 0 0 0 0 | 3 3 3 0 |
| normale du modèle décalée de 1,5° | 0 3 3 3 | 3 3 3 3 | 0 3 0 3 | 3 3 3 3 | 0 0 0 3 | 3 3 3 3 |
| reflet spéculaire | 0 0 0 3 | 0 0 0 3 | 0 3 3 3 | 0 3 3 3 | 0 3 3 3 | 0 3 3 3 |
| recalage d'un pixel, LED impaires | 0 0 0 3 | 0 0 0 3 | 0 0 0 3 | 0 0 0 3 | 0 0 0 3 | 3 3 3 3 |
| tous | 0 0 0 3 | 0 0 0 3 | 0 0 0 3 | 0 0 0 3 | 0 0 0 3 | 3 3 3 3 |

Le bruit et l'erreur de normale de 1,5° ne changent presque rien. La saturation et le recalage rendent l'impression
variable d'une LED à l'autre, ce qui imite un relief. Le reflet spéculaire coûte surtout aux mesures sur
l'intensité brute. Ombre portée non simulée.

### Répétabilité sur deux moitiés de LED

Développement, P = 2 mm, 3,5°, courbure de 5°, graine 7701. Pour le résidu, l'albédo est pris sur l'autre moitié.
Les niveaux médians des deux moitiés coïncident à 0,02 près en logarithme, pour toutes les mesures. Avec deux
secteurs d'azimut séparés comme E075, le niveau du relief baisse d'environ 1,1 en logarithme, car chaque secteur
couvre moins de directions. Avec le dôme serré, le relief uni à 30° tombe au seuil (Gabor complexe sur le résidu,
−9,80 pour un seuil de −9,81) et passe dessous avec les ondelettes. Un seuil fixe ne se transporte donc pas d'une
couverture angulaire à l'autre. La corrélation pixel à pixel des cartes, très variable, n'a pas de sens sur des
scènes uniformes et n'est pas retenue.

## Limites

- Plaque plane lambertienne, lumières lointaines, normale lente connue exactement. Pas d'ombre portée,
  d'interréflexion ni de LED proches. Rien n'est vérifié sur photo.
- Le relief et l'impression sont des sinusoïdes pures sur un seul axe. Un tressage réel a plusieurs fréquences.
- Le seuil est global et fixé sur des scènes uniformes très séparées. Il n'a pas été réglé pour les frontières.
- La comparaison des représentations demandée par E076 n'est faite que sur ce cas.

## Suite proposée

- Placer la frontière autrement : seuil relatif au contraste local, ou décision à grande échelle suivie d'un
  raffinement à petite échelle, comme prévu dans E078. À tester sur le développement avant une nouvelle réserve.
- Garder la phase ou le signe dans toute mesure fréquentielle. Écarter les mesures d'énergie seule pour ce besoin.
- Normaliser la variation par la couverture angulaire des LED pour que le seuil se transporte (P8).
- Faire E076 sur les plaques d'E074, puis faire E077 selon sa fiche, avec ombre portée et LED proches.
- Rejouer le recalage avec un décalage indépendant du partage des LED du témoin.

## Reproduire

Depuis `methode-ajustement-physique/`. Fiche et cartes au commit `12d6338`. Le commit de résultats
ajoute seulement un correctif d'agrégation des AUC et la sauvegarde des données brutes, sans changer les cartes.

```
uv run python -m matseg.impression_s30 seuils
uv run python -m matseg.impression_s30 faux_reliefs
uv run python -m matseg.impression_s30 repetabilite
uv run python -m matseg.impression_s30 developpement
uv run python -m matseg.impression_s30 reserve
uv run python -m matseg.bilan_e077a reserve
```

Sorties dans `runs/E077a/`. Environ 3 h 30 sur quatre cœurs de processeur.
