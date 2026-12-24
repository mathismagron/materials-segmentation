# Lot de développement dev2

Écrit le 2026-12-24. Douze scènes neuves pour juger la méthode sur des objets plus proches du réel que `s00` à `s15`, qui
ont trop servi. C'est un lot de développement : on peut le regarder et le noter autant qu'on veut, mais jamais
s'entraîner dessus. Onze scènes viennent de vrais modèles d'Objaverse 1.0 et une est fabriquée ici. Les identifiants à
exclure de l'entraînement sont dans `modeles.json` (`a_exclure`), avec l'auteur, la licence et la page de chaque modèle.

Les frontières de matière suivent les pièces du modèle. Les couleurs et les matières d'origine ne servent pas. Les
matières sont écrites dans `scenes_dev2.py`, selon la définition de `PROJET.md`.

| Scène | Objet, modèle, licence | Matières | Piège | K |
|---|---|---|---|---|
| `d01_masque` | masque de bois, luis.rod.ag, CC BY 4.0 | bois ciré | veines qui changent la teinte et la rugosité (0,38 à 0,60) | 1 |
| `d02_theiere` | théière, newfields-3dprinting, CC BY 4.0 | porcelaine émaillée | décor imprimé bleu et rouge, émail usé par plaques (0,06 à 0,26) | 1 |
| `d03_perceuse` | perceuse, K Wang, CC BY 4.0 | plastique satiné, caoutchouc, acier, titane doré | un plastique en six couleurs, plastique et caoutchouc du même noir, deux métaux | 4 |
| `d04_sac` | sac à dos, suningDEMO, CC BY 4.0 | cuir grainé, nylon tissé, doré poli | petits clous épars, cuir en deux couleurs, cuir et nylon du même noir | 3 |
| `d05_bouilloire` | bouilloire, 19brian16, CC BY 4.0 | laque vernie, acier brossé, plastique mat, caoutchouc, plastique dépoli | trois noirs voisins, joint fin, reflet étiré du métal brossé | 5 |
| `d06_lanterne` | lanterne, emjen17, CC BY 4.0 | émail peint, nickel, cuivre martelé, laiton, verre opalin, cuir, caoutchouc | trois métaux, émail en deux couleurs, cadres fins | 7 |
| `d07_montre` | montre de gousset, Smoggybeard, CC BY 4.0 | or usé, acier, acier bleui, émail | aiguilles fines, trois métaux, heures imprimées | 4 |
| `d08_tambour` | tambour, tsutomu.saito, CC BY 4.0 | bois laqué, bois brut, peau tendue, fer noirci, laiton | deux bois séparés par la laque, clous épars | 5 |
| `d09_radio` | radio, nsadoun, CC BY 4.0 | noyer ciré, tissu, laiton poli, plastique brillant, plastique satiné | deux plastiques du même ivoire, filets fins, toile en relief | 5 |
| `d10_manette` | manette, contraryk, CC BY 4.0 | plastique grainé, plastique lisse | deux couleurs et deux matières qui se croisent | 2 |
| `d11_bougeoir` | bougeoir, Leon_dp, CC BY 4.0 | cire, laiton patiné | cire translucide en deux couleurs | 2 |
| `d12_jarre` | jarre fabriquée ici | terre polie, terre mate, terre brute | même noir partout, rugosités proches (0,24, 0,44, 0,66), bande d'ocre | 3 |

La bonne réponse est toujours le nombre K de matières du tableau. Vu d'une seule pose, une matière peut être cachée :
la toile et la façade de `d09_radio` ne se voient pas de partout. Chaque matière couvre au moins 0,5 % des pixels de
l'objet aux poses 0, 24 et 77 (`fabriquer.py preparer` le contrôle à la pose 0).

Rendu : les 8 poses du premier verdict (0, 8, 10, 13, 24, 73, 77, 83), en d8, notées aux poses 0, 24 et 77. Pour chacune
des trois, au moins quatre autres poses rendues sont entre 12 et 62 degrés, ce que demande `lecture.choisir_vues`. Quatre
scènes de petites pièces sont aussi prévues en d4 (`d04_sac_d4`, `d06_lanterne_d4`, `d07_montre_d4`, `d08_tambour_d4`).
Blender 5.2.6, à cause de la rugosité diffuse des tissus, du cuir et du bois. `scene.json` le dit, et `rendre.py` refuse
une autre version. `rendre_dev2.py` ajoute aux matières du banc le vernis, le métal brossé et la rugosité par sommet.

Les 12 scènes en d8 sont rendues et finalisées (2026-12-24, L40S partagée avec deux entraînements). Les 4 scènes en d4 sont
préparées, pas rendues. Bruit de rendu sur bruit de capteur, par LED, poses 0, 24 et 77, une LED sur trois :

| Scène | Échantillons | Temps par pose | Médiane | 90e centile |
|---|---|---|---|---|
| `d01_masque` | 2 048 au plus par LED | 76 s | 0,18 | 0,51 |
| `d02_theiere` | 2 048 puis 512 au plus par LED | 107 s | 0,59 | 2,01 |
| `d03_perceuse` | 512 au plus par LED | 52 s | 0,61 | 1,65 |
| `d04_sac` | 8 192 pour les 30 LED | 21 s | 0,27 | 0,89 |
| `d05_bouilloire` | 8 192 pour les 30 LED | 19 s | 0,12 | 0,71 |
| `d06_lanterne` | 16 384 pour les 30 LED | 34 s | 0,39 | 2,31 |
| `d07_montre` | 16 384 pour les 30 LED | 39 s | 1,12 | 3,53 |
| `d08_tambour` | 8 192 pour les 30 LED | 37 s | 0,23 | 1,66 |
| `d09_radio` | 8 192 pour les 30 LED | 36 s | 0,24 | 1,57 |
| `d10_manette` | 4 096 pour les 30 LED | 14 s | 0,17 | 0,55 |
| `d11_bougeoir` | 16 384 pour les 30 LED | 46 s | 1,19 | 2,57 |
| `d12_jarre` | 4 096 pour les 30 LED | 10 s | 0,12 | 0,32 |

Deux scènes dépassent le bruit de capteur en médiane : la montre (l'or, 1,45) et le bougeoir (la cire, 1,44). Les petites
pièces de métal ont des pixels isolés bien plus bruités : 90e centile de 37 sur les clous du sac, 23 sur l'acier de la
montre. `finaliser` ajoute d'autant moins de bruit de capteur, donc une image a au moins le bruit de MARTINE, et plus dans
ces zones. Le `scene.json` de chaque scène donne ses réglages. Pour `d02_theiere`, les poses 0, 8, 10 et 13 ont été rendues
à 2 048 échantillons, avant la baisse à 512.

Données dans `MATERIALS_SEG_DATA/dev2-affinite/`, au format du banc (`MATSEG_BANC=dev2-affinite`). Depuis
`banc-synthese/` :

```
uv run python ../methode-affinite-contexte/dev2/fabriquer.py preparer     # modèles, scènes, contrôles
uv run python ../methode-affinite-contexte/dev2/fabriquer.py emballer     # écrit envoi.tar (0,5 Go)
# sur la machine louée : tar -xf envoi.tar && bash rendre_vm.sh, puis rapatrier retour/ dans dev2-affinite/
uv run python ../methode-affinite-contexte/dev2/fabriquer.py finaliser    # images, masques, vérité
```

`apercus/` montre chaque scène à la pose 0, tirée du rendu final. Ces images montrent la vérité, une méthode ne doit pas
les lire.

Limites connues :

- Le relief et les matières restent des modèles. Pas de poussière, de rayure franche ni de salissure.
- Le reflet étiré du métal brossé suit l'axe vertical de l'objet, pas celui du bec ou de l'anse.
- `d07_montre` n'a pas son verre, et la grille de métal devant la toile de `d09_radio` est retirée.
