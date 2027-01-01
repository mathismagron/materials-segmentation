"""Photos OLAT d'OLATverse (Max Planck, accès sur demande) vers le format `objet.json`, lu par `charger_scene("olatverse", objet, "d8")`. Mode d'emploi : `OLATVERSE.md`.

python -m labo.reel.olatverse inspecter <dossier de l'objet>        # d'abord : ce qui correspond ou non à nos hypothèses. Sort en erreur si l'une tombe
python -m labo.reel.olatverse etalonner <objet blanc et mat>        # une fois : intensité de chaque lampe, blanc de chaque caméra
python -m labo.reel.olatverse preparer_maillage <objet>             # normales photométriques, entrée de RNb-NeuS2
python -m labo.reel.openillum exporter mesh.obj $MATERIALS_SEG_DATA/olatverse/maillages/<objet>.ply
python -m labo.reel.olatverse convertir <objet> [--maillage m.ply] [--lampes 30] [--vues 24] [--preuve]
python -m labo.reel.olatverse controler <objet> [--preuve] [--planche p.png]

**Données privées.** La licence interdit toute redistribution, même partielle, même dérivée. Ce module n'envoie rien en ligne et refuse d'écrire dans un dépôt git.
Ne rien copier sur Hugging Face, même en privé, ni dans une page partagée.

Sous `MATERIALS_SEG_DATA/olatverse/` : `brut/` (archives extraites, à n'importe quelle profondeur d'un dossier), `shared/` (celui du dépôt public https://github.com/xilongzhou/OLATverse),
`etalon.json`, `rnb/`, `maillages/`, et un dossier par objet converti. Les objets scellés vont dans `olatverse_scelle/`.

Lu dans le dépôt public (commit 023f491, 2026-06-02) : arborescence, noms, taille des images, numéro de l'image de chaque lampe, `pl_pos`, lampes de la trappe, caméras polarisées,
photos doublées puis codées en sRGB 8 bits. Tout le reste est une supposition, rangée dans la table qui suit. Aucun fichier du jeu n'a encore été ouvert (2027-01-01).

Les repères sont en millimètres. Caméras OpenCV, `R` de la caméra vers le monde, premier pixel centré en (0, 0).
"""

import argparse
import json
import os
import re
import shutil
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from PIL import Image

from affinite_contexte.lecture import charger_scene, lire_exr, lire_ply
from labo.reel import openillum as O

# ------------------------------------------------------------------------------------------------ ce que dit le dépôt public
TAILLE = (2844, 1500)                  # hauteur, largeur
N_VUES, N_LAMPES = 35, 331
PREMIERE, CYCLE = 15, 20               # la lampe 0 est l'image 15, et une image à pleine lumière suit chaque groupe de 20 lampes (la première après 19)
LUMINOSITE = 2.0                       # valeurs linéaires multipliées par 2 avant le codage sRGB : tout ce qui dépasse 0,5 est coupé
POLARISEES = {"Cam07", "Cam10", "Cam17", "Cam22", "Cam39"}  # un filtre retire une partie des reflets : elles ne se lisent pas comme les autres
# Lampes de la trappe, dont le code des auteurs déconseille la position (`exclude_door_lights`). Leurs numéros y sont ceux du banc, ici ceux de `all_lights.json`
TRAPPE = {*range(276, 280), *range(298, 305), *range(316, 322), *range(327, 331)}

# ------------------------------------------------------------------------------------------------ À VÉRIFIER à l'arrivée des données (`inspecter` le fait)
REPERE = "monde_opengl"                # `transform_matrix` : de la caméra au monde, y vers le haut. C'est le format de GS3, dont viennent les noms des champs. Autres lectures : voir `REPERES`
ORDRE_K = ("cx", "cy", "fx", "fy")     # si `camera_intrinsics` est une liste de quatre nombres, comme dans GS3. Une matrice 3 x 3 se lit telle quelle
MM = 1000.0                            # par unité du jeu. Le code des auteurs dit des mètres pour les lampes, on suppose la même unité pour les caméras et le maillage
HAUT = np.array([0.0, 1.0, 0.0])       # déduit des lampes : leur sphère est ouverte vers -y, là où est le sol
ALBEDO_BLANC = 0.80                    # de l'objet blanc d'étalonnage. Il fixe l'échelle de toutes les couleurs, pas leurs rapports

# ------------------------------------------------------------------------------------------------ nos choix
REFERENCE = 1000.0                     # mm, distance où un blanc parfait vaut 1 (comme OpenIllumination)
ANGLE, MINI = 58.0, 10                 # lampes à moins de 60 degrés de la caméra, avec une marge car le centre du maillage n'est pas tout à fait celui des masques
SOUS = -45.0                           # une lampe plus bas que cela est cachée par le support et la table, qui ne sont pas dans le maillage
COUPE = 254                            # valeur de fichier à partir de laquelle un pixel est dit coupé. L'AVIF bouge les valeurs d'une unité
# Proposition du 2027-01-01, à valider par le propriétaire AVANT la première carte (`OLATVERSE.md`). Converties à part, et seulement avec `--preuve`
SCELLEES = {f"data-{x}" for x in ("040325-C117 040325-C123 040325-C125 040325-C131 040625-C390 040625-C392 040625-C394 042525-C427 "
                                  "072125-C065 072125-C071 072125-C081").split()}
IMAGE = re.compile(r"(\d{6})\.avif$")


# ------------------------------------------------------------------------------------------------ dossiers

def racine():
    return Path(os.environ["MATERIALS_SEG_DATA"]) / "olatverse"


def hors_depot(chemin):
    """Le même chemin, ou une erreur s'il est dans un dépôt git : rien de ce jeu ne doit pouvoir être poussé."""
    vrai = Path(chemin).resolve()
    for d in (vrai, *vrai.parents):
        if (d / ".git").exists():
            raise PermissionError(f"données privées : refus d'écrire dans le dépôt git {d}")
    return Path(chemin)


def brut(objet):
    """Le dossier téléchargé de l'objet : un chemin, ou son nom cherché sous `brut/`."""
    if (Path(objet) / "all_cam.json").exists():
        return Path(objet)
    for motif in (objet, f"*/{objet}", f"*/*/{objet}"):
        if trouve := sorted(racine().glob(f"brut/{motif}")):
            return trouve[0]
    raise FileNotFoundError(f"{objet} absent de {racine() / 'brut'}")


def sortie_de(objet, preuve=False):
    """Le dossier converti. Une chaussure scellée ne se convertit qu'exprès, et ailleurs : `olatverse:d8:...` ne la trouve pas."""
    if objet in SCELLEES and not preuve:
        raise PermissionError(f"{objet} est scellée : `--preuve` pour la convertir dans `olatverse_scelle/`")
    return hors_depot(racine().with_name("olatverse_scelle") / objet if objet in SCELLEES else racine() / objet)


# ------------------------------------------------------------------------------------------------ lecture du jeu

def numero(lampe):
    """Numéro de l'image d'une lampe."""
    return PREMIERE + lampe + (lampe + 1) // CYCLE


def pleine_lumiere():
    """Numéros des images à pleine lumière prises entre les lampes, et `n_images` au total."""
    fin = numero(N_LAMPES - 1) + 1
    return sorted({PREMIERE - 1, *range(PREMIERE, fin + 1)} - {numero(j) for j in range(N_LAMPES)}), fin + 1


def lire_lampes(fichier=None):
    """Positions des lampes [L, 3] en mm, centre et rayon de leur sphère. Erreur si le fichier ne dit pas ce que nous croyons."""
    f = Path(fichier or racine() / "shared/all_lights.json")
    if not f.exists():
        raise FileNotFoundError(f"{f} : copier le dossier `shared` du dépôt public d'OLATverse")
    lu = {}
    for t in json.loads(f.read_text(encoding="utf-8"))["frames"]:  # chaque lampe y est répétée une fois par caméra
        x = (int(t["file_path"].rsplit(".", 1)[1]), tuple(t["pl_pos"]))
        if lu.setdefault(int(t["light_idx"]), x) != x:
            raise ValueError(f"la lampe {t['light_idx']} a deux positions ou deux images")
    if sorted(lu) != list(range(N_LAMPES)):
        raise ValueError(f"{len(lu)} lampes au lieu de {N_LAMPES}")
    if faux := [j for j in lu if lu[j][0] != numero(j)]:
        raise ValueError(f"l'image de {len(faux)} lampes n'est pas celle attendue, à partir de la lampe {faux[0]}")
    P = np.array([lu[j][1] for j in range(N_LAMPES)]) * MM
    centre, rayon, ecart = O.ajuster_sphere(P)
    if ecart > 0.03 or not 500 < rayon < 5000:
        raise ValueError(f"les lampes ne sont pas sur une sphère de quelques mètres : rayon {rayon:.0f} mm, écart {ecart:.3f}")
    return P, centre, rayon


def lire_K(x):
    """K 3 x 3 d'une matrice 3 x 3 ou 4 x 4, à plat ou non, ou de quatre nombres dans l'ordre `ORDRE_K`."""
    a = np.array(x, float)
    if a.size == 4:
        v = dict(zip(ORDRE_K, a.ravel()))
        K = np.array([[v["fx"], 0, v["cx"]], [0, v["fy"], v["cy"]], [0, 0, 1.0]])
    elif a.size in (9, 16):
        n = round(a.size**0.5)
        K = a.reshape(n, n)[:3, :3]
    else:
        raise ValueError(f"`camera_intrinsics` de forme {a.shape}")
    h, w = TAILLE
    if not (abs(K[0, 0] / K[1, 1] - 1) < 0.05 and abs(K[0, 1]) < 0.01 * K[0, 0] and abs(K[1, 0]) < 1e-6 and np.allclose(K[2], [0, 0, 1])
            and 0.25 * w < K[0, 2] < 0.75 * w and 0.25 * h < K[1, 2] < 0.75 * h and 0.3 * h < K[0, 0] < 20 * h):
        raise ValueError(f"K inattendu pour des images de {w} x {h} (tournées, à une autre résolution, ou dans un autre ordre ?) : {K.round(1).tolist()}")
    return K


def _opencv(M, repere):
    """(R de la caméra vers le monde, C) d'une matrice 4 x 4 lue selon `repere`."""
    M = np.vstack([np.array(M, float)[:3], [0, 0, 0, 1.0]])
    if repere.startswith("camera"):
        M = np.linalg.inv(M)
    return M[:3, :3] * ([1, -1, -1] if repere.endswith("opengl") else [1, 1, 1]), M[:3, 3] * MM


REPERES = ("monde_opengl", "monde_opencv", "camera_opengl", "camera_opencv")  # la matrice va vers le monde ou vers la caméra, et l'axe de visée est -z ou +z


def noter_reperes(matrices, centre, rayon):
    """Pour chaque lecture des matrices : angle médian entre l'axe de visée et le centre du banc. Infini si les caméras ne sont pas dans le banc."""
    notes = {}
    for r in REPERES:
        RC = [_opencv(M, r) for M in matrices]
        vers = centre - np.array([C for _, C in RC])
        d = np.linalg.norm(vers, axis=1)
        cos = [R[:, 2] @ v / n for (R, _), v, n in zip(RC, vers, d)]
        notes[r] = float(np.degrees(np.arccos(np.clip(np.median(cos), -1, 1)))) if 0.3 * rayon < np.median(d) < 2 * rayon else np.inf
    return notes


def lire_cameras(dossier, centre, rayon):
    """{vue: (K, R, C en mm)}, dans l'ordre des noms. Erreur si les caméras ne regardent pas le centre du banc, lues selon `REPERE`."""
    contenu = json.loads((dossier / "all_cam.json").read_text(encoding="utf-8"))
    trames = contenu["frames"] if isinstance(contenu, dict) and "frames" in contenu else contenu
    trames = list(trames.values()) if isinstance(trames, dict) else trames
    noms = [f"Cam{int(re.search(r'(\d+)$', str(t['cam_idx'])).group(1)):02d}" for t in trames]
    attendus = sorted(p.stem for p in (dossier / "mask").glob("Cam*.png"))
    if sorted(noms) != attendus:
        raise ValueError(f"`cam_idx` ne nomme pas les caméras des masques : {sorted(noms)[:4]}... contre {attendus[:4]}...")
    M = [np.array(t["transform_matrix"], float) for t in trames]
    for v, m in zip(noms, M):
        if m.shape not in ((3, 4), (4, 4)) or not np.allclose(m[:3, :3] @ m[:3, :3].T, np.eye(3), atol=1e-3) or np.linalg.det(m[:3, :3]) < 0:
            raise ValueError(f"{v} : `transform_matrix` n'est pas un déplacement")
    notes = noter_reperes(M, centre, rayon)
    if notes[REPERE] > 30:
        juste = [r for r in REPERES if notes[r] < 30]
        raise ValueError(f"lues comme `{REPERE}`, les caméras ne regardent pas le centre du banc. " + (f"Mettre REPERE = {juste[0]!r}" if juste else "Aucune lecture ne convient : unité ou repère à revoir")
                         + f". Écarts en degrés : { {r: round(x, 1) for r, x in notes.items()} }")
    return {v: (lire_K(t["camera_intrinsics"]), *_opencv(m, REPERE)) for v, t, m in sorted(zip(noms, trames, M), key=lambda x: x[0])}


def lire_masque(dossier, vue):
    with Image.open(dossier / "mask" / f"{vue}.png") as im:
        m = np.asarray(im.convert("L")) > 127
    if m.shape != TAILLE:
        raise ValueError(f"masque {vue} de {m.shape}, attendu {TAILLE}")
    if not m.any():
        raise ValueError(f"masque {vue} vide")
    return m


def fichiers(dossier, vue):
    """{numéro: chemin} des photos d'une vue. Le début du nom change d'un objet à l'autre."""
    return {int(m.group(1)): p for p in (dossier / "masked_olat" / vue).iterdir() if (m := IMAGE.search(p.name))}


# Valeur linéaire d'une valeur de fichier, 1 au blanc du capteur d'avant le doublement
_x = np.arange(256) / 255
LINEAIRE = (np.where(_x <= 0.04045, _x / 12.92, ((_x + 0.055) / 1.055) ** 2.4) / LUMINOSITE).astype(np.float32)


def lire_vue(dossier, vue, numeros, boite, q):
    """Photos [L, h, w, 3] linéaires, et pixels coupés [L, h, w, 3]."""
    y0, y1, x0, x1 = boite
    chemins = fichiers(dossier, vue)

    def une(n):
        with Image.open(chemins[n]) as im:
            if im.size[::-1] != TAILLE:
                raise ValueError(f"{chemins[n]} : {im.size[::-1]}, attendu {TAILLE}")
            a = np.asarray(im.convert("RGB"))[y0:y1, x0:x1]
        return O.reduire(LINEAIRE[a], q), O.reduire(a >= COUPE, q) > 0

    with ThreadPoolExecutor(4) as ex:
        pile, coupes = zip(*ex.map(une, numeros))
    return np.stack(pile).astype(np.float32), np.stack(coupes)


def ecart_des_masques(cams, masques):
    """Écart médian entre le milieu de chaque masque et la projection d'un même point 3D, rapporté à la demi-diagonale du masque. Petit si K, R et C vont ensemble."""
    centre, rayon = O.centre_objet(cams, masques)
    ecarts = []
    for v, m in masques.items():
        K, R, C = cams[v]
        p = K @ (R.T @ (centre - C))
        y, x = np.nonzero(m)
        ecarts.append(np.hypot(p[0] / p[2] - (x.min() + x.max()) / 2, p[1] / p[2] - (y.min() + y.max()) / 2) / (np.hypot(np.ptp(x), np.ptp(y)) / 2))
    return float(np.median(ecarts)), centre, rayon


class Objet:
    """Un objet téléchargé : caméras, masques, lampes. Ne lit encore aucune photo."""

    def __init__(self, objet, vues=None):
        self.dossier = brut(objet)
        self.nom = self.dossier.name
        self.lampes, self.banc, self.rayon_banc = lire_lampes()
        self.cams = lire_cameras(self.dossier, self.banc, self.rayon_banc)
        libres = [v for v in self.cams if v not in POLARISEES]
        self.masques = {v: lire_masque(self.dossier, v) for v in libres}
        ecart, self.centre, self.rayon = ecart_des_masques({v: self.cams[v] for v in libres}, self.masques)
        if ecart > 0.25:
            raise ValueError(f"{self.nom} : les masques ne visent pas un même point ({ecart:.2f} demi-objet). K, ordre des caméras ou rotation des images à revoir")
        self.vues = libres if vues is None else choisir_vues({v: self.cams[v][2] for v in libres}, self.centre, vues)


# ------------------------------------------------------------------------------------------------ vues et lampes

def _loin(directions, n, depart):
    """`n` indices, chacun le plus loin possible des précédents."""
    choix = [int(depart)]
    while len(choix) < min(n, len(directions)):
        choix.append(int(np.argmin(np.max(directions @ directions[choix].T, axis=1))))
    return choix


def choisir_vues(centres, centre, n):
    """Les `n` vues les mieux réparties autour de l'objet, dans l'ordre des noms."""
    noms = sorted(centres)
    d = np.array([centres[v] - centre for v in noms])
    d /= np.linalg.norm(d, axis=1, keepdims=True)
    return sorted(noms[i] for i in _loin(d, n, np.argmin(np.abs(d @ HAUT))))


def choisir_lampes(lampes, C, centre, n, angle=ANGLE, permis=None):
    """`n` lampes d'une vue, bien réparties à moins de `angle` degrés de la caméra, vues de l'objet. S'il n'y en a pas assez, les plus proches de la caméra complètent.

    Prendre les 30 plus proches, comme pour OpenIllumination, les tasserait ici à moins de 40 degrés : le banc a 331 lampes. Ni trappe, ni lampe cachée par le support, ni lampe hors de `permis` (celles dont l'intensité est mesurée)."""
    d = lampes - centre
    d /= np.linalg.norm(d, axis=1, keepdims=True)
    permises = np.array([j for j in range(len(lampes)) if j not in TRAPPE and (permis is None or permis[j]) and d[j] @ HAUT > np.sin(np.radians(SOUS))])
    cos = d[permises] @ (C - centre) / np.linalg.norm(C - centre)
    ordre = permises[np.argsort(-cos, kind="stable")]
    dedans = int((cos >= np.cos(np.radians(angle))).sum())
    if len(ordre) < n:
        raise ValueError(f"{len(ordre)} lampes utilisables pour {n} demandées")
    if dedans <= n:
        return sorted(ordre[:n].tolist())
    return sorted(ordre[:dedans][_loin(d[ordre[:dedans]], n, 0)].tolist())


# ------------------------------------------------------------------------------------------------ étalonnage et normales

def rayons(K, R, x, y):
    d = np.stack([x, y, np.ones(len(x))], 1) @ np.linalg.inv(K).T @ R.T
    return d / np.linalg.norm(d, axis=1, keepdims=True)


def relever(ob, vue, lampes, q, boite=None, maximum=None):
    """Ce que voit une vue, sans surface : masque réduit, pixels, photos [L, P, 3] ramenées à `REFERENCE`, directions des lampes [L, P, 3], rayons.

    Chaque pixel est posé sur le plan qui passe par le centre de l'objet. Le banc a 1,7 m de rayon : pour un objet de 30 cm, les lampes sont justes à quelques degrés
    près et leur éclairement à quelques pour cent. Un pixel coupé devient NaN."""
    K, R, C = ob.cams[vue]
    boite = boite or O.cadre(ob.masques[vue], 24, q)
    y0, y1, x0, x1 = boite
    m = O.reduire(ob.masques[vue][y0:y1, x0:x1].astype(np.float32), q) > 0.99
    y, x = np.nonzero(m)
    if maximum and len(x) > maximum:
        garde = np.linspace(0, len(x) - 1, maximum).astype(int)
        y, x = y[garde], x[garde]
    pile, coupes = lire_vue(ob.dossier, vue, [numero(j) for j in lampes], boite, q)
    I = np.where(coupes, np.nan, pile)[:, y, x]
    d = rayons(O.reduire_K(K, x0, y0, q), R, x, y)
    P = C + d * (np.dot(ob.centre - C, R[:, 2]) / (d @ R[:, 2]))[:, None]
    vers = ob.lampes[lampes][:, None] - P
    r = np.linalg.norm(vers, axis=2, keepdims=True)
    return m, (y, x), (I * (r / REFERENCE) ** 2).astype(np.float32), (vers / r).astype(np.float32), d


def normales(J, L):
    """Normales et albédo par `O.stereophotometrie`, dont les seuils attendent un blanc proche de 1. Un pixel coupé compte comme un reflet."""
    plein = np.nanmax(J) * 4
    return O.stereophotometrie(np.nan_to_num(J, nan=plein), L)


def etalonner(objet, q=12, vues=None, pixels=1500):
    """Écrit `etalon.json` : intensité de chaque lampe (médiane 1), et pour chaque caméra la valeur linéaire d'un blanc parfait à `REFERENCE` mm, par couleur.

    L'objet doit être mat, d'un seul blanc, et n'être jamais segmenté. Les auteurs ne donnent aucune intensité (`pl_intensity` vaut 1 partout), et leurs photos sont verdâtres."""
    ob = Objet(objet, vues)
    toutes, lu = list(range(N_LAMPES)), {}
    for v in ob.vues:
        _, _, J, L, _ = relever(ob, v, toutes, q, maximum=pixels)
        lu[v] = J, L
        print(ob.nom, v, J.shape[1], "pixels", flush=True)
    niveau = np.nanquantile(np.concatenate([np.nanmax(J.mean(-1), axis=0) for J, _ in lu.values()]), 0.9)
    gains = np.ones(N_LAMPES)
    for _ in range(3):  # les normales dépendent un peu des gains, et l'inverse
        table, blancs = np.full((len(lu), N_LAMPES), np.nan), {}
        for i, (v, (J, L)) in enumerate(lu.items()):
            X = J / (niveau * gains[:, None, None]).astype(np.float32)
            N, albedo = normales(X, L)
            cos = np.einsum("lpi,pi->lp", L, N)
            prevu, mesure = cos * albedo.mean(1), X.mean(-1)
            ok = (cos > 0.4) & (prevu > 0.05) & np.isfinite(mesure)
            table[i] = [np.median(mesure[j, ok[j]] / prevu[j, ok[j]]) if ok[j].sum() > 60 else np.nan for j in toutes]
            blancs[v] = (np.median(albedo, axis=0) * niveau / ALBEDO_BLANC).tolist()
        vu = np.isfinite(table).sum(0) >= 2
        pas = np.ones(N_LAMPES)
        pas[vu] = np.nanmedian(table[:, vu], axis=0)
        gains *= pas / np.median(pas[vu])
    ecart = float(np.nanmedian(np.abs(table[:, vu] / pas[vu] - 1)))
    B = np.array(list(blancs.values()))
    r = {"objet": ob.nom, "gains": gains.tolist(), "mesurees": vu.tolist(), "blancs": blancs, "ecart_entre_vues": ecart}
    hors_depot(racine() / "etalon.json").write_text(json.dumps(r), encoding="utf-8")
    print(f"{vu.sum()} lampes mesurées sur {N_LAMPES}, écart type {gains[vu].std():.3f}, désaccord entre vues {ecart:.3f}")
    print(f"blanc moyen {B.mean(0).round(4).tolist()}, écart relatif entre caméras {(B.std(0) / B.mean(0)).round(3).tolist()}")
    if ecart > 0.1:
        print("ATTENTION : désaccord de plus de 10 % entre vues, l'objet n'est sans doute pas assez mat ou pas assez uni")
    return r


def lire_etalon():
    """(gains [L], lampes mesurées [L], {vue: blanc [3]}, blanc médian pour une caméra non mesurée)."""
    f = racine() / "etalon.json"
    if not f.exists():
        raise FileNotFoundError(f"{f} absent : lancer `etalonner` sur un objet blanc et mat. Sans lui, les lampes et les couleurs seraient fausses")
    e = json.loads(f.read_text(encoding="utf-8"))
    if len(e["gains"]) != N_LAMPES:
        raise ValueError(f"{f} ne vaut pas pour {N_LAMPES} lampes")
    return np.array(e["gains"]), np.array(e["mesurees"]), {v: np.array(b) for v, b in e["blancs"].items()}, np.median(list(e["blancs"].values()), axis=0)


def preparer_maillage(objet, q=2, lampes=60, marge=24):
    """Entrée de RNb-NeuS2 (`olatverse/rnb/<objet>/`), en mm, aux mêmes conventions que `openillum.preparer`. Pour un objet sans maillage, ou au maillage trop grossier."""
    ob, (gains, permis, blancs, moyen) = Objet(objet), lire_etalon()
    sortie = hors_depot(racine() / "rnb" / ob.nom)
    for n in ("normal", "albedo", "mask"):
        (sortie / n).mkdir(parents=True, exist_ok=True)
    boites = {v: O.cadre(ob.masques[v], marge, q) for v in ob.vues}
    H, W = (min(max(b[i + 1] - b[i] for b in boites.values()), TAILLE[i // 2] // q * q) for i in (0, 2))  # RNb-NeuS2 veut des images de même taille
    table = {}
    for i, v in enumerate(ob.vues):
        K, R, C = ob.cams[v]
        y0, x0 = min(boites[v][0], TAILLE[0] - H), min(boites[v][2], TAILLE[1] - W)
        choix = choisir_lampes(ob.lampes, C, ob.centre, lampes, angle=80, permis=permis)  # plus large que pour la chaîne : des lampes écartées fixent mieux les normales
        m, (y, x), J, L, d = relever(ob, v, choix, q, (y0, y0 + H, x0, x0 + W))
        J /= (gains[choix][:, None, None] * blancs.get(v, moyen)).astype(np.float32)
        N, albedo = np.zeros((len(x), 3), np.float32), np.zeros((len(x), 3), np.float32)
        for a in range(0, len(x), 20_000):
            t = slice(a, a + 20_000)
            N[t], albedo[t] = normales(J[:, t], L[:, t])
        dos = (N * d).sum(1) > -0.05  # tournée à l'opposé de la caméra : mesure ratée
        N[dos] = -d[dos]
        n_img, a_img = np.zeros((*m.shape, 3)), np.zeros((*m.shape, 3))
        n_img[y, x], a_img[y, x] = (N @ R * [1, -1, -1] + 1) / 2, albedo
        O._png16(sortie / "normal" / f"{i:03d}.png", n_img)
        O._png16(sortie / "albedo" / f"{i:03d}.png", a_img)
        Image.fromarray(m.astype(np.uint8) * 255).save(sortie / "mask" / f"{i:03d}.png")
        K4, M, S = np.eye(4), np.eye(4), np.diag([ob.rayon, ob.rayon, ob.rayon, 1.0])
        K4[:3, :3] = O.reduire_K(K, x0, y0, q) + [[0, 0, 0.5], [0, 0, 0.5], [0, 0, 0]]  # son premier pixel est centré en (0,5 ; 0,5)
        M[:3, :3], M[:3, 3] = R.T, -R.T @ C
        S[:3, 3] = ob.centre
        table[f"world_mat_{i}"], table[f"scale_mat_{i}"] = K4 @ M, S
        print(ob.nom, v, m.shape, f"{100 * dos.mean():.1f} % de normales ratées", flush=True)
    np.savez(sortie / "cameras.npz", **table)
    (sortie / "vues.json").write_text(json.dumps(ob.vues), encoding="utf-8")
    return sortie


# ------------------------------------------------------------------------------------------------ conversion

def trouver_maillage(ob):
    """Le nôtre s'il existe, sinon celui des auteurs (42 objets de validation)."""
    for f in (racine() / "maillages" / f"{ob.nom}.ply", *sorted(ob.dossier.glob("model/**/*.ply")), *sorted(ob.dossier.glob("model/**/*.obj"))):
        if f.exists():
            return f
    raise FileNotFoundError(f"{ob.nom} n'a pas de maillage : `preparer_maillage`, RNb-NeuS2, puis `openillum exporter` vers {racine() / 'maillages' / (ob.nom + '.ply')}")


def lire_maillage(chemin, ob):
    """Le maillage en mm dans le repère des caméras. Mètres ou millimètres se reconnaissent à la taille de l'objet, et rien d'autre n'est accepté."""
    import trimesh

    m = trimesh.load(chemin, process=False, force="mesh")
    for unite in (1.0, MM):
        b = np.asarray(m.bounds) * unite
        if 0.4 < np.linalg.norm(b[1] - b[0]) / (2 * ob.rayon) < 1.5 and np.linalg.norm(b.mean(0) - ob.centre) < 0.5 * ob.rayon:
            m.apply_scale(unite)
            return m
    raise ValueError(f"{chemin} n'est pas à la place de l'objet : boîte {np.asarray(m.bounds).round(3).tolist()}, objet attendu en {ob.centre.round(0).tolist()} mm, rayon {ob.rayon:.0f} mm. "
                     "Maillage d'un autre repère, ou scène entière avec son support")


def convertir(objet, maillage=None, lampes=30, vues=None, q=None, marge=24, preuve=False):
    """Écrit `olatverse/<objet>/` au format libre. Chaque vue a ses propres lampes (`choisir_lampes`). Les intensités et les blancs de `etalon.json` sont retirés des photos."""
    import trimesh

    sortie = sortie_de(brut(objet).name, preuve)
    ob, (gains, permis, blancs, moyen) = Objet(objet, vues), lire_etalon()
    source = Path(maillage) if maillage else trouver_maillage(ob)
    m = lire_maillage(source, ob)
    cote = max(max(np.ptp(np.nonzero(ob.masques[v])[0]), np.ptp(np.nonzero(ob.masques[v])[1])) + 1 for v in ob.vues)
    q = q or int(np.ceil(cote / 1200))
    if (sortie / "verite").exists() and (sortie / "maillage.ply").exists() and not np.array_equal(lire_ply(sortie / "maillage.ply")[1], np.asarray(m.faces)):
        raise ValueError(f"{sortie} est déjà annoté sur un autre maillage : ses étiquettes, une par face, ne vaudraient plus")
    for d in ("masques", "images"):  # une conversion d'avant, avec d'autres lampes, laisserait ses photos. `verite/` n'est jamais touché
        shutil.rmtree(sortie / d, ignore_errors=True)
        (sortie / d).mkdir(parents=True)
    trimesh.Trimesh(m.vertices, m.faces, process=False).export(sortie / "maillage.ply")
    choix = {v: choisir_lampes(ob.lampes, ob.cams[v][2], ob.centre, lampes, permis=permis) for v in ob.vues}
    blanc = {v: blancs.get(v, moyen) for v in ob.vues}
    # Un seul plafond par couleur pour tout l'objet, car le format n'en a qu'un par lampe. Un pixel coupé y est porté, les autres gardent leur valeur
    plafond = np.max([1 / LUMINOSITE / (gains[choix[v]].min() * blanc[v]) for v in ob.vues], axis=0)
    poses, part = [], []
    for v in ob.vues:
        K, R, C = ob.cams[v]
        boite = y0, y1, x0, x1 = O.cadre(ob.masques[v], marge, q)
        masque = O.reduire(ob.masques[v][y0:y1, x0:x1].astype(np.float32), q) > 0.5
        Image.fromarray(masque.astype(np.uint8) * 255).save(sortie / "masques" / f"{v}.png")
        pile, coupes = lire_vue(ob.dossier, v, [numero(j) for j in choix[v]], boite, q)
        pile = np.where(coupes, plafond, pile / (gains[choix[v]][:, None, None, None] * blanc[v])).astype(np.float32)
        noms = [f"images/{v}_{j:03d}.exr" for j in choix[v]]
        with ThreadPoolExecutor(4) as ex:
            list(ex.map(lambda t: O._exr(sortie / t[0], t[1]), zip(noms, pile)))
        poses.append({"nom": v, "K": O.reduire_K(K, x0, y0, q).tolist(), "R": R.tolist(), "C": C.tolist(), "images": noms, "masque": f"masques/{v}.png",
                      "lumieres": ob.lampes[choix[v]].tolist()})
        part.append(float(coupes.any(-1)[:, masque].mean()))
        print(ob.nom, v, masque.shape, f"{100 * part[-1]:.2f} % de lectures coupées", flush=True)
    contenu = {"maillage": "maillage.ply", "gamma": 1.0, "distance_reference": REFERENCE, "poses": poses, "coupe": [plafond.tolist()] * lampes,
               "source": "OLATverse, données privées, redistribution interdite", "maillage_source": str(source), "reduction": q, "lampes": choix, "part_coupee": float(np.mean(part))}
    (sortie / "objet.json").write_text(json.dumps(contenu), encoding="utf-8")
    return sortie


# ------------------------------------------------------------------------------------------------ contrôles

def _projection(K, R, C):
    """P 3 x 4 pour `O.rasteriser`, dont le premier pixel est centré en (0,5 ; 0,5)."""
    return (np.array(K) + [[0, 0, 0.5], [0, 0, 0.5], [0, 0, 0]]) @ np.c_[np.array(R).T, -np.array(R).T @ np.array(C)]


def controler(objet, preuve=False, planche=None, vues=6):
    """Silhouettes du maillage contre les masques, normales contre celles de `preparer_maillage` si elles existent, et photos contre un modèle mat (`openillum.lambert`, avec embreex).

    Les bornes sont celles de nos objets d'OpenIllumination qui se lisent bien (E119) : IoU de 0,95, corrélation de 0,5 à 0,9."""
    import trimesh

    d = sortie_de(objet, preuve)
    contenu = json.loads((d / "objet.json").read_text(encoding="utf-8"))
    m = trimesh.load(d / "maillage.ply", process=False, force="mesh")
    S, F, NS = np.asarray(m.vertices, float), np.asarray(m.faces), np.asarray(m.vertex_normals)
    ious, lignes = {}, []
    for p in contenu["poses"]:
        with Image.open(d / p["masque"]) as im:
            masque = np.asarray(im) > 0
        vu = O.rasteriser(S, F, _projection(p["K"], p["R"], p["C"]), masque.shape)[0] >= 0
        ious[p["nom"]] = float((vu & masque).sum() / max((vu | masque).sum(), 1))
        lignes.append((masque, vu))
    pire = min(ious, key=ious.get)
    r = {"objet": objet, "faces": len(F), "boite_mm": np.ptp(S, axis=0).round(1).tolist(), "iou_mediane": round(float(np.median(list(ious.values()))), 3), "iou_pire": round(ious[pire], 3), "vue_pire": pire,
         "part_coupee": round(contenu["part_coupee"], 4)}
    fautes = [] if r["iou_mediane"] > 0.95 else ["silhouettes : le maillage ne colle pas aux masques"]
    rnb = racine() / "rnb" / objet
    if (rnb / "vues.json").exists():
        cams, angles = np.load(rnb / "cameras.npz"), []
        for i in range(len(json.loads((rnb / "vues.json").read_text()))):
            P = cams[f"world_mat_{i}"][:3]
            with Image.open(rnb / "normal" / f"{i:03d}.png") as im:
                photo = np.asarray(im.convert("RGB"), float) / 255 * 2 - 1
            with Image.open(rnb / "mask" / f"{i:03d}.png") as im:
                face, lam = O.rasteriser(S, F, P, photo.shape[:2])
                commun = (face >= 0) & (np.asarray(im) > 0)
            N = (NS[F[face[commun]]] * lam[commun][:, :, None]).sum(1) @ O.rotation(P).T * [1, -1, -1]
            n = np.linalg.norm(N, axis=1) * np.linalg.norm(photo[commun], axis=1)
            angles.append(np.degrees(np.arccos(np.clip((N * photo[commun]).sum(1) / np.maximum(n, 1e-9), -1, 1))))
        r["angle_median"] = round(float(np.median(np.concatenate(angles))), 1)
        if r["angle_median"] > 15:
            fautes.append("normales : maillage trop grossier ou faux, passer par RNb-NeuS2")
    try:
        scene = charger_scene(d.parent.name, d.name, "d8")
    except ImportError as e:
        r["modele_mat"] = f"non fait : {e}"
    else:
        choisies = [scene.poses[i] for i in np.linspace(0, len(scene.poses) - 1, min(vues, len(scene.poses))).astype(int)]
        r["modele_mat"] = x = O.resumer(O.lambert(scene, O.releve(scene, choisies, 4)))
        # Chaque vue a ses lampes, donc les rangs mêlent des lampes différentes : seul l'ensemble se lit, pas « par lampe »
        if x["correlation_mediane"] < 0.5:
            fautes.append("modèle mat : les photos ne suivent pas les lampes, voir `inspecter`")
        if not 0.75 < x["pente_log"] < 1.25:
            fautes.append("modèle mat : photos non linéaires")
    if planche:
        k = np.linspace(0, len(lignes) - 1, min(4, len(lignes))).astype(int)
        h = max(lignes[i][0].shape[0] for i in k)
        vignettes = []
        for i in k:
            masque, vu = lignes[i]
            photo = np.mean([lire_exr(d / n) for n in contenu["poses"][i]["images"]], axis=0)
            photo = np.clip(photo / max(np.quantile(photo[masque], 0.99), 1e-6), 0, 1) ** (1 / 2.2)
            diff = np.ones((*masque.shape, 3))
            diff[masque & vu], diff[masque & ~vu], diff[vu & ~masque] = 0.6, [1, 0, 0], [0, 0, 1]  # rouge : le maillage manque, bleu : il déborde
            toile = np.ones((h, 2 * masque.shape[1], 3))
            toile[:masque.shape[0]] = np.concatenate([photo, diff], 1)
            vignettes.append(toile)
        Image.fromarray((np.concatenate(vignettes, 1) * 255).astype(np.uint8)).save(hors_depot(planche))
    return r | {"fautes": fautes}


def accord_contour(m, N_cam, yx):
    """Proche de 1 quand les normales regardent la caméra et, le long du bord, le dehors du masque. Bas ou négatif si les lampes sont en miroir ou dans un autre repère."""
    from scipy import ndimage

    dist = ndimage.distance_transform_edt(np.pad(m, 1))[1:-1, 1:-1]
    gy, gx = np.gradient(ndimage.gaussian_filter(dist, 1.5))
    y, x = yx
    bord = dist[y, x] <= 3
    dehors, n = -np.stack([gx, gy], -1)[y[bord], x[bord]], N_cam[bord, :2]
    cos = np.median((dehors * n).sum(1) / np.maximum(np.linalg.norm(dehors, axis=1) * np.linalg.norm(n, axis=1), 1e-9))
    return float(min(cos, 2 * (N_cam[:, 2] < 0).mean() - 1))


def epreuve_lampes(ob, vue, q=8):
    """Les photos d'une vue contre un modèle mat : accord du contour, résidu avec chaque lampe à sa place ou décalée d'un rang, et pente de la réponse à la lumière."""
    toutes = [j for j in range(N_LAMPES) if j not in TRAPPE]
    m, yx, J, L, _ = relever(ob, vue, toutes, q, maximum=4000)
    if (racine() / "etalon.json").exists():  # sans lui, les écarts d'intensité entre lampes gonflent le résidu et la pente
        J = J / lire_etalon()[0][toutes][:, None, None].astype(np.float32)
    J = J / np.nanquantile(np.nanmax(J.mean(-1), axis=0), 0.9)
    res = {}
    for nom, k in (("juste", 0), ("avance", 1), ("retard", -1)):
        N, albedo = normales(J, np.roll(L, k, axis=0))
        cos = np.einsum("lpi,pi->lp", np.roll(L, k, axis=0), N)
        prevu, lu = cos * albedo.mean(1), J.mean(-1)
        ok = (cos > 0.25) & (prevu > 0.03) & (lu > 0.01)  # un NaN n'est jamais plus grand
        res[nom] = float(np.median(np.abs(lu[ok] / prevu[ok] - 1)))
        if k == 0:
            contour = accord_contour(m, N @ ob.cams[vue][1], yx)
            x, y = np.where(ok, np.log(np.where(ok, prevu, 1)), 0), np.where(ok, np.log(np.where(ok, lu, 1)), 0)
            n = np.maximum(ok.sum(0), 1)
            dx, dy = (x - x.sum(0) / n) * ok, (y - y.sum(0) / n) * ok
            pente = float((dx * dy).sum() / (dx * dx).sum())
    return contour, res, pente


def inspecter(dossier, vues=3):
    """Un objet téléchargé contre chaque hypothèse de ce module. Rend la liste des (tenue ou non, texte), sans s'arrêter à la première qui tombe."""
    d, bilan = brut(dossier), []
    attendues, n_images = pleine_lumiere()

    def dire(ok, texte):
        bilan.append((bool(ok), texte))
        print("oui " if ok else "NON ", texte, flush=True)

    def essai(titre, f):
        try:
            dire(*f())
        except Exception as e:  # une hypothèse fausse en fait tomber d'autres : on veut la liste entière
            dire(False, f"{titre} : {type(e).__name__}, {e}")

    def arborescence():
        manque = [x for x in ("masked_olat", "mask", "pbr", "all_cam.json") if not (d / x).exists()]
        noms = sorted(p.name for p in (d / "masked_olat").iterdir())
        nombres = {v: len(fichiers(d, v)) for v in noms}
        faux = {v: n for v, n in nombres.items() if n != n_images or set(fichiers(d, v)) != set(range(n_images))}
        return not manque and len(noms) == N_VUES and not faux, f"arborescence : {len(noms)} vues sur {N_VUES}, {n_images} photos par vue attendues, fautives {faux or 'aucune'}, absents {manque or 'aucun'}"

    def taille():
        v = sorted(p.stem for p in (d / "mask").glob("Cam*.png"))[0]
        with Image.open(fichiers(d, v)[PREMIERE]) as im:
            a, mode = np.asarray(im.convert("RGB")), im.mode
        dehors = float(a[~lire_masque(d, v)].max(initial=0))
        return a.shape[:2] == TAILLE and mode == "RGB", f"photos : {a.shape[:2]}, mode {mode}, plus grande valeur hors du masque {dehors:.0f} (fond effacé si proche de 0)"

    def poids():
        t = sum(p.stat().st_size for p in d.rglob("*") if p.is_file())
        return True, f"place : {t / 1e9:.2f} Go pour cet objet"

    def lampes():
        _, centre, rayon = lire_lampes()
        return True, f"lampes : {N_LAMPES} sur une sphère de {rayon:.0f} mm autour de {centre.round(0).tolist()}"

    essai("arborescence", arborescence)
    essai("photos", taille)
    essai("place", poids)
    essai("lampes", lampes)
    try:
        ob = Objet(d)
    except Exception as e:
        dire(False, f"caméras : {type(e).__name__}, {e}")
        return bilan
    ecart = ecart_des_masques({v: ob.cams[v] for v in ob.masques}, ob.masques)[0]
    dire(ecart < 0.15, f"caméras : repère `{REPERE}`, objet de {ob.rayon:.0f} mm de rayon en {ob.centre.round(0).tolist()}, à {np.linalg.norm(ob.centre - ob.banc):.0f} mm du centre des lampes, masques d'accord à {ecart:.3f} près")
    choisies = choisir_vues({v: ob.cams[v][2] for v in ob.masques}, ob.centre, vues)

    def eclat(v, numeros, q=8):
        pile, _ = lire_vue(d, v, numeros, O.cadre(ob.masques[v], 24, q), q)
        m = O.reduire(ob.masques[v][slice(*O.cadre(ob.masques[v], 24, q)[:2]), slice(*O.cadre(ob.masques[v], 24, q)[2:])].astype(np.float32), q) > 0.99
        return pile[:, m]

    def intercalees():
        v = choisies[0]
        pile = eclat(v, [*attendues, *(n + 1 for n in attendues[:-1])])
        reference = np.median(pile[:len(attendues)], axis=0)
        ecarts = np.abs(pile - reference).mean((1, 2)) / reference.mean()
        pleines, lampes_ = ecarts[:len(attendues)].max(), ecarts[len(attendues):].min()
        return pleines < 0.1 and lampes_ > 2 * pleines, f"ordre des photos : les {len(attendues)} à pleine lumière se ressemblent à {100 * pleines:.1f} % près, la lampe qui suit en diffère d'au moins {100 * lampes_:.0f} %"

    def coupees():
        parts, bas = [], []
        for v in choisies:
            choix = choisir_lampes(ob.lampes, ob.cams[v][2], ob.centre, 30 if N_LAMPES > 60 else MINI)
            _, _, J, _, _ = relever(ob, v, choix, 4, maximum=4000)
            parts.append(np.isnan(J).any(-1).mean())
            bas.append(np.nanquantile(np.nanmin(J.mean(-1), axis=0), 0.05) / np.nanquantile(J.mean(-1), 0.95))
        return max(parts) < 0.05, f"valeurs : {100 * np.mean(parts):.2f} % de lectures coupées, noir à {100 * np.mean(bas):.1f} % du clair (un voile au-dessus de 3 % serait à retirer)"

    def polarisees():
        p = [v for v in POLARISEES if v in ob.cams]
        if not p:
            return False, "caméras polarisées absentes de la liste"
        blanches = [PREMIERE - 1]
        autres = np.median([eclat(v, blanches).mean() for v in choisies])
        for v in p:
            ob.masques.setdefault(v, lire_masque(d, v))
        x = np.median([eclat(v, blanches).mean() for v in p]) / autres
        return x < 0.8, f"caméras polarisées : {x:.2f} fois la clarté des autres (plus sombres attendues)"

    def somme():
        v, q = choisies[0], 8
        total = sum(eclat(v, [numero(j) for j in lot], q).sum(0) for lot in np.array_split(np.arange(N_LAMPES), max(N_LAMPES // 20, 1)))
        pleine = eclat(v, [PREMIERE - 1], q)[0]
        ok = (pleine < 0.9 / LUMINOSITE) & (pleine > 0.01)
        if ok.sum() < 100 or np.ptp(np.quantile(np.log(pleine[ok]), [0.05, 0.95])) < 0.5:
            return True, "linéarité par la somme des lampes : sans conclusion, objet trop uni ou pleine lumière coupée"
        x, y = np.log(total[ok]), np.log(pleine[ok])
        pente = np.std(y) / np.std(x) * np.sign(np.corrcoef(x, y)[0, 1])
        return 0.85 < pente < 1.15, f"linéarité : pleine lumière contre somme des {N_LAMPES} lampes, pente {pente:.2f} (1 attendu), corrélation {np.corrcoef(x, y)[0, 1]:.3f}"

    def place_des_lampes():
        lu = [epreuve_lampes(ob, v) for v in choisies]
        contour, pente = min(x[0] for x in lu), float(np.median([x[2] for x in lu]))
        res = {n: round(float(np.median([x[1][n] for x in lu])), 3) for n in ("juste", "avance", "retard")}
        ok = contour > 0.6 and res["juste"] < min(res["avance"], res["retard"]) and 0.75 < pente < 1.4
        return ok, f"place des lampes : accord du contour {contour:.2f} au pire (plus de 0,6 attendu), écart au modèle mat {res} (le juste doit être le plus bas), pente {pente:.2f}"

    def maillage():
        f = trouver_maillage(ob)
        m = lire_maillage(f, ob)
        return True, f"maillage : {f.name}, {len(m.faces)} faces, boîte de {np.ptp(m.vertices, axis=0).round(0).tolist()} mm"

    essai("ordre des photos", intercalees)
    essai("valeurs", coupees)
    essai("caméras polarisées", polarisees)
    essai("linéarité", somme)
    essai("place des lampes", place_des_lampes)
    try:
        trouver_maillage(ob)
    except FileNotFoundError:
        print("    aucun maillage fourni, c'est normal hors des 42 objets de validation : `preparer_maillage`")
    else:
        essai("maillage", maillage)
    return bilan


def principal(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    s = p.add_subparsers(dest="commande", required=True)
    c = s.add_parser("inspecter")
    c.add_argument("dossier")
    c = s.add_parser("etalonner")
    c.add_argument("objet")
    c.add_argument("--vues", type=int)
    c = s.add_parser("preparer_maillage")
    c.add_argument("objet")
    c.add_argument("--reduction", type=int, default=2)
    c.add_argument("--lampes", type=int, default=60)
    c = s.add_parser("convertir")
    c.add_argument("objets", nargs="+")
    c.add_argument("--maillage", type=Path)
    c.add_argument("--lampes", type=int, default=30)
    c.add_argument("--vues", type=int, help="par défaut, les 30 caméras sans filtre")
    c.add_argument("--reduction", type=int)
    c.add_argument("--preuve", action="store_true")
    c = s.add_parser("controler")
    c.add_argument("objet")
    c.add_argument("--preuve", action="store_true")
    c.add_argument("--planche", type=Path)
    a = p.parse_args(argv)
    if a.commande == "inspecter":
        fautes = [t for ok, t in inspecter(a.dossier) if not ok]
        print(f"{len(fautes)} hypothèse(s) fausse(s)" if fautes else "toutes les hypothèses tiennent")
        return bool(fautes)
    if a.commande == "etalonner":
        etalonner(a.objet, vues=a.vues)
    elif a.commande == "preparer_maillage":
        print(preparer_maillage(a.objet, a.reduction, a.lampes))
    elif a.commande == "convertir":
        for objet in a.objets:
            print(convertir(objet, a.maillage, a.lampes, a.vues, a.reduction, preuve=a.preuve), flush=True)
    else:
        r = controler(a.objet, a.preuve, a.planche)
        print(json.dumps(r, ensure_ascii=False))
        return bool(r["fautes"])


if __name__ == "__main__":
    raise SystemExit(principal())
