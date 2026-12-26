# Lot de développement dev2

Écrit le 2026-12-24, version 2 du lot le 2026-12-25. Douze scènes neuves pour juger la méthode sur des objets plus proches du réel que `s00` à `s15`, qui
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
| `d11_bougeoir` | bougeoir, Leon_dp, CC BY 4.0 dans Objaverse, retirée depuis de Sketchfab | cire, laiton patiné | cire translucide en deux couleurs | 2 |
| `d12_jarre` | jarre fabriquée ici | terre polie, terre mate, terre brute | même noir partout, rugosités proches (0,24, 0,44, 0,66), bande d'ocre | 3 |

La bonne réponse est toujours le nombre K de matières du tableau. Vu d'une seule pose, une matière peut être cachée :
la toile et la façade de `d09_radio` ne se voient pas de partout. Chaque matière couvre au moins 0,5 % des pixels de
l'objet aux poses 0, 24 et 77 (`fabriquer.py preparer` le contrôle à la pose 0).

Rendu : les 8 poses du premier verdict (0, 8, 10, 13, 24, 73, 77, 83), en d8, notées aux poses 0, 24 et 77. Pour chacune
des trois, au moins quatre autres poses rendues sont entre 12 et 62 degrés, ce que demande `lecture.choisir_vues`. Quatre
scènes de petites pièces sont aussi prévues en d4 (`d04_sac_d4`, `d06_lanterne_d4`, `d07_montre_d4`, `d08_tambour_d4`).
Blender 5.2.6, à cause de la rugosité diffuse des tissus, du cuir et du bois. `scene.json` le dit, et `rendre.py` refuse
une autre version. `rendre_dev2.py` ajoute aux matières du banc le vernis, le métal brossé et la rugosité par sommet.

**Version 2.** Les modèles portent les normales écrites par leur auteur, parfois loin de la forme : l'image montrait alors
un relief qu'aucun objet réel n'a. Un coin dont la normale s'écarte de sa face de plus de 25 degrés prend désormais celle de
la face, sur un sommet dédoublé, comme dans `accorder` de `affinite_contexte/maillages.py`. La règle s'applique au modèle,
avant qu'il soit arrondi et affiné, puis au maillage rendu. La forme change donc un peu : les pieds de `d02_theiere` ne sont
plus gonflés. Les huit scènes corrigées sur plus de 1 % de l'aire sont rendues à nouveau. Les quatre autres (`d01`, `d05`,
`d10`, `d12`) gardent les images de la version 1. La version 1 entière, vérité comprise, est dans
`MATERIALS_SEG_DATA/dev2-affinite-v1/`.

Aire corrigée du modèle, aire du maillage rendu à plus de 15 degrés avant et après, puis bruit de rendu sur bruit de capteur
(par LED, poses 0, 24 et 77, une LED sur trois) :

| Scène | Aire corrigée | Plus de 15° avant, après | Échantillons (30 LED) | Temps par pose | Bruit médian | 90e centile |
|---|---|---|---|---|---|---|
| `d01_masque` | 0,3 % | 1,8 %, inchangé | 2 048 au plus par LED | 76 s | 0,18 | 0,51 |
| `d02_theiere` | 12,6 % | 8,1 %, 1,2 % | 8 192 | 19 s | 0,51 | 2,07 |
| `d03_perceuse` | 4,6 % | 9,3 %, 2,0 % | 8 192 | 17 s | 0,15 | 0,88 |
| `d04_sac` | 6,6 % | 27,2 %, 16,9 % | 8 192 | 25 s | 0,34 | 0,94 |
| `d05_bouilloire` | 0,1 % | 0,9 %, inchangé | 8 192 | 19 s | 0,12 | 0,71 |
| `d06_lanterne` | 1,4 % | 5,0 %, 2,9 % | 16 384 | 38 s | 0,39 | 2,35 |
| `d07_montre` | 6,8 % | 10,0 %, 0,4 % | 32 768 | 79 s | 0,63 | 1,93 |
| `d08_tambour` | 2,0 % | 3,6 %, 2,3 % | 8 192 | 40 s | 0,23 | 1,66 |
| `d09_radio` | 0,0 % | 2,4 %, 1,0 % | 8 192 | 32 s | 0,24 | 1,58 |
| `d10_manette` | 0,8 % | 1,5 %, inchangé | 4 096 | 14 s | 0,17 | 0,55 |
| `d11_bougeoir` | 2,4 % | 3,8 %, 1,0 % | 32 768 | 65 s | 0,85 | 1,82 |
| `d12_jarre` | 0,0 % | 0,1 %, inchangé | 4 096 | 10 s | 0,12 | 0,32 |

Ce qui reste sur `d04_sac` vient de notre relief (grain du cuir, toile), dont les normales sont calculées sur la forme.
`d09_radio` n'a rien à corriger dans le modèle, mais 1,4 % de l'aire rendue l'était dans la toile en relief : elle est donc
rendue à nouveau. Le bruit de rendu reste sous celui du capteur en médiane sur toutes les scènes. Il le dépasse sur la cire
(1,02 en médiane), sur la peau du tambour (1,27) et sur certains métaux, dont le nickel de la lanterne (1,35), le laiton de
la radio (1,72) et le foret de la perceuse (1,66). `finaliser` ajoute d'autant moins de bruit de capteur. Le `scene.json` de
chaque scène donne ses réglages. Les 4 scènes en d4 sont préparées en version 2, pas rendues.

**Lot à 24 poses.** Pour juger le choix des photos, 16 poses s'ajoutent aux 8 premières, les mêmes pour les 12 scènes en d8.
Liste écrite le 2026-12-25, avant tout rendu et sans regarder de score : 2, 20, 26, 28, 35, 38, 42, 43, 52, 55, 58, 60, 61,
67, 69, 76. Règle : partir des 8 poses rendues et ajouter à chaque fois la pose de MARTINE la plus éloignée, en angle, de
toutes les poses déjà prises. Les 8 premières ne couvrent qu'une moitié du tour. À 24, toute pose de MARTINE est à 17 degrés
au plus d'une pose rendue. Un seul rendu pour les 30 LED, aux échantillons du tableau. `d01_masque`, rendue une LED à la fois
pour ses 8 premières poses, passe ici à 8 192 échantillons pour les 30 LED. Le lot à 8 poses ne change pas, pour garder les
notes déjà faites : `choisir_vues` choisit parmi les images présentes.

Fait le 2026-12-25. Images des 16 poses dans `MATERIALS_SEG_DATA/dev2-affinite-24/`, masques et vérité rangés avec les 8
premières dans `dev2-affinite/`. Bruit de rendu sur bruit de capteur sur ces poses (2, 35 et 60) : de 0,13 à 0,50 en médiane,
sauf `d11_bougeoir`, à 1,01 à cause de la cire.

`archiver.py` prépare les archives à publier, au rangement de `verdict-affinite/`, avec `README_donnees.md` comme fiche. Les
licences ont été relues sur Sketchfab le 2026-12-25 : 10 modèles sur 11 y sont sous CC BY 4.0. Celui de `d11_bougeoir` n'est
plus téléchargeable et sa page n'affiche plus de licence, alors que le fichier et les métadonnées d'Objaverse disent CC BY
4.0. Cette scène reste à part (`a_decider/`) tant que le groupe n'a pas tranché.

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
