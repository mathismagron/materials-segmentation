"""E132 : la finesse des frontières. Mesure, et reprise des bords d'une carte par vue.

    python -m labo.reel.frontieres mesurer <cartes>:<essai@niveau> [...] [--objets ...] [--json <f>]
        F-score des frontières entre matières, à 0,5, 1, 2 et 4 mm, moyenne des vues d'un objet. La vérité est celle de chaque pixel. `sneakers` : zone de réglage seulement.
    python -m labo.reel.frontieres reprendre <cartes>:<essai@niveau> <sortie> --avis <dossier>:<poids> [...] [--methode groupes|crf|vues|vues+crf] [--photos <photos de labo.lampes>] [--locale] [--dev cuda]
        Les mêmes groupes, avec des bords repris. Écrit des cartes au même format, notées comme les autres.

Aucune vérité ne sert à reprendre un bord. Une frontière ne peut que se déplacer, de `PORTEE_MM` au plus : aucune ne naît, un décor n'en crée donc pas.
"""

import argparse
import json
import os
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import torch
from PIL import Image
from scipy import ndimage

from labo.reel.avis import DEV2, MESURES, S
from labo.visuel import BANC, SANS_SENS, DEV3, GRIS, juge230

TOLERANCES_MM = (0.5, 1.0, 2.0, 4.0)
INCONNU = -6.0
PORTEE_MM, SUR_MM = 5.0, 2.5  # une frontière bouge au plus de l'un ; une cellule plus loin que l'autre de toute frontière décrit sûrement sa matière
VOISINS_CRF, SIGMA_LIEU, SIGMA_PHOTO, POIDS_CRF, TOURS_CRF = 4, 2.0, 0.06, 4.0, 8
LOCAL_MM, RAPPEL = 4.0, 0.02  # `--locale` : écart-type du voisinage où un groupe se décrit, et poids de la moyenne du groupe entier, qui parle seule là où le voisinage est vide


PELUCHES = ("obj_13_mushroom", "obj_05_hedgehog", "obj_04_dolphin")  # E184 : annotées et validées (labels-v8). Développement seulement, un garde-fou sur un autre dispositif, jamais dans la moyenne des autres objets
PREUVES = ("obj_16_friends_cup", "obj_18_fabric_hat")  # vérités gardées par xelema, lues une seule fois, chaîne figée, le 2026-12-31. Rien d'autre ne les ouvre


def verite_pixels(cas):
    """Matière de chaque pixel de la photo (0 dehors, 255 incertain), sans variante."""
    from donnees import annotation, notation, zones

    objet, tier, pose = cas.rsplit("_", 3)[0], cas.rsplit("_", 3)[1], int(cas.rsplit("_", 2)[1][1:])
    if objet in (*DEV2, *DEV3, *MESURES, *PELUCHES, *PREUVES):
        B = Path.home() / "donnees" / ("dev2-affinite" if objet in DEV2 else "dev3-affinite" if objet in DEV3 else "bonn2012" if objet in MESURES else "openillumination")
        return np.asarray(Image.open(B / objet / "verite" / "d8" / f"pose_{pose:02d}" / "materiau.png")).astype(np.int64)
    if objet[0] == "b" and objet[1:].isdigit():  # E268 : le banc de chaussures simulées aux vraies matières
        return np.asarray(Image.open(Path(os.environ["MATERIALS_SEG_DATA"]) / "banc258" / objet / "verite" / "d8" / f"pose_{pose:02d}" / "materiau.png")).astype(np.int64)
    if juge230(objet):  # E230 : `juge230a/c01a`, `juge230b/c01b`, `juge230x/c01_xbaaa`
        jeu = "juge230" + ("x" if "_" in objet else objet[-1])
        return np.asarray(Image.open(Path(os.environ["MATERIALS_SEG_DATA"]) / jeu / objet / "verite" / "d8" / f"pose_{pose:02d}" / "materiau.png")).astype(np.int64)
    if objet in SANS_SENS:  # une seule résolution
        return np.asarray(Image.open(Path(os.environ["MATERIALS_SEG_DATA"]) / "synthetic" / objet / "verite" / f"pose_{pose:02d}" / "materiau.png")).astype(np.int64)
    if objet in BANC:  # E156 : les quatre scènes neuves pour la chaîne à trame
        return np.asarray(Image.open(Path(os.environ["MATERIALS_SEG_DATA"]) / "synthetic" / objet / "verite" / tier / f"pose_{pose:02d}" / "materiau.png")).astype(np.int64)
    jeu = json.loads((Path(__file__).parent / "poses.json").read_text(encoding="utf-8"))["objets"][objet]["jeu"]
    legende, materiau, zone = notation.verite(jeu, objet, tier, pose)
    m = np.asarray(zones.lecture_carte(legende, materiau, zone, None)).astype(np.int64) if zone is not None else np.asarray(materiau).astype(np.int64)
    m[m == zones.HORS_NOTE] = 255
    assert annotation
    return m


def grille(v, cellules, forme, vide):
    """Une valeur par cellule remise dans la grille [h, w, ...]."""
    h, w = int(forme[0]), int(forme[1])
    g = np.full((h * w, *np.shape(v)[1:]), vide, np.asarray(v).dtype)
    g[cellules] = v
    return g.reshape(h, w, *np.shape(v)[1:])


def pas_mm(P, cellules, forme):
    """Taille d'une cellule sur l'objet, en mm : la distance médiane entre deux cellules côte à côte."""
    g = grille(np.asarray(P, np.float32), cellules, forme, np.nan)
    d = np.linalg.norm(g[:, 1:] - g[:, :-1], axis=-1)
    return float(np.nanmedian(d))


def raster_de(cas):
    return torch.load(S / "e102/refs" / f"{cas}__0.pt", weights_only=False)


def f1_une(pred, vrai, garder, tolerance):
    """Précision et rappel des frontières à une tolérance ronde, en pixels. Même définition que `donnees.evaluation.f1_frontieres`, avec un disque."""
    from donnees.evaluation import _transitions_4

    a, b = _transitions_4(pred, garder)[0], _transitions_4(vrai, garder)[0]
    if not b.any():
        return None
    if not a.any():
        return 0.0
    da, db = ndimage.distance_transform_edt(~a), ndimage.distance_transform_edt(~b)
    p, r = float((db[a] <= tolerance).mean()), float((da[b] <= tolerance).mean())
    return 2 * p * r / max(p + r, 1e-9)


def mesurer_un(tache):
    objet, dossiers, zone = tache
    from labo.reel.zones import cote

    R = {n: [] for n in dossiers}
    for f in sorted(next(iter(dossiers.values())).glob(f"{objet}/3d/{objet}_*_v8.npz")):
        vrai, d = verite_pixels(f.stem), raster_de(f.stem)
        P = d["P"].float().numpy()
        for n, dossier in dossiers.items():
            with np.load(dossier / objet / "3d" / f.name) as z:
                e, forme, cellules, (y0, x0) = z["e"].astype(np.int64) + 1, z["forme"], z["cellules"], (int(v) for v in z["origine"])
                fins = z["pixels"].astype(np.int64) if "pixels" in z.files else None
            h, w, q = (int(v) for v in forme)
            c = np.sort(cellules)
            ici = (cote(P) == (1 if zone == "controle" else -1)) if objet == "sneakers" else np.ones(len(P), bool)
            plein = lambda v, vide: grille(v, c, forme, vide).repeat(q, 0).repeat(q, 1)
            pred, dedans = plein(e[np.argsort(cellules)], 0) if fins is None else fins, plein(ici, False)
            v = np.zeros_like(pred)
            m = vrai[y0:y0 + h * q, x0:x0 + w * q]
            v[: m.shape[0], : m.shape[1]] = m
            garder = (v > 0) & (v != 255) & (pred > 0) & dedans
            mm = pas_mm(P, c, forme) / q
            if garder.sum() > 500:
                r = [f1_une(pred, v, garder, max(t / mm, 1.0)) for t in TOLERANCES_MM]
                if r[0] is not None:
                    R[n].append(r)
    return objet, {n: (np.mean(x, 0).tolist() if x else None) for n, x in R.items()}


def dossier_de(x):
    d, _, e = x.partition(":")
    return S / "cartes" / d / e


def mesurer(a):
    dossiers = {x: dossier_de(x) for x in a.cartes}
    assert a.zone != "controle" or a.raison and a.objets == ["sneakers"], "la zone de contrôle de sneakers se lit seule, et avec une raison"
    with ProcessPoolExecutor(a.fils) as ex:
        T = dict(ex.map(mesurer_un, [(o, dossiers, a.zone) for o in a.objets]))
    if a.zone == "controle":
        from labo.reel.zones import inscrire

        for n in dossiers:
            inscrire(f"{n} (F-score à 1 mm)", "sneakers", a.raison, {"principale": {"ari": T["sneakers"][n][1]}})
    for n in dossiers:
        print(f"\n{n}\n{'mm':>14s}" + "".join(f"{t:8.1f}" for t in TOLERANCES_MM))
        for o in a.objets:
            if T[o][n]:
                print(f"{o:>14s}" + "".join(f"{x:8.3f}" for x in T[o][n]))
        print(f"{'moyenne':>14s}" + "".join(f"{x:8.3f}" for x in np.mean([T[o][n] for o in a.objets if T[o][n]], 0)), flush=True)
    if a.json:
        a.json.write_text(json.dumps(T, indent=1), encoding="utf-8")


# ------------------------------------------------------------------------------------------------ reprendre les bords


def distances(g, K, dedans):
    """[K, h, w] : distance de chaque cellule à chaque groupe, en cellules. 0 dans le groupe."""
    return np.stack([ndimage.distance_transform_edt(~((g == k) & dedans)) if ((g == k) & dedans).any() else np.full(g.shape, 1e6) for k in range(K)])


def unaires(avis, sur, e, K):
    """Log-cote moyenne [N, K] de chaque cellule avec les cellules sûres de chaque groupe : biais - |z - moyenne|² - variance. Exact sans écrêtage, et sans comparer les paires. `connus` [K] : les groupes assez vus dans cette vue."""
    total, connus = 0.0, torch.zeros(K).index_add_(0, torch.as_tensor(e), torch.as_tensor(sur, dtype=torch.float32)) >= 10
    for poids, z, biais in avis:
        u = torch.zeros(len(z), K)
        u[torch.arange(len(z)), torch.as_tensor(e)] = torch.as_tensor(sur, dtype=torch.float32)
        n = u.sum(0).clamp_min(1)
        mu = u.T @ z / n[:, None]
        var = u.T @ (z**2).sum(1) / n - (mu**2).sum(1)
        s = biais - torch.cdist(z, mu) ** 2 - var
        total = total + poids * s.clamp(-20, 6)
    return torch.where(connus, total, INCONNU), connus


def flouter(x, s, r):
    """Gaussienne d'écart-type `s` cellules, coupée à `r`, sur une carte [C, h, w] nulle dehors."""
    g = torch.exp(-0.5 * (torch.arange(-r, r + 1, dtype=torch.float32, device=x.device) / s) ** 2)
    g = g / g.sum()
    x = torch.nn.functional.conv2d(x[:, None], g.view(1, 1, 1, -1), padding=(0, r))
    return torch.nn.functional.conv2d(x, g.view(1, 1, -1, 1), padding=(r, 0))[:, 0]


def unaires_locales(avis, sur, e, D, dedans, mm, dev="cpu"):
    """Comme `unaires`, mais la moyenne et la variance d'un groupe se prennent près de la cellule jugée (gaussienne de `LOCAL_MM`). Un groupe à deux aspects, deux usures ou deux finitions, a une moyenne qui n'est ni l'un ni l'autre, et le bord partait.
    `D` [K, h, w] : distance de chaque cellule à chaque groupe, en mm. Là où un groupe n'a pas de voisinage, sa moyenne entière parle seule."""
    K, (h, w), s = len(D), dedans.shape, LOCAL_MM / mm
    r = max(1, int(np.ceil(2.5 * s)))
    total, connus = unaires(avis, sur, e, K)
    e, sur, lieu = torch.as_tensor(e), torch.as_tensor(sur, dtype=torch.float32), np.full((h, w), -1)
    lieu[dedans] = np.arange(len(e))
    sommes = [torch.cat([z, (z**2).sum(1, keepdim=True), torch.ones(len(z), 1)], 1).to(dev) for _, z, _ in avis]  # d'où viennent moyenne et variance
    for k in np.flatnonzero(connus.numpy()):
        pres = dedans & (D[k] <= 1.5 * r * mm)  # tout ce que la gaussienne peut toucher, coins compris
        y0, x0 = (max(int(v.min()) - r, 0) for v in np.nonzero(pres))
        y1, x1 = (int(v.max()) + r + 1 for v in np.nonzero(pres))
        ici = lieu[y0:y1, x0:x1]
        dans, juges = (torch.as_tensor(x, device=dev) for x in (ici >= 0, pres[y0:y1, x0:x1]))
        i, j = torch.as_tensor(ici[ici >= 0], device=dev), torch.as_tensor(ici[pres[y0:y1, x0:x1]], device=dev)
        tous = (sur * (e == k)).to(dev)
        somme = torch.zeros(len(j), device=dev)
        for (poids, _, biais), v in zip(avis, sommes):
            G = torch.zeros(v.shape[1], *ici.shape, device=dev)
            G[:, dans] = (v[i] * tous[i, None]).T
            m = flouter(G, s, r)[:, juges] + RAPPEL * (v * tous[:, None]).sum(0)[:, None] / tous.sum()
            m = m / m[-1]
            var = (m[-2] - (m[:-2] ** 2).sum(0)).clamp_min(0)
            somme += poids * (biais - ((v[j, :-2].T - m[:-2]) ** 2).sum(0) - var).clamp(-20, 6)
        total[j.cpu(), k] = somme.cpu()
    return total, connus


def fusionner(V, i, portee=PORTEE_MM):
    """Moyenne, sur toutes les vues, des avis de chaque cellule de la vue `i` proche d'une frontière. Les groupes ont les mêmes numéros partout : leurs cotes se moyennent, même celles de réseaux qui décrivent chaque vue à leur façon."""
    v = V[i]
    bande = np.flatnonzero((v["D"][:, v["dedans"]] <= portee).sum(0) > 1)
    U = v["U"].clone()
    if not len(bande):
        return U
    w = torch.as_tensor(v["F"][bande], dtype=torch.float32)[:, None] * v["connus"]
    somme, total = w * U[bande], w.clone()
    for j, a in enumerate(V):
        if j == i:
            continue
        d, k = a["arbre"].query(v["P"][bande], distance_upper_bound=1.5 * max(a["mm"], v["mm"]))
        ok = np.flatnonzero(d < np.inf)
        ok = ok[(v["N"][bande[ok]] * a["N"][k[ok]]).sum(1) > 0.7]
        w = torch.as_tensor(a["F"][k[ok]], dtype=torch.float32)[:, None] * a["connus"]
        somme[ok] += w * a["U"][k[ok]]
        total[ok] += w
    U[bande] = torch.where(total > 0, somme / total.clamp_min(1e-9), INCONNU)
    return U


def champ_moyen(U, permis, guide, dedans, poids=POIDS_CRF):
    """Champ moyen d'un modèle de Potts sur la grille [h, w] : deux cellules proches et de même aspect préfèrent la même matière. `U` [K, h, w], `guide` [C, h, w]."""
    U = torch.where(permis, U, U.new_tensor(-1e4))
    Q, r = U.softmax(0) * dedans, VOISINS_CRF
    pas = [(dy, dx) for dy in range(-r, r + 1) for dx in range(-r, r + 1) if (dy or dx) and dy * dy + dx * dx <= r * r]
    decaler = lambda x, dy, dx: torch.roll(x, (dy, dx), (-2, -1))
    G = [torch.exp(-((guide - decaler(guide, *p)) ** 2).mean(0) / (2 * SIGMA_PHOTO**2) - (p[0] ** 2 + p[1] ** 2) / (2 * SIGMA_LIEU**2)) * dedans * decaler(dedans, *p) for p in pas]
    norme = sum(G).clamp_min(1e-6)
    for _ in range(TOURS_CRF):
        M = sum(g * decaler(Q, *p) for g, p in zip(G, pas)) / norme
        Q = (U + poids * M).softmax(0) * dedans
    return Q


def guide_de(photos, cas, forme, lampes=2):
    """Aspect de chaque cellule [C, h, w] dans [0, 1] : l'image de base et quelques photos sous une lampe."""
    h, w, q = (int(v) for v in forme)
    ims = [photos / f"{cas}__0_{n}.png" for n in ("base", *(f"l{j}" for j in range(lampes)))]
    x = np.concatenate([np.asarray(Image.open(f).convert("RGB"), np.float32) / 255 for f in ims], -1)[: h * q, : w * q]
    return torch.from_numpy(x.reshape(h, q, w, q, -1).mean((1, 3))).permute(2, 0, 1)


def coeurs(profondeur, e, K):
    """Les cellules qui décrivent sûrement leur groupe : à plus de `SUR_MM` de tout autre. Un groupe plus étroit que deux fois `SUR_MM` n'en a aucune : ce sont alors ses cellules les plus intérieures.

    Sans cela (critique du 2026-12-30), un jonc, une bague ou un passepoil bien trouvé recevait la cote inconnue et la reprise l'effaçait de toutes les vues."""
    sur = profondeur > SUR_MM
    n, tous = np.bincount(e[sur], minlength=K), np.bincount(e, minlength=K)
    for k in np.flatnonzero((n < 10) & (tous >= 10)):
        i = np.flatnonzero(e == k)
        p = np.where(np.isfinite(profondeur[i]), profondeur[i], 0)
        sur[i[p >= min(p.max() / 2, np.partition(p, -10)[-10])]] = True
    return sur


def preparer_vue(e, forme, cellules, mm, avis, K=None, locale=False, dev="cpu"):
    """Distances aux groupes et cotes de chaque cellule avec eux. `locale` : un groupe se décrit près de la cellule, pas par sa moyenne entière."""
    K = K or int(e.max()) + 1
    g, dedans = grille(e.astype(np.int64), cellules, forme, 0), grille(np.ones(len(e), bool), cellules, forme, False)
    D = distances(g, K, dedans) * mm
    autre = np.min(np.where(np.arange(K)[:, None, None] == g[None], np.inf, D), 0)  # distance à la matière différente la plus proche
    sur = coeurs(autre[dedans], e, K)
    U, connus = unaires_locales(avis, sur, e, D, dedans, mm, dev) if locale else unaires(avis, sur, e, K)
    return {"e": e, "D": D, "dedans": dedans, "U": U, "connus": connus, "mm": mm}


def decider(v, U, guide=None, portee=PORTEE_MM, dev="cpu"):
    """Nouvelle étiquette de chaque cellule. Sans `guide`, la cote décide seule."""
    dedans = torch.as_tensor(v["dedans"])
    permis = torch.as_tensor(v["D"] <= portee)
    if guide is None:
        return torch.where(permis[:, dedans].T, U, torch.tensor(-1e4)).argmax(1).numpy()
    carte = torch.zeros(len(permis), *dedans.shape)
    carte[:, dedans] = U.T.float()
    vus = permis.flatten(1).any(1).nonzero()[:, 0]  # un groupe permis nulle part dans cette vue ne compte pas
    return vus[champ_moyen(carte[vus].to(dev), permis[vus].to(dev), guide.to(dev), dedans.float().to(dev)).argmax(0).cpu()[dedans]].numpy()


def reprendre_vue(e, forme, cellules, mm, avis, guide=None):
    v = preparer_vue(e, forme, cellules, mm, avis)
    return decider(v, v["U"], guide)


def revoter(source, but, V, E):
    """La carte 3D rendue suit les vues reprises : chaque noeud de la surface prend la matière que ses vues lui donnent, pesées par leur face. Un noeud qu'aucune ne voit garde la sienne."""
    with np.load(source) as z:
        s = {k: z[k] for k in z.files}
    P, N = s["points"].astype(np.float32), s["normales"].astype(np.float32)
    voix = np.zeros((len(P), 1 + max(int(e.max()) for e in E)), np.float32)
    for v, e in zip(V, E):
        d, i = v["arbre"].query(P, distance_upper_bound=1.5 * v["mm"])
        ok = np.flatnonzero(d < np.inf)
        ok = ok[(N[ok] * v["N"][i[ok]]).sum(1) > 0.7]
        np.add.at(voix, (ok, e[i[ok]].astype(int)), v["F"][i[ok]])
    l = s["matiere"].astype(np.int64)
    s["matiere"] = np.where(voix.max(1) > 0, voix.argmax(1), l).astype(s["matiere"].dtype)
    np.savez_compressed(but / Path(source).name, **s)


def reprendre_un(tache):
    from scipy.spatial import cKDTree

    from labo.bords import avis_cellules
    from labo.reel.avis import noter

    objet, source, sortie, avis, methode, photos, portee, notee, locale, dev = tache
    torch.set_num_threads(2)
    but, V, R = sortie / objet / "3d", [], []
    but.mkdir(parents=True, exist_ok=True)
    fichiers = sorted((source / objet / "3d").glob(f"{objet}_*_v8.npz"))
    for f in fichiers:
        with np.load(f) as z:
            R.append({k: z[k] for k in z.files})
    K = max(int(r["e"].max()) for r in R) + 1
    for f, r in zip(fichiers, R):
        c, d = r["cellules"].astype(np.int64), raster_de(f.stem)
        assert (np.diff(c) > 0).all(), f.name
        P = d["P"].float().numpy()
        v = preparer_vue(r["e"].astype(np.int64), r["forme"], c, pas_mm(P, c, r["forme"]), [(p * k, x, b) for a, k in avis for p, x, b in avis_cellules(a, f.stem)], K, locale, dev)
        V.append(v | {"P": P, "N": d["N"].float().numpy(), "F": d["x"][110].float().clamp(0.05, 1).numpy() ** 2, "arbre": cKDTree(P)})
    for i, (f, r, v) in enumerate(zip(fichiers, R, V)):
        U = fusionner(V, i, portee) if "vues" in methode else v["U"]
        t = decider(v, U, guide_de(photos, f.stem, r["forme"]) if "crf" in methode else None, portee, dev)
        r["e"] = t.astype(np.uint8)
        r["tous"] = r["e"][None]
        np.savez_compressed(but / f.name, **r)
    revoter(source / objet / "3d" / f"{objet}_surface.npz", but, V, [r["e"] for r in R])
    if not notee:
        return objet, float("nan"), float("nan")
    if objet in ("sneakers", "plate"):
        from labo.reel import zones

        n = zones.noter(objet, but, "reglage" if objet == "sneakers" else "tout")["principale"]
        note = (n["ari"] if objet == "sneakers" else 1 - n["detachee"], n["groupes"])
    else:
        note = noter(objet, but.parent)
    (but.parent / "note.txt").write_text(f"{note[0]} {note[1]}")
    avant = (source / objet / "note.txt").read_text().split()
    return objet, float(avant[0]), float(note[0])


def reprendre(a):
    source = dossier_de(a.carte)
    with ProcessPoolExecutor(a.fils, mp_context=torch.multiprocessing.get_context("spawn") if a.dev != "cpu" else None) as ex:
        for o, avant, apres in ex.map(reprendre_un, [(o, source, S / "cartes" / a.sortie / source.name, a.avis, a.methode, a.photos, a.portee, not a.sans_note, a.locale, a.dev) for o in a.objets]):
            print(f"{o:14s} {avant:.3f} -> {apres:.3f}", flush=True)


def principal():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    s = p.add_subparsers(required=True)
    m, r = s.add_parser("mesurer"), s.add_parser("reprendre")
    m.add_argument("cartes", nargs="+")
    m.add_argument("--json", type=Path)
    m.add_argument("--zone", choices=("reglage", "controle"), default="reglage", help="de `sneakers`")
    m.add_argument("--raison", help="obligatoire pour la zone de contrôle : la lecture s'inscrit au registre")
    m.set_defaults(faire=mesurer)
    r.add_argument("carte")
    r.add_argument("sortie")
    r.add_argument("--avis", nargs="+", required=True, type=lambda x: (x.rsplit(":", 1)[0], float(x.rsplit(":", 1)[1])), help="descriptions par cellule d'une tête (`labo.tete_lampes decrire`) ou d'un réseau (`labo.exporter_z`), et leur poids dans la chaîne")
    r.add_argument("--methode", choices=("groupes", "crf", "vues", "vues+crf"), default="vues+crf", help="`crf` : colle la frontière aux contours de la photo. `vues` : les avis de toutes les vues se moyennent d'abord")
    r.add_argument("--portee", type=float, default=PORTEE_MM, help="de combien une frontière peut bouger au plus, en mm")
    r.add_argument("--sans_note", action="store_true")
    r.add_argument("--locale", action="store_true", help="un groupe se décrit près de la cellule jugée (gaussienne de 4 mm), pas par sa moyenne entière")
    r.add_argument("--dev", default="cpu", help="où se calculent les moyennes locales et le champ moyen : `cuda` fait le même calcul bien plus vite")
    r.add_argument("--photos", type=Path, default=S / "photos2")
    r.set_defaults(faire=reprendre)
    for x in (m, r):
        x.add_argument("--objets", type=lambda t: [o for y in t.split(",") for o in (DEV2 if y == "dev2" else (y,))], default=[*"moka_pot minotaur buddha Shoe Moulage sneakers plate".split(), *DEV2])
        x.add_argument("--fils", type=int, default=5)
    a = p.parse_args()
    a.faire(a)


if __name__ == "__main__":
    assert GRIS
    principal()
