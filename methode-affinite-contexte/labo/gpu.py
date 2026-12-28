"""Lit et décide tous les cas d'un lot sur GPU. Aucune vérité n'est lue ici : les étiquettes se notent sur le PC (`labo.note`, `labo.noter_lot2`).

python -m labo.gpu <sortie> --caches <dossiers> --poids <fichier> --lecture seul|e045|cadres [--jeu 0] [--cas a,b] [--lot s|liste.txt] [--essais 8]
Écrit `<sortie>/<cas>.npz` : étiquette de chaque cellule, dans l'ordre du cache.
"""

import argparse
import hashlib
import json
import multiprocessing
import time
from collections import deque
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import torch

from affinite_contexte.garde import GARDE_VERITE, scene_fermee
from affinite_contexte.partition import SURDECOUPE, _arbre, appuis_min, nettoyer
from affinite_contexte.porte import COTE, raster_de

PAIRE = ("lambertian_d4_p00_v8", "specular_d4_p00_v8")
SEUL, GROS = {"entier": 1}, {"entier": 1, "gros": 1}


def decider(genre, niv, yx, masque, f, mini, decalages, niv2=None):
    """Région de chaque appui et groupe de chaque région, sur processeur. `niv2` : seconde lecture, on garde la plus petite log-cote de chaque paire."""
    torch.set_num_threads(1)
    from labo.epaisseur import par_epaisseur
    from labo.pyramide import deux_matrices, melanger

    lire = lambda v: {k: (torch.as_tensor(a), torch.as_tensor(b)) for k, (a, b) in v.items()}
    niv = lire(niv)
    if genre == "e045":
        e, g, _ = par_epaisseur(niv, yx, masque, f, mini, decalages)
        return e, g, None
    if genre == "mixte":  # E067 : les tuiles ne votent pour réunir deux régions que si l'une est mince, comme en E045
        tout = REGIONS["mixte"]
        e, g, _ = par_epaisseur(niv, yx, masque, f, mini, decalages, tout, tout, {"entier": 1, "appui": 1})
        return e, g, None
    r, u = {"seul": (SEUL, SEUL), "deux": (SEUL, GROS), "cadres": ({"entier": 1, "fin": 1},) * 2, "fin": ({"fin": 1},) * 2}[genre]
    S = [melanger(niv, x) for x in (r, u)]
    if niv2 is not None:
        niv2 = lire(niv2)
        S = [torch.minimum(s, melanger(niv2, x)) for s, x in zip(S, (r, u))]
    return deux_matrices(*S, mini, decalages, petits=True)


NIVEAUX = {"seul": ("entier",), "deux": ("entier", "gros"), "e045": ("entier", "gros", "tuiles")}
REGIONS = {"seul": SEUL, "deux": SEUL, "e045": {"entier": 1, "tuiles": 1}, "cadres": {"entier": 1, "fin": 1}, "fin": {"fin": 1}, "mixte": {"entier": 1, "fin": 1, "appui": 1}}
A_CADRES = ("cadres", "fin", "mixte")


@torch.no_grad()
def lire_cadres(res, cs, essais, debut=0, taille_max=COTE, aveugle=False):
    """Lecture d'un réseau à cadres. `cs` : cadres à pleine grille, le premier est la vue à noter. Rend le format de `labo.pyramide.lectures`."""
    from labo.apprendre import bloc, entier
    from labo.multi import aveugler, decouper, tourner_cadre
    from labo.pyramide import departs

    c0, dev = cs[0], cs[0].geo.device
    m = c0.r.masque > 0
    H, W = m.shape
    n, f = int(m.sum()), bloc(c0)
    cadres, places = [entier(c) for c in cs], []
    if f > 1:
        for y0 in departs(H):
            for x0 in departs(W):
                if int(m[y0:y0 + COTE, x0:x0 + COTE].sum()):
                    places.append((y0, x0))
                    cadres.append(decouper(c0, y0, x0))
    if aveugle:
        cadres = [aveugler(c) for c in cadres]
    y, x = torch.nonzero(m, as_tuple=True)
    # Chaque cellule se lit dans la tuile où elle est la plus loin du bord
    if places:
        P = torch.tensor(places, device=dev)
        marge = torch.minimum(torch.minimum(y[None] - P[:, :1], P[:, :1] + COTE - 1 - y[None]),
                              torch.minimum(x[None] - P[:, 1:], P[:, 1:] + COTE - 1 - x[None]))
        choix = marge.argmax(0)
    perms = [(0, 1, 2), (1, 2, 0), (2, 0, 1), (0, 2, 1), (2, 1, 0), (1, 0, 2)]
    gros, fins, biais = [], [], []
    for t in range(debut, debut + essais):
        k = (t * 3) % 8
        g = torch.Generator(dev).manual_seed(t)
        Q = torch.linalg.qr(torch.randn(3, 3, generator=g, device=dev))[0]
        tr = []
        for c in cadres:
            d = tourner_cadre(c, k, perms[t % 6], res.config.get("teinte", False))
            geo = d.geo.clone()
            geo[:3], geo[3:6] = torch.einsum("ij,jhw->ihw", Q, d.geo[:3]), torch.einsum("ij,jhw->ihw", Q, d.geo[3:6])
            d.geo = geo
            tr.append(d)
        with torch.autocast(dev.type, dtype=torch.bfloat16, enabled=dev.type == "cuda"):
            z = res(tr, [0] * len(tr))[0]
        z = z.float()

        def redresser(i):
            h, w = tr[i].r.masque.shape
            v = z[i][:, :h, :w]
            v = v.transpose(-1, -2) if k & 4 else v
            v = v.flip(-2) if k & 2 else v
            return v.flip(-1) if k & 1 else v

        v = redresser(0)
        gros.append(v[:, y // f, x // f].T)
        if places:
            s = torch.stack([redresser(len(cs) + i) for i in range(len(places))])
            fins.append(s[choix, :, y - P[choix, 0], x - P[choix, 1]])
        biais.append(float(res.biais))
    s = [("entier", None, torch.stack(gros), biais)]
    s.append(("fin", None, torch.stack(fins) if places else s[0][2], biais))
    return s


def empreinte(poids):
    """Nombre de pas et somme SHA-256 d'un fichier de poids : un réseau encore à l'entraînement se lit sans erreur."""
    lu = torch.load(poids, map_location="cpu", weights_only=False)
    return {"poids": str(poids), "pas": lu.get("pas"), "sha256": hashlib.sha256(Path(poids).read_bytes()).hexdigest()}


def charger(poids, dev):
    lu = torch.load(poids, map_location="cpu", weights_only=False)
    lu = lu["membres"][0] if "membres" in lu else lu
    if "globales" in lu["config"]:
        from labo.multi import depuis

        return depuis(poids, dev).eval()
    from affinite_contexte.entrainement import charger_reseau

    return charger_reseau(poids, dev)[0]


class ParCadre(torch.nn.Module):
    """Un réseau à cadres lu comme un `Reseau` ordinaire : un raster, une scène."""

    def __init__(self, res):
        super().__init__()
        self.res, self.biais = res, res.biais

    def forward(self, rs):
        from affinite_contexte.modele import I_NORMALE, I_POSITION
        from labo.multi import Cadre

        cs = []
        for r in rs:
            m = r.masque > 0
            p = r.x[I_POSITION:I_POSITION + 3]
            pas = 1.0 / max(1.0, float(m.sum()) ** 0.5)
            geo = torch.cat([p, r.x[I_NORMALE:I_NORMALE + 3], torch.full_like(p[:1], np.log(2.2 * pas) + 4.5) * m])
            cs.append(Cadre(r, geo))
        return self.res(cs)[:4]


def cadre_de_raster(r):
    """Cadre à pleine grille d'une seule vue, d'après les canaux de position et de normale du raster."""
    from affinite_contexte.modele import I_NORMALE, I_POSITION
    from labo.multi import Cadre, geo_de

    m = r.masque > 0
    P, N = r.x[I_POSITION:I_POSITION + 3][:, m].T, r.x[I_NORMALE:I_NORMALE + 3][:, m].T
    return Cadre(r, geo_de(r, P, N, P.mean(0), (P - P.mean(0)).norm(dim=1).quantile(0.9)))


def cas_de_s():
    from affinite_contexte.plan import BANC_POSES, POSES, REALISTES, cas

    l = [(o, 0) for o in REALISTES] + list(BANC_POSES) + [("moka_pot", p) for p in POSES] + [("sneakers", 0), ("lego", 0)]
    l += [(o, p) for o in ("s04_facettes", "s05_rock", "s06b_rugosite_variable") for p in POSES] + [("s02a_tache_3", 0)]
    l += [("rock", p) for p in (0, 24, 40, 60)]
    return list(dict.fromkeys(cas(o, p)[0] for o, p in l)) + list(PAIRE) + ["paire"]


def principal(a):
    from affinite_contexte.modele import I_TEINTE
    from labo import yeux
    from labo.face import charger as charger_faces

    if a.faces and yeux.est_yeux(a.faces):  # l'avis visuel entre par la même porte que le relief de face (E115)
        charger_faces = yeux.charger
    from labo.pyramide import appuis, aux_appuis, garder, lectures, par_niveau
    from labo.version import rattacher

    dev = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    sortie = Path(a.sortie)
    sortie.mkdir(parents=True, exist_ok=True)
    fichiers = [empreinte(p) for p in [*a.poids.split(","), *([a.appui] if a.appui else [])]]
    if a.pas_attendus:
        assert all(f["pas"] == a.pas_attendus for f in fichiers), fichiers
    reglage = {**({"sans_plus": True} if a.sans_plus else {}), "poids": fichiers, "lecture": a.lecture, "jeu": a.jeu, "essais": a.essais, "vues": a.vues, "refs": a.refs, "double": a.double, "blanc": a.blanc,
               "photos": str(a.vues_de or a.traces or a.caches), "decalages": a.decalages, **({"faces": str(a.faces)} if a.faces else {})}
    assert not a.faces or a.lecture in ("cadres", "fin") and (a.traces or a.vues_de and not a.refs), "relief de face : lecture à cadres, et une seule vue de référence pour des photos"
    f = sortie / "lecture.json"
    if f.exists():  # un dossier ne mélange jamais deux réglages : les sorties déjà là ne sont pas refaites
        assert json.loads(f.read_text()) == json.loads(json.dumps(reglage)), f"{sortie} vient d'un autre réglage"
    f.write_text(json.dumps(reglage))
    trouver = lambda n: next(Path(d) / f"{n}.npz" for d in a.caches if (Path(d) / f"{n}.npz").exists())
    if a.traces:  # scènes tracées de contrôle, lues à huit vues, avec leurs étiquettes
        noms = [f.stem for f in sorted(Path(a.traces).glob("9*_*.pt"))][:: a.pas]
    else:
        noms = a.cas.split(",") if a.cas else cas_de_s() if a.lot == "s" else \
            sorted({f.stem.rsplit("__", 1)[0] for f in Path(a.vues_de).glob("*__0.pt")}) if a.lot == "tout" else Path(a.lot).read_text().split()
    reseaux = [charger(p, dev) for p in a.poids.split(",")]  # plusieurs réseaux : leurs log-cotes se moyennent, niveau par niveau
    lit_plus = any(getattr(r, "plus", None) for r in reseaux) and not a.sans_plus
    appui = charger(a.appui, dev) if a.appui else None  # E067 : un réseau ordinaire, lu sur l'objet entier, qui vote à côté des réseaux à cadres
    assert (a.lecture == "mixte") == bool(appui)
    if a.lecture not in A_CADRES:
        reseaux = [ParCadre(r) if "globales" in getattr(r, "config", {}) else r for r in reseaux]
    t0, attente = time.time(), deque()
    with ProcessPoolExecutor(a.fils, mp_context=multiprocessing.get_context("spawn")) as ex, GARDE_VERITE:
        def recolter():
            nom, futur, ls, la, double, ia, n, m, objet, vrai, place = attente.popleft()
            e, groupes, propres = futur.result()
            r = rattacher(ls, la, n, e, REGIONS[a.lecture], double=double)
            tous = np.stack([nettoyer(g[r], m) for g in groupes]).astype(np.uint8)
            if propres is not None:
                place = {**place, "propres": np.stack([nettoyer(g[r], m) for g in propres]).astype(np.uint8)}
            place = {**place, "regions": r.astype(np.uint16), "reg_appuis": np.asarray(e).astype(np.uint16)}  # pour `labo.surface`
            i = a.decalages.index(0.5) if 0.5 in a.decalages else 0
            np.savez_compressed(sortie / f"{nom}.npz", e=tous[i], tous=tous, decalages=np.array(a.decalages),
                                objet=np.zeros(0) if objet is None else objet.cpu().numpy(), vrai=vrai, **place)
            if a.garder:
                garder(sortie / "lectures" / f"{nom}.pt", la, ia, n)

        for nom in noms:
            if (sortie / f"{nom}.npz").exists():
                continue
            assert not scene_fermee(nom), nom
            objet, vrai, cs, place = None, np.zeros(0), None, {}
            if a.traces:
                from labo.apprendre import cadres_de
                from labo.sim2.stockage import lire_lecture

                autres = [f for f in sorted(Path(a.traces).glob(f"{nom.split('_')[0]}_*.pt")) if f.stem != nom][: a.refs]
                fs = [Path(a.traces) / f"{nom}.pt", *autres]
                ds = charger_faces(fs, a.faces) if a.faces else [lire_lecture(f) for f in fs]  # tassées ou non
                if ds[0]["vues"] != 8:
                    continue
                cs = cadres_de(ds, dev, 20)
                r = cs[0].r
                vrai = cs[0].e[r.masque > 0].cpu().numpy().astype(np.int16)
            elif a.vues_de and nom != "paire":  # rasters de `labo.refs` : la vue à noter, puis les autres photos du cas
                from labo.apprendre import cadres_de, deplier

                fs = [Path(a.vues_de) / f"{nom}__{k}.pt" for k in range(a.refs + 1)]
                ds = charger_faces(fs, a.faces) if a.faces else [torch.load(f, weights_only=False) for f in fs]
                place = ds[0].get("place", {})
                for d in ds:
                    d["e"] = torch.full((len(d["P"]),), -1)
                cs = cadres_de(ds, dev) if a.lecture in A_CADRES else None
                r = cs[0].r if cs else deplier(ds[0], dev)
            else:
                chemins = [trouver(c) for c in (PAIRE if nom == "paire" else (nom,))]
                r, objet = raster_de(chemins, a.vues, a.rasters, dev)[:2]
            if a.blanc:  # couleur de la lumière sur les reflets, quand le blanc du jeu vient d'une surface mate (E066)
                for x in ([c.r.x for c in cs] if cs else [r.x]):
                    x[I_TEINTE:I_TEINTE + 3] -= torch.tensor(a.blanc, device=dev)[:, None, None] * x[I_TEINTE + 3]
            if lit_plus:
                assert a.lecture in A_CADRES and cs and cs[0].plus is not None, f"{nom} : le réseau lit les mesures en plus, absentes ici (voir --sans_plus)"
            elif cs:
                for c in cs:
                    c.plus = None
            m = (r.masque > 0).cpu().numpy()
            n, f = int(m.sum()), max(1, -(-max(m.shape) // COTE))
            ls = [x for res in reseaux for x in (lire_cadres(res, cs or [cadre_de_raster(r)], a.essais, a.jeu * 8) if a.lecture in A_CADRES
                                                 else lectures(res, r, a.jeu, NIVEAUX[a.lecture]))]
            if appui:
                ls += [("appui", *x[1:]) for x in lectures(appui, r, a.jeu, ("entier",))]
            ia = appuis(n)
            la = aux_appuis(ls, ia)
            alleger = lambda v: {k: (x.half().cpu().numpy().astype(np.float32), y.cpu().numpy().astype(np.float32)) for k, (x, y) in v.items()}
            double, niv2 = None, None
            if a.double:  # même matière seulement si le réseau le dit aussi sans connaître la forme
                l2 = [x for res in reseaux for x in lire_cadres(res, cs or [cadre_de_raster(r)], a.essais, a.jeu * 8, aveugle=True)]
                double = (l2, aux_appuis(l2, ia))
                if a.double == "aveugle":
                    ls, la, double = *double, None
                else:
                    niv2 = alleger(par_niveau(double[1], len(ia)))
            niv = alleger(par_niveau(la, len(ia)))
            attente.append((nom, ex.submit(decider, a.lecture, niv, np.argwhere(m)[ia], m, f, appuis_min(len(ia), n), a.decalages, niv2), ls, la, double, ia, n, m, objet, vrai, place))
            while len(attente) > 3 * a.fils or attente and attente[0][1].done():
                recolter()
        while attente:
            recolter()
    assert GARDE_VERITE.verite_open_count == 0
    print(len(noms), "cas en", round(time.time() - t0), "s", flush=True)
    if a.traces:
        resumer(sortie)


def resumer(dossier):
    """ARI des scènes tracées de contrôle, un homogène valant 1 s'il reste entier. Écart type de la moyenne entre scènes."""
    from donnees.evaluation import ari

    R = []
    for f in sorted(Path(dossier).glob("9*.npz")):
        with np.load(f) as z:
            v, tous, d = z["vrai"], z["tous"], z["decalages"]
        m = v >= 0
        K = len(np.unique(v[m]))
        R.append([K, *(float(ari(e[m], v[m])) if K > 1 else float(len(np.unique(e)) == 1) for e in tous), *(len(np.unique(e[m])) == K for e in tous)])
    R, n = np.array(R, float), len(d)
    for nom, m in (("tout", R[:, 0] > 0), ("plusieurs", R[:, 0] > 1), ("homogenes", R[:, 0] == 1)):
        print(f"  {nom:10s} {int(m.sum()):4d}", "ARI", R[m, 1:1 + n].mean(0).round(3), "K juste", R[m, 1 + n:].mean(0).round(2),
              "erreur type", (R[m, 1:1 + n].std(0) / max(1, m.sum()) ** 0.5).round(3), flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("sortie")
    p.add_argument("--caches", nargs="+", default=[])
    p.add_argument("--vues_de", help="dossier de rasters de `labo.refs`, au lieu de caches")
    p.add_argument("--traces", help="dossier de rasters tracés, au lieu de caches")
    p.add_argument("--faces", type=Path, help="dossier de `labo.face`, pour un réseau qui lit le relief de face (E101)")
    p.add_argument("--pas", type=int, default=1, help="une scène tracée sur `pas`")
    p.add_argument("--refs", type=int, default=0, help="autres vues de référence lues en plus")
    p.add_argument("--poids", required=True)
    p.add_argument("--lecture", default="seul")
    p.add_argument("--appui", help="poids du réseau ordinaire de la lecture `mixte`")
    p.add_argument("--double", default="", help="min : la plus petite log-cote de la lecture et d'une lecture sans la forme. aveugle : cette dernière seule")
    p.add_argument("--blanc", type=lambda x: [float(y) for y in x.split(",")], help="décalage de teinte des reflets, à retirer (E066)")
    p.add_argument("--pas_attendus", type=int, default=0, help="refuse un réseau qui n'a pas fini ce nombre de pas")
    p.add_argument("--jeu", type=int, default=0)
    p.add_argument("--cas")
    p.add_argument("--lot", default="s")
    p.add_argument("--essais", type=int, default=8)
    p.add_argument("--vues", type=int, default=8)
    p.add_argument("--fils", type=int, default=12)
    p.add_argument("--rasters", default="runs/rasters_gpu")
    p.add_argument("--garder", action="store_true")
    p.add_argument("--sans_plus", action="store_true", help="lit sans les mesures de `mesures2`, même si le réseau les a apprises")
    p.add_argument("--decalages", type=lambda x: [float(y) for y in x.split(",")], default=[0.0, 0.5, 1.0, 1.5])
    principal(p.parse_args())
