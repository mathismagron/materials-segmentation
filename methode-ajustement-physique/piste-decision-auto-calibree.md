# Piste : décider du nombre de matériaux contre l'objet lui-même

Note du 2026-12-13, écrite par un agent à la demande d'un membre du groupe, après lecture de `PROJET.md`, `AGENTS.md`,
du `README.md`, du `TRACKER.md` (E007 à E029), du [catalogue](catalogue-des-methodes.md), du
[tableau de bord](tableau-de-bord.md) et de la [revue du banc](revue-critique-banc.md). **Proposition à discuter.
Rien n'y est mesuré**, sauf un ordre de grandeur calculé à la main (section 3, signalé). Aucune décision de
méthode n'est prise ici. À relire par xelema et Mathis avant toute expérience.

Une marque « (non lu en entier) » suit chaque article dont seuls le résumé ou des extraits ont été lus.

## 1. En bref

- **Le problème n'est plus la mesure, c'est la décision.** E028 et E029 le montrent : les lobes trouvés par E027
  se transposent au réel, la règle qui décide du nombre de matériaux non. Toutes les règles essayées (gain
  minimal, règle A à 0,047, 15 ancres, saut d'un facteur 3) sont des seuils posés sur le banc, puis appliqués au
  réel où le modèle est faux.
- **La statistique connaît ce piège.** Un mélange dont les composantes sont mal spécifiées ajoute des composantes
  quand les données augmentent. C'est exactement la sur-segmentation d'E027 sur toute surface brillante réelle.
- **Proposition.** Garder l'ajustement physique comme moteur de mesure. Changer la décision en trois points :
  1. un plancher de largeur de reflet par point, calculé par la géométrie (erreur de normale, empreinte du pixel),
     sous lequel largeur et amplitude ne sont plus séparables
  2. une amplitude traitée comme borne basse pour les reflets sous ce plancher, à cause de l'écrêtage
  3. un nombre de matériaux décidé par la prédiction sur des poses réservées, comparée à des **scissions placebo**
     tirées sur l'objet lui-même. Le seuil n'est plus réglé sur le banc. Il est recalculé sur chaque objet (P8).
- **Premier test, peu cher et décisif** : les sphères de calibration existent en pleine résolution. On peut y
  marquer exactement les pixels saturés avant de réduire. Si la sphère brillante redevient d'une seule pièce avec
  E027 inchangée, la cause supposée d'E028 est confirmée.
- **Autre méthode possible**, si celle-ci échoue : des profils de reflet non paramétriques par région (partage de
  réflectance), fusionnés par un test statistique. Section 6.

## 2. Diagnostic tiré du suivi

| Constat | Source | Conséquence |
|---|---|---|
| E027 retrouve des lobes justes sur le banc (α de 0,478 et 0,023 pour 0,49 et 0,0225) | E027 | La mesure par point est bonne quand les normales sont exactes |
| Sur la sphère brillante réelle, E027 crée 3 matériaux de largeurs proches (α de 0,03 à 0,07) et d'amplitudes différentes, chacun avec des centaines d'ancres | E028 | Les candidats en trop diffèrent surtout par l'amplitude d'un reflet étroit |
| En simulation, deux matériaux changent le résidu d'un facteur 2. Sur les deux sphères réelles, de 4 à 10 % | E016, S21 | L'erreur de modèle domine le résidu réel. Un seuil sur le résidu calé en simulation ne se transpose pas |
| La prudence gagne sur le réel (E020 F, E024), la puissance gagne sur le banc (E027) | E029 | Le banc récompense ce qu'il contient. Il ne contient ni écrêtage en pleine résolution, ni erreur de calibration, ni normales scannées |
| E016, E018 et E020 ne perdent presque rien quand la géométrie se dégrade. E027 perd 0,19 de mIoU | E029 | La décision d'E027 dépend de la qualité des normales |

Lecture : chaque règle du nombre de matériaux de la branche compare un écart à une constante. Sur le réel, l'écart
mesuré entre deux zones d'un même matériau n'est pas nul, il dépend de la géométrie (normales, empreinte du pixel,
part saturée). Aucune constante fixée à l'avance ne sépare cet écart de nuisance d'un vrai écart de matériau.

## 3. Ce que dit l'état de l'art

### 3.1 Un mélange mal spécifié invente des composantes

- [Cai et al. 2021](https://doi.org/10.48550/arXiv.2007.04470) (non lu en entier) montrent que, dès que la loi des
  composantes est mal spécifiée, la probabilité a posteriori du vrai nombre de composantes tend vers zéro quand
  les données augmentent. Plus de mesures fait donc empirer le choix de K. C'est le cas ici : environ 1 200
  mesures par point, et un lobe GGX qui n'est pas la vraie BRDF.
- [Miller et Dunson 2019](https://doi.org/10.1080/01621459.2018.1469995) (non lu en entier, sections 5 à 7
  manquantes) proposent le postérieur « grossi » : on conditionne sur le fait que le modèle produise des données
  proches des données observées, au lieu d'identiques. Pour un voisinage en entropie relative, cela revient à
  élever la vraisemblance à une puissance ζ = α / (α + n). Sur un mélange à deux composantes asymétriques ajusté
  par des gaussiennes, le postérieur standard préfère de plus en plus de composantes, le postérieur grossi reste
  à 2. Le réglage de α demande une idée de la taille de l'écart au modèle.
- Conséquence pour la branche : ce n'est pas un problème de réglage. Il faut une décision qui mesure l'écart au
  modèle sur l'objet, et qui ne compte comme preuve que ce qui dépasse cet écart.

### 3.2 Décider par la prédiction et par des tests de fusion

- [Tibshirani et Walther 2005](https://doi.org/10.1198/106186005X59243) (non lu en entier) choisissent le nombre de
  groupes par la « force de prédiction » : un regroupement appris sur une moitié des données doit prédire les
  co-appartenances de l'autre moitié. Ils retiennent le plus grand K dont la force dépasse 0,8 à 0,9. Ici, les
  deux moitiés seraient deux ensembles de poses, comme E023 le fait déjà pour ses scissions.
- [Nock et Nielsen 2004](https://doi.org/10.1109/tpami.2004.110) (non lu en entier) fusionnent des régions voisines
  par un test statistique dont l'erreur est bornée. Le principe à reprendre : fusionner tant que l'écart entre deux
  régions ne dépasse pas ce que la variabilité interne explique.
- [Bailoni et al. 2022](https://doi.org/10.1109/cvpr52688.2022.01135) (non lu en entier, GASP, déjà en
  bibliographie) partitionnent un graphe à poids signés, où chaque arête dit « même groupe » ou « groupes
  différents » avec un poids. Le nombre de groupes sort sans seuil de plus. Un poids d'arête naturel ici : le gain
  de prédiction de deux lobes contre un, moins le gain d'une scission placebo.

### 3.3 Un reflet plus fin que le pixel n'a pas de largeur mesurable

- [Kaplanyan et al. 2016](https://doi.org/10.2312/hpg.20161201) filtrent la distribution des normales (NDF) sur
  l'empreinte du pixel, dans l'espace des pentes. Pour GGX, ils approchent la rugosité filtrée par
  α' ≈ √(α² + Δh²), où Δh est l'étalement des pentes dans l'empreinte. Ils notent qu'un reflet plus petit qu'un
  pixel porte beaucoup d'énergie et qu'une moyenne sur l'empreinte en donne l'intensité moyenne.
- Transposé ici (calcul de cette note, non mesuré) : l'erreur de normale joue le même rôle que l'empreinte. Avec un
  pixel de 0,5 mm en d8 (caméra à 700 mm, focale de 1 390 pixels), une sphère de 30 mm et une erreur de normale de
  0,6 à 1,8°, le plancher vaut α ≈ 0,020 à 0,036. Pour une sphère de 50 mm, 0,015 à 0,033. Le vernis du banc
  (α = 0,0025) et la boule sont donc tous les deux sous ce plancher.
- Ce chiffre colle à trois observations du suivi : E027 réunit déjà les lobes de moins de 0,03 à A α² égal, les
  candidats en trop de la sphère brillante réelle sont entre 0,03 et 0,07, et le banc, à normales exactes, n'a que
  le terme du pixel (environ 0,01). Sur le banc, le plancher est trois fois plus bas que sur le réel. Cela explique
  sans réglage pourquoi le banc ne reproduit pas la sur-segmentation.
- Sous le plancher, seule l'énergie du reflet (A α² pour GGX) est mesurable. Et en d8, une part saturée en pleine
  résolution puis moyennée fait baisser cette énergie d'une quantité qui dépend de la géométrie (`docs/martine.md`,
  « Saturation »). L'amplitude n'est alors qu'une borne basse.

### 3.4 Partager la réflectance sans modèle paramétrique

- [Zickler et al. 2006](https://doi.org/10.1109/tpami.2006.170) (non lu en entier) partagent la réflectance entre
  points de normales différentes pour remplir l'espace angulaire, sans modèle paramétrique, jusqu'à une seule image
  dans certains cas.
- [Romeiro et al. 2008](https://doi.org/10.1007/978-3-540-88693-8_63) (non lu en entier) décrivent une BRDF isotrope
  par une fonction de deux angles (θh, θd), sans modèle de Ward ou de Cook-Torrance.
- [Alldrin et al. 2008](https://doi.org/10.1109/cvpr.2008.4587656) (non lu en entier) font de la stéréophotométrie
  avec une réflectance non paramétrique qui varie dans l'espace, comme combinaison de quelques matériaux de base.
- [Hui et Sankaranarayanan 2017](https://doi.org/10.1109/TPAMI.2016.2623613) (non lu en entier) contraignent la BRDF
  de chaque pixel à une combinaison positive d'un dictionnaire de BRDF mesurées. Le dictionnaire pourrait être MERL
  ([Matusik et al. 2003](https://doi.org/10.1145/1201775.882343), non lu en entier), déjà accepté par les encadrants.

### 3.5 Bases BRDF et encodeurs appris, pour mémoire

- [Lensch et al. 2003](https://doi.org/10.1145/636886.636891) (non lu en entier) détectent les matériaux d'un objet
  réel et ajustent une BRDF moyenne à chacun. [Chung et al. 2025](https://doi.org/10.1109/cvpr52734.2025.00053)
  (non lu en entier) font varier le nombre de BRDF de base pendant l'optimisation, avec une parcimonie sur les poids.
  Ces deux travaux règlent le nombre de matériaux par un critère d'ajustement, donc rencontrent le problème de la
  section 3.1. Ils ne publient pas de mesure de segmentation (rapport `choix-de-la-methode.md`).
- [Kang et al. 2019](https://doi.org/10.1145/3355089.3356492) (non lu en entier) apprennent un encodeur sur les
  lumitexels pour l'acquisition. [Cao et Taketomi 2025](https://doi.org/10.48550/arXiv.2507.23162) (non lu en
  entier) apprennent un latent de BRDF par point en multi-vues sous un éclairage à la fois (OLAT). Ce sont les
  précédents de l'étape D. Un encodeur ne règle pas seul la décision du nombre : il déplace le problème vers un
  seuil dans son espace.

## 4. Proposition : trois changements dans la décision

Le moteur de mesure reste celui d'E027 (sommes Sqq, Sqs, Sss par point et par largeur, diffus libre par pose et
par canal). Seuls changent la paramétrisation du lobe et la décision. Chaque constante ci-dessous est soit
calculée par la géométrie, soit tirée de l'objet. Aucune n'est à régler sur le banc.

### 4.1 Plancher de résolution par point

- Pour chaque point, calculer α_min = √(Δh_pix² + Δh_n²) :
  - Δh_pix : étalement des pentes dans l'empreinte du pixel, par la courbure du maillage et la taille du pixel
    sur la surface, dans chaque vue. Prendre la médiane sur les vues où le point est près du reflet
  - Δh_n : erreur de normale attendue, prise dans la calibration (0,63° sur la sphère brillante, modèle
    anisotrope, `docs/martine.md`) ou dans l'écart entre normale du maillage et normale affinée (E008)
- Tout lobe plus étroit que α_min est ramené à α_min, et décrit par son énergie A α². Remplace la constante 0,03
  d'E027 par une valeur par point.
- Deux candidats dont les largeurs sont toutes deux sous le plancher de leurs points ne diffèrent que par
  l'énergie (règle 4.2).

### 4.2 Amplitude en borne basse pour les reflets étroits

- Sur MARTINE en d8, un reflet étroit peut être saturé en pleine résolution sans qu'aucun pixel réduit n'atteigne
  1. Les mesures concernées ne sont pas repérables une à une. On les traite donc par une règle sur le modèle :
  pour un candidat sous le plancher, une mesure au-dessus de la prédiction ne coûte rien, une mesure en dessous
  coûte normalement (censure à droite, comme les mesures saturées d'E016, mais appliquée à toute la zone du pic).
- Conséquence : deux zones du même vernis, l'une plus écrêtée que l'autre, ne s'opposent plus. Deux finitions
  vraiment différentes s'opposent encore par la largeur (si l'une est au-dessus du plancher) ou par la couleur du
  reflet (métaux, Q14), qui reste lisible tant qu'un seul canal ne sature pas.
- Risque : deux vernis qui ne diffèrent que par leur force de reflet, tous deux plus fins que le pixel, seront
  réunis. C'est une limite de la mesure, à écrire comme telle (Q15 : écart minimal séparable).

### 4.3 Nombre de matériaux par prédiction et scissions placebo

Principe : une scission entre deux groupes n'est gardée que si elle prédit mieux des poses réservées qu'une
scission sans changement de matière, tirée sur le même objet. La scission placebo a les mêmes nuisances (normales,
empreinte, écrêtage, calibration qui varient dans l'espace) mais pas de frontière de matière. Elle mesure donc
l'écart au modèle de cet objet-là, ce que demande la section 3.1.

1. **Poses réservées.** Couper les 84 poses en deux ensembles A et B équilibrés en élévation (par exemple les
   poses paires et impaires du plateau). Calculer les sommes d'E027 séparément sur A et sur B. Le coût double en
   mémoire, pas en temps.
2. **Candidats.** Ceux d'E027, en trop si besoin : la décision doit pouvoir en retirer.
3. **Statistique d'une scission.** Pour deux groupes g1 et g2, ajuster sur A un lobe pour g1, un pour g2, et un pour
   g1 ∪ g2. Évaluer sur B le gain par mesure dans la bande du reflet : T = (coût B d'un lobe − coût B de deux lobes)
   / nombre de mesures B. Échanger A et B et moyenner.
4. **Loi nulle tirée de l'objet.** Dans g1 seul, puis dans g2 seul, tirer 50 coupes par un plan aléatoire qui
   passe près du centre du groupe, avec des parts proches de celles de g1 et g2. Calculer T pour chaque coupe.
   Garder la scission si T dépasse le quantile 0,95 des coupes placebo de g1 et de g2.
5. **Agglomération.** Partir des candidats, fusionner la paire de groupes dont la scission passe le moins bien,
   recommencer tant qu'une paire échoue. Tester **toutes** les paires, pas seulement les voisines : deux plages de
   même plastique séparées par du métal doivent fusionner (revue du banc, point 4).
6. **Sans preuve.** Si l'un des deux groupes n'a pas assez de mesures dans la bande du reflet sur B, la scission
   ne peut pas être testée. On fusionne, et la carte de confiance le note (Q16 autorise une confiance à côté de
   l'étiquette).
7. **Étiquetage.** Inchangé : coupe de graphe d'E016, puis propagation géodésique d'E027.

Pourquoi cela devrait corriger E028, sous hypothèse :

- sur la sphère brillante, les trois candidats viennent de zones d'écrêtage et de courbure différentes. Une coupe
  placebo de la même sphère rencontre les mêmes écarts. T réel et T placebo doivent être du même ordre, donc fusion
- sur les deux sphères ensemble, la sphère mate n'a pas de pic là où la boule en a (E018, relecture D1 : 0 pic sur
  840 mesures à moins de 1° contre 834 sur 834). T est très au-dessus de toute coupe placebo, donc scission gardée
- sur le banc, les placebos sont presque nuls (normales exactes), la règle redevient aussi permissive qu'E027

Limites connues :

- si un groupe mélange déjà deux matières, ses coupes placebo sont gonflées et la règle devient prudente. C'est le
  bon sens d'erreur pour le réel (E029 : la prudence gagne), mais une matière minoritaire noyée dans un groupe peut
  être perdue (S19). La règle B d'E016 n'est pas réintroduite
- une coupe placebo peut tomber sur une vraie frontière. Le quantile 0,95 sur 50 coupes limite l'effet, sans
  l'annuler
- la rugosité qui varie dans l'espace (S17, bois) reste mal servie : deux zones de rugosités voisines peuvent
  passer le test. Une coupe placebo dans une zone à gradient de rugosité donne justement un T non nul, ce qui aide,
  mais rien n'est mesuré
- la règle ne voit pas le relief fin (S14) : E027 retire le diffus vue par vue

Coût : les coupes placebo ne font que sommer des sommes par point déjà calculées. Quelques secondes par objet à
6 000 points, sur processeur.

## 5. Expériences proposées, dans l'ordre

Chacune demande sa fiche figée avant calcul (`AGENTS.md`, section 5), avec ses critères, et les numéros suivants du
suivi. Les critères ci-dessous sont des propositions.

| Ordre | Question | Données | Critère proposé | Coût |
|---|---|---|---|---|
| 1 | L'écrêtage cause-t-il la sur-segmentation d'E027 sur la sphère brillante ? | Sphère brillante en pleine résolution (fournie ainsi), réduite par nous en d4 et d8 avec et sans masque de saturation propagé | E027 figée (`ef8fea4`) donne 1 matériau avec le masque, 3 sans. Sinon, l'hypothèse tombe et il faut chercher ailleurs (normales, calibration) | Processeur, une heure |
| 2 | Le plancher (4.1) et la censure (4.2) suffisent-ils ? | Sphère brillante d8 sans masque, `moka_pot`, `lego` | Sphère brillante et `lego` en 1, paire de sphères en 2, `moka_pot` en 2 ou 3 | Processeur |
| 3 | La décision par placebo (4.3) tient-elle les trois jeux ? | Banc du cluster pour vérifier qu'on ne casse rien, géométrie dégradée et réel pour juger | Sur le réel : sobriété de 1 et séparation au moins celle d'E020 F. Sur le banc : pas plus de 0,05 de mIoU perdue sur E027 | Processeur |
| 4 | Combiner avec les taux de pics (piste 1 du catalogue) ? | Mêmes jeux | Seulement si l'étape 3 laisse des erreurs que les pics corrigent | Processeur |

Le contrôle de recoloration de la revue du banc (mêmes matières, frontières de couleur déplacées) s'applique à
chaque étape : la décision placebo ne lit pas la couleur diffuse, mais les coupes placebo pourraient suivre une
frontière de couleur par hasard.

Ce qui permettrait de conclure plus fort : annoter `moka_pot` relu, `sneakers` et `plate` (prochaines étapes du
suivi, point 6). Sans eux, le réel n'a que deux cas à plusieurs matières, dont l'un est deux objets séparés.

## 6. Autre méthode, si l'ajustement par lobe GGX échoue encore

Profils de reflet non paramétriques par région, fusionnés par un test statistique.

1. Petites régions sur la surface (disques géodésiques de quelques millimètres, ou morceaux par courbure), sans
   couleur (S22).
2. Dans chaque région, retirer le diffus comme E027 (constante libre par pose et par canal). Garder l'excès en
   fonction de θh, la demi-bissectrice, par bandes, comme le profil d'E023, mais **rapporté aux occasions** de le
   voir (revue du banc, alternative 1) et sans forme GGX imposée (BRDF à deux angles de Romeiro, partage de
   réflectance de Zickler).
3. Comparer deux régions par leurs profils sur les bandes que les deux ont observées, avec la même loi nulle
   placebo (section 4.3).
4. Fusion agglomérative de toutes les paires, puis coupe de graphe pour les frontières.

Avantage : plus de lobe hors modèle (S20), plus de queue de reflet qui fabrique un matériau. Inconvénient : une
région doit être assez grande pour avoir des mesures près du reflet, donc les frontières sont moins fines. Cette
voie est proche d'E023 et d'E020. Elle n'a d'intérêt que si la section 4 échoue pour une raison de modèle de
reflet, et non de décision.

## 7. Cadrer la direction

Propositions pour la discussion de groupe, à trancher par le groupe et à écrire dans les décisions si elles
sont retenues.

- **Séparer pour de bon la mesure et la décision.** Les mesures par point (sommes d'E027, profils de pics par angle
  d'E018 corrigés de D1) sont la partie qui se transpose. Les comparer entre méthodes sur un même étiquetage imposé.
  Juger la décision à part, sur le réel d'abord.
- **Ne plus poser de seuil réglé sur le banc.** Toute constante de décision doit être soit physique (calculée par la
  géométrie et la calibration), soit tirée de l'objet traité. C'est aussi ce que demande P8 : un seuil qui dépend
  du dispositif se recalcule pour chaque jeu.
- **Le banc sert à ne rien casser.** Il reste indispensable pour les cas pièges (couleur croisée, petite tache,
  bande). Le rapprocher du réel (écrêtage en pleine résolution puis réduction, erreurs de calibration, normales
  bruitées) reste utile, mais la section 4 rend la méthode moins dépendante de cette fidélité.
- **Le palier en 3D d'abord.** E010 donne un ARI de 0,02 avec une vue et de 0,84 avec 84 vues en simulation. Le
  palier à une vue n'a de sens qu'avec une mise en commun par régions (section 6). Viser la 3D pour l'échéance du
  2027-01-26, et présenter une vue comme une limite mesurée.
- **Le résultat publiable le plus solide** reste le protocole (rapport `choix-de-la-methode.md`, décision 7) : deux
  vérités (avec et sans couleur), séparation à nombre libre, écart minimal séparable rapporté au plancher de
  résolution de la section 3.3. Ce plancher donne une réponse chiffrée et physique à Q15, que les encadrants ont
  demandé de mesurer.

## 8. Ce qui a été essayé ensuite

- E030 (fiche du suivi) : la décision placebo de la section 4.3, appliquée aux matériaux d'E027. Sphère brillante et
  `lego` en 1, mais les deux sphères fusionnées. La statistique est bonne, la recherche non.
- E031 : la même statistique sur une fusion de petites régions (section 6 et Nock et Nielsen 2004). Deux sphères à
  0,98 et `moka_pot` à 0,64, mais `lego` coupé par la couleur, par des lobes larges colorés.
- Les sections 4.1 (plancher par point) et 4.2 (censure) n'ont pas été introduites. Raisons dans la fiche E030.

## 9. Références

Toutes les DOI ont été résolues le 2026-12-13. Aucune n'est marquée comme retirée dans Crossref.

- Alldrin, Zickler, Kriegman 2008. https://doi.org/10.1109/cvpr.2008.4587656 (non lu en entier)
- Bailoni et al. 2022, GASP. https://doi.org/10.1109/cvpr52688.2022.01135 (non lu en entier)
- Cai, Campbell, Broderick 2021. https://doi.org/10.48550/arXiv.2007.04470 (non lu en entier)
- Cao et Taketomi 2025, MVSCPS. https://doi.org/10.48550/arXiv.2507.23162 (non lu en entier)
- Chung, Choi, Baek 2025. https://doi.org/10.1109/cvpr52734.2025.00053 (non lu en entier)
- Hui et Sankaranarayanan 2017. https://doi.org/10.1109/TPAMI.2016.2623613 (non lu en entier)
- Kang et al. 2019. https://doi.org/10.1145/3355089.3356492 (non lu en entier)
- Kaplanyan, Hill, Patney, Lefohn 2016. https://doi.org/10.2312/hpg.20161201
- Lensch et al. 2003. https://doi.org/10.1145/636886.636891 (non lu en entier)
- Matusik et al. 2003, MERL. https://doi.org/10.1145/1201775.882343 (non lu en entier)
- Miller et Dunson 2019. https://doi.org/10.1080/01621459.2018.1469995 (non lu en entier)
- Nock et Nielsen 2004. https://doi.org/10.1109/tpami.2004.110 (non lu en entier)
- Romeiro, Vasilyev, Zickler 2008. https://doi.org/10.1007/978-3-540-88693-8_63 (non lu en entier)
- Tibshirani et Walther 2005. https://doi.org/10.1198/106186005X59243 (non lu en entier)
- Zickler, Ramamoorthi, Enrique, Belhumeur 2006. https://doi.org/10.1109/tpami.2006.170 (non lu en entier)

Couverture : la méthode et les formules de Kaplanyan 2016 et de Miller et Dunson 2019 ont été lues par un résumé
automatique de leur texte intégral, pas par le texte lui-même. Les autres articles n'ont été vus que par leur
résumé ou des extraits. Les prépublications des dernières semaines n'ont pas été cherchées sur arXiv directement.
