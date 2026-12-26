"""Modèles faits de vraies pièces assemblées : la pièce est l'emplacement de matière glTF (et le nœud nommé), pas une découpe au hasard.

python -m labo.sim2.pieces choisir <liste.json> [--n 2800] [--graine 7]     lit l'en-tête de chaque .glb d'Objaverse par requêtes partielles
python -m labo.sim2.pieces copier <liste.json> <dossier> [--coeurs 14]      copie, garde les modèles à deux emplacements visibles ou plus

`choisir` se lance là où le dépôt est entier : `exclus()` relit les listes des modèles d'évaluation. `copier` écrit `<dossier>/glbs/...` et
`<dossier>/modeles.json`, au format de `modeles.py` (catégorie, titre, auteur, page, licence) plus les emplacements de chaque modèle.
Licences gardées : CC BY et CC0 seulement.
"""

import argparse
import gzip
import json
import math
import random
import struct
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from multiprocessing import get_context
from pathlib import Path

import numpy as np

from labo.sim2.modeles import DEPOT, LIBRES, exclus

# Ce que nous voulons surtout : outils, cafetières et ustensiles, petits appareils, jouets, figurines, sacs, luminaires, lunettes, montres, instruments
VOULUES = """screwdriver hammer wrench drill power_shovel shovel knife scissors pliers saw axe padlock lock key flashlight lighter stapler_(stapling_machine) tape_measure
coffee_maker coffeepot kettle teakettle teapot pitcher_(vessel_for_liquid) thermos_bottle water_bottle bottle pan_(for_cooking) saucepan frying_pan pot cooking_utensil spatula ladle
spoon fork pepper_mill saltshaker blender mixer_(kitchen_tool) toaster corkscrew can_opener mug cup bowl vase jar tray
camera binoculars telephone cellular_telephone radio_receiver headset headphone earphone remote_control calculator clock alarm_clock iron_(for_clothing) hair_dryer electric_shaver
microphone speaker_(stero_equipment) television_camera typewriter sewing_machine vacuum_cleaner fan router_(computer_equipment) mouse_(computer_equipment) computer_keyboard joystick
toy figurine doll teddy_bear car_(automobile) train_(railroad_vehicle) truck airplane boat robot dinosaur rubber_duck puppet yo-yo tricycle kite dice domino game_board chessboard
statue_(sculpture) bust_(sculpture) gargoyle mask
backpack handbag suitcase briefcase tote_bag pouch wallet purse belt boot shoe glove helmet hat cap_(headwear)
lamp lantern chandelier lightbulb candlestick candle_holder table_lamp
goggles sunglasses spectacles watch wristwatch ring necklace bracelet medal trophy_cup crown
violin guitar drum_(musical_instrument) banjo trumpet saxophone flute_instrument harmonium piano accordion french_horn trombone clarinet cymbal gong
faucet doorknob fire_extinguisher fire_hydrant bell gun pistol sword dagger pen pencil toothbrush razorblade comb hairbrush
skateboard roller_skate bicycle motorcycle scooter fishing_rod tennis_racket baseball_bat ski_pole""".split()

TAILLE_MAX = 40e6


def _octets(url, entetes, debut, fin):
    with urllib.request.urlopen(urllib.request.Request(url, headers={**entetes, "Range": f"bytes={debut}-{fin}"}), timeout=60) as r:
        return r.read()


def entete(url, entetes):
    """Le bloc JSON d'un .glb, lu sans télécharger les triangles. Rend (json, taille du fichier)."""
    for essai in range(5):
        try:
            d = _octets(url, entetes, 0, 65535)
        except urllib.error.HTTPError as e:
            if e.code not in (429, 503):
                raise
            time.sleep(20 * (essai + 1))
            continue
        magie, _, total = struct.unpack("<4sII", d[:12])
        n = struct.unpack("<I", d[12:16])[0]
        if magie != b"glTF" or total > TAILLE_MAX or n > 8_000_000:
            return None, total
        if 20 + n > len(d):
            d += _octets(url, entetes, len(d), 19 + n)
        return json.loads(d[20:20 + n]), total
    raise RuntimeError("trop de requêtes")


def emplacements(g):
    """Emplacements de matière réellement portés par des triangles : nom, triangles, PBR, verre."""
    tri = {}
    for m in g.get("meshes", []):
        for p in m.get("primitives", []):
            if p.get("mode", 4) != 4 or "material" not in p or "POSITION" not in p.get("attributes", {}):
                continue
            a = p.get("indices", p["attributes"]["POSITION"])
            tri[p["material"]] = tri.get(p["material"], 0) + g["accessors"][a]["count"] // 3
    s = []
    for i, n in sorted(tri.items()):
        m = g["materials"][i]
        x = m.get("extensions", {})
        s.append({"nom": m.get("name") or "", "triangles": n, "verre": m.get("alphaMode") == "BLEND" or "KHR_materials_transmission" in x})
    return s


def choisir(a):
    from huggingface_hub import hf_hub_download, hf_hub_url
    from huggingface_hub.utils import build_hf_headers

    lire = lambda f: json.load(gzip.open(hf_hub_download(DEPOT, f, repo_type="dataset")))
    lvis, chemins = lire("lvis-annotations.json.gz"), lire("object-paths.json.gz")
    hors = exclus()
    du_lvis = {u: c for c, l in lvis.items() for u in l}
    def un(i):  # par leur nom : `snapshot_download` listerait d'abord les 800 000 fichiers du dépôt
        with gzip.open(hf_hub_download(DEPOT, f"metadata/000-{i:03d}.json.gz", repo_type="dataset")) as h:
            return {u: {"licence": m.get("license"), "titre": m.get("name"), "auteur": (m.get("user") or {}).get("displayName") or (m.get("user") or {}).get("username"),
                        "page": m.get("viewerUrl"), "categorie": du_lvis[u], "faces": m.get("faceCount")} for u, m in json.load(h).items() if u in du_lvis}

    fiches = {}
    with ThreadPoolExecutor(6) as ex:
        for d in ex.map(un, range(160)):
            fiches.update(d)
    par = {}
    for u, m in sorted(fiches.items()):
        if m["licence"] in LIBRES and u not in hors and 500 <= (m["faces"] or 0) <= 220_000:
            par.setdefault(m["categorie"], []).append(u)
    voulues = [c for c in dict.fromkeys(VOULUES) if c in par]
    print(len(fiches), "fiches,", sum(map(len, par.values())), "libres,", len(voulues), "catégories voulues présentes,", len(hors), "modèles exclus", flush=True)

    # Une file sans remise : quatre fois sur cinq une catégorie voulue (à parts égales), sinon n'importe laquelle
    alea = random.Random(a.graine)
    pioche = {c: alea.sample(par[c], len(par[c])) for c in sorted(par)}
    file = []
    while len(file) < 16_000 and any(pioche.values()):
        cats = [c for c in (voulues if alea.random() < 0.8 else sorted(par)) if pioche[c]]
        if cats:
            file.append(pioche[alea.choice(cats)].pop())

    entetes = build_hf_headers()

    def lire_un(u):
        try:
            g, taille = entete(hf_hub_url(DEPOT, chemins[u], repo_type="dataset"), entetes)
            s = emplacements(g) if g else []
            return u, s if 2 <= len(s) <= 80 else None, taille
        except Exception as e:
            return u, f"{type(e).__name__}", 0

    choisis, erreurs, lus, t0 = {}, 0, 0, time.time()
    with ThreadPoolExecutor(16) as ex:
        for debut in range(0, len(file), 400):
            for u, s, taille in ex.map(lire_un, file[debut:debut + 400]):
                lus += 1
                if isinstance(s, str):
                    erreurs += 1
                elif s:
                    choisis[u] = {**fiches[u], "chemin": chemins[u], "octets": taille, "entete": s}
            print(f"{lus} lus, {len(choisis)} à deux emplacements ou plus, {erreurs} erreurs, {time.time() - t0:.0f} s, {sum(m['octets'] for m in choisis.values()) / 1e9:.1f} Go", flush=True)
            if len(choisis) >= a.n:
                break
    a.liste.write_text(json.dumps(choisis, ensure_ascii=False, indent=0), encoding="utf-8")


# ------------------------------------------------------------------------------------------------ lecture des pièces

def _image_moyenne(im):
    return np.asarray(im.convert("RGB").resize((16, 16)), float).reshape(-1, 3).mean(0) / 255


def _pbr(mat, couleurs):
    """Ce que le modèle dit de sa matière. Le métal et la rugosité ne comptent que sans texture : avec elle, le facteur vaut 1 par défaut."""
    mr = getattr(mat, "metallicRoughnessTexture", None) is not None
    metal, rugo = getattr(mat, "metallicFactor", None), getattr(mat, "roughnessFactor", None)
    d = {"nom": str(getattr(mat, "name", None) or ""), "metal": None if mr else (1.0 if metal is None else float(metal)), "rugosite": None if mr else (1.0 if rugo is None else float(rugo)),
         "verre": getattr(mat, "alphaMode", None) == "BLEND", "texture": getattr(mat, "baseColorTexture", None) is not None}
    if couleurs:  # couleur diffuse moyenne, linéaire
        f = getattr(mat, "baseColorFactor", None)
        c = np.ones(3) if f is None else np.asarray(f, float)[:3]
        c = c / 255 if np.asarray(f).dtype.kind in "ui" else c
        try:
            if d["texture"]:
                c = c * _image_moyenne(mat.baseColorTexture) ** 2.2
        except Exception:
            pass
        d["couleur"] = [round(float(min(1.0, max(0.0, x))), 4) for x in c]
    return d


def lire_pieces(chemin, couleurs=False):
    """Sommets, faces, normales, et pour chaque face la pièce (emplacement et nœud nommé) et l'emplacement de matière. Axe Z vers le haut.

    Contrairement à `lire_glb`, rien n'est découpé en morceaux connexes et aucune pièce n'est regroupée avec une autre."""
    import trimesh

    from affinite_contexte.maillages import accorder, orienter

    scene = trimesh.load(chemin, force="scene", process=False)
    vs, fs, ns, slots, pieces, decal, noms, infos, parts = [], [], [], [], [], 0, {}, [], {}
    for noeud in scene.graph.nodes_geometry:
        T, nom = scene.graph[noeud]
        g = scene.geometry[nom]
        if not hasattr(g, "faces") or not len(g.faces):
            continue
        vs.append(trimesh.transform_points(np.asarray(g.vertices, float), T))
        n = np.asarray(g.vertex_normals, float) @ np.linalg.pinv(T[:3, :3])
        ns.append(n / np.linalg.norm(n, axis=1, keepdims=True).clip(1e-9))
        fs.append(np.asarray(g.faces) + decal)
        decal += len(g.vertices)
        mat = getattr(getattr(g, "visual", None), "material", None)
        cle = str(getattr(mat, "name", None) or "") or f"#{id(mat)}"
        if cle not in noms:
            noms[cle] = len(noms)
            infos.append(_pbr(mat, couleurs))
        slots.append(np.full(len(g.faces), noms[cle]))
        pieces.append(np.full(len(g.faces), parts.setdefault((noms[cle], str(noeud)), len(parts))))
    v, f, n = np.vstack(vs), np.vstack(fs), np.vstack(ns)
    slot, piece = np.concatenate(slots), np.concatenate(pieces)
    tourne = np.array([[1.0, 0, 0], [0, 0, 1.0], [0, -1.0, 0]])  # glTF a l'axe Y vers le haut
    v, n = v @ tourne, n @ tourne
    ok = np.linalg.norm(np.cross(v[f[:, 1]] - v[f[:, 0]], v[f[:, 2]] - v[f[:, 0]]), axis=1) > 1e-14
    f, slot, piece = f[ok], slot[ok], piece[ok]
    piece = np.unique(piece, return_inverse=True)[1]
    f, n, *_ = orienter(v, f, n, piece)
    v, f, n, _ = accorder(v, f, n)
    return v, f, n, piece, slot, infos


def visibles(v, f, slot, n_slots, rayons=72):
    """Part de la surface vue occupée par chaque emplacement, sous des directions réparties de 15 degrés sous l'horizon au zénith."""
    from affinite_contexte.lecture import Rayons

    centre = (v.min(0) + v.max(0)) / 2
    r = np.linalg.norm(v - centre, axis=1).max()
    R = Rayons(((v - centre) * (100 / r)).astype(np.float32), f.astype(np.int32), fils=1)
    compte = np.zeros(n_slots)
    g = np.linspace(-100, 100, rayons)
    X, Y = np.meshgrid(g, g)
    for k in range(40):
        z = -0.26 + 1.25 * (k + 0.5) / 40
        a = k * 2.399963
        d = np.array([math.cos(a) * math.sqrt(1 - min(z, 0.99) ** 2), math.sin(a) * math.sqrt(1 - min(z, 0.99) ** 2), min(z, 0.99)])
        u = np.cross(d, [0, 0, 1.0])
        u /= np.linalg.norm(u)
        w = np.cross(d, u)
        o = (X.ravel()[:, None] * u + Y.ravel()[:, None] * w + 250 * d).astype(np.float32)
        i, _ = R.premier(o, np.broadcast_to(-d, o.shape).astype(np.float32))
        compte += np.bincount(slot[i[i >= 0]], minlength=n_slots)
    return compte / max(1, compte.sum())


PART_MIN = 0.03  # un emplacement compte s'il occupe au moins 3 % de la surface vue


def _examiner(x):
    u, fiche, dossier = x
    chemin = Path(dossier) / fiche["chemin"]
    try:
        v, f, n, piece, slot, infos = lire_pieces(chemin, couleurs=True)
        if not 500 <= len(f) <= 220_000 or not np.isfinite(v).all() or not np.ptp(v, axis=0).max() > 0:
            return u, None, "faces"
        part = visibles(v, f, slot, len(infos))
        if (part >= PART_MIN).sum() < 2:
            return u, None, "un seul emplacement visible"
        verres = {e["nom"] for e in fiche.get("entete", []) if e["verre"]}
        for d, p in zip(infos, part):
            d["part"], d["verre"] = round(float(p), 4), d["verre"] or d["nom"] in verres
        return u, {"emplacements": infos, "pieces": int(piece.max()) + 1, "faces": int(len(f))}, ""
    except Exception as e:
        return u, None, type(e).__name__


def copier(a):
    from huggingface_hub import hf_hub_download

    liste = json.loads(a.liste.read_text(encoding="utf-8"))
    a.dossier.mkdir(parents=True, exist_ok=True)
    t0 = time.time()

    def un(u):
        for essai in range(6):
            try:
                hf_hub_download(DEPOT, liste[u]["chemin"], repo_type="dataset", local_dir=a.dossier)
                return u
            except Exception as e:
                erreur = type(e).__name__
                time.sleep(30 * essai)
        print(u, erreur, flush=True)

    with ThreadPoolExecutor(12) as ex:
        bons = [u for u in ex.map(un, sorted(liste)) if u]
    print(len(bons), "copiés en", round(time.time() - t0), "s", flush=True)
    fiches, rejets = {}, {}
    with get_context("spawn").Pool(a.coeurs, maxtasksperchild=40) as pool:
        for k, (u, d, pourquoi) in enumerate(pool.imap_unordered(_examiner, [(u, liste[u], str(a.dossier)) for u in bons], chunksize=2)):
            if d:
                fiches[u] = {**{c: liste[u][c] for c in ("licence", "titre", "auteur", "page", "categorie", "chemin")}, **d}
            else:
                rejets[pourquoi] = rejets.get(pourquoi, 0) + 1
                (a.dossier / liste[u]["chemin"]).unlink(missing_ok=True)
            if k % 200 == 199:
                print(f"{k + 1} examinés, {len(fiches)} gardés", flush=True)
    (a.dossier / "modeles.json").write_text(json.dumps(dict(sorted(fiches.items())), ensure_ascii=False, indent=0), encoding="utf-8")
    lic = {l: sum(m["licence"] == l for m in fiches.values()) for l in sorted(LIBRES)}
    print(len(fiches), "modèles gardés,", lic, ", rejets", rejets, ",", round(time.time() - t0), "s", flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    s = p.add_subparsers(dest="quoi", required=True)
    c = s.add_parser("choisir")
    c.add_argument("liste", type=Path)
    c.add_argument("--n", type=int, default=2800)
    c.add_argument("--graine", type=int, default=7)
    c = s.add_parser("copier")
    c.add_argument("liste", type=Path)
    c.add_argument("dossier", type=Path)
    c.add_argument("--coeurs", type=int, default=14)
    a = p.parse_args()
    {"choisir": choisir, "copier": copier}[a.quoi](a)
