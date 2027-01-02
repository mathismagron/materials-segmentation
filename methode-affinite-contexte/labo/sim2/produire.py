"""Fabrique des scènes en série : l'usine sur les cœurs, la lumière et les mesures sur le GPU.

python -m labo.sim2.produire <sortie> --graines 0-999 [--refs 4] [--loi v2] [--part_tour 0.5] [--coeurs 14] [--spp 128,96] [--brut 20]
Écrit `<sortie>/rasters/<n>_<ref>.pt`, au format que lit `labo.apprendre`, `<sortie>/recettes.jsonl` (une ligne par scène, assez pour la refaire) et, pour les `--brut` premières scènes,
`<sortie>/brut/<n>.npz` : les mesures avant tout descripteur (`stockage.py`). Numéros : 90000 à 99999 servent au contrôle, avec des modèles 3D à part.
"""

import argparse
import functools
import json
import os
import random
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from multiprocessing import get_context
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import torch


def fait_le_tour(n, part):
    """Vrai pour une part `part` des scènes, choisies par leur seul numéro."""
    return random.Random(f"part tour {n}").random() < part


PART_TORCH = 0.4  # part de la carte que torch peut garder : deux files ont chacune leur cache, qui montait à 35 Go. Au plafond, il le vide lui-même
REMEDE = "strate"  # contre le grain (E085) : tirages mieux répartis, gratuit. `strate+debruit` filtre aussi l'indirect, mais double le temps et la mémoire en production


ANGLE = 60.0  # avec `--appareils`, les canaux d'avant et les photos ne lisent que les lampes à moins de cet angle de la caméra (`labo.jetons.proches`). Les jetons les lisent toutes


def _ouvrier(entree, sortie, racine, part_tour=0.0, loi="v1"):
    import traceback

    torch.set_num_threads(1)
    from labo.sim2.texverse import INTERDIT
    from labo.sim2.usine import Ressources, fabriquer

    res = {}
    while (x := entree.get()) is not None:
        n, famille, jumeau = x
        t = time.time()
        c = 90000 <= n < 100000  # une graine plus haute apprend : sans cette borne, elle prenait les modèles 3D du contrôle (E249)
        try:
            res[c] = res.get(c) or Ressources(racine, controle=c)
            desc, geo = fabriquer(n, res[c], famille, jumeau, fait_le_tour(n, part_tour), loi)
            assert not INTERDIT.search(f"{desc['source']} {desc['licence']}"), "modèle interdit"  # la marque de `sneakers`, passée deux fois entre les filtres (VULCAN.md)
            sortie.put((n, desc, geo, time.time() - t))
        except Exception:
            sortie.put((n, None, traceback.format_exc()[-700:], time.time() - t))


def exemple(sc, desc, prise, ref, vues, spp, graine, remede=REMEDE):
    """Une lecture au format des scènes tracées (`labo.trace.extraire.exemple`), et le lot de mesures."""
    r = lire(sc, prise, ref, vues, spp, graine, remede)
    return None if r is None else mettre_en_forme(r, desc, ref)


def lire(sc, prise, ref, vues, spp, graine, remede=REMEDE):
    """La lumière : ce que rend `mesurer`, ou rien si l'objet est trop petit dans cette vue."""
    from labo.sim2.mesurer import mesurer

    r = mesurer(sc, ref, vues, spp, prise, graine=graine, remede=remede)
    return None if r is None or len(r[0].grille) < 1500 else r


def mettre_en_forme(r, desc, ref):
    """Les descripteurs d'une lecture. Du torch seul : peut tourner pendant que la carte trace la lecture suivante."""
    from affinite_contexte.modele import rasteriser
    from labo.mesures2 import RETENUES, mesures2
    from labo.trace.extraire import compacter

    lot, e, face, place = r
    deja, tout = {}, lot
    if desc.get("jetons"):
        from labo.jetons import jetons, proches

        lot = proches(tout, ANGLE)
        if hasattr(tout, "e_px"):
            lot.e_px = tout.e_px
    q = rasteriser(lot, garder=deja)
    carte = torch.full(q.masque.shape, -1, dtype=torch.long, device="cuda")
    carte[lot.grille // lot.W, lot.grille % lot.W] = torch.arange(len(lot.grille), device="cuda")
    o = carte[q.masque > 0]
    d = {**compacter(q), "plus": mesures2(lot, RETENUES, deja=deja)[o].T.half().cpu(), "plus_noms": RETENUES, "e": e[o].to(torch.int8).cpu(), "P": lot.P[lot.rep][o].half().cpu(), "N": lot.Ng[lot.rep][o].half().cpu(), "ref": ref, "vues": len(lot.C), "source": desc["source"],
         "famille": desc["famille"], "K": len(desc["mats"]), "axes": lot.axes.cpu(), "origine": False, "fines": desc["famille"] == "petites_pieces"}
    if desc.get("jetons"):
        d["jet"], d["appareil"] = jetons(tout, deja["nc"], deja["retour"], graine=ref)[:, o].cpu(), desc.get("appareil", "")
    return d, lot, e


class Aval:
    """Les descripteurs et l'écriture dans un second fil, sur une file de la carte à part : ils occupent ses creux pendant le tracé."""

    def __init__(self, ecrivains, part=PART_TORCH, lampes=0, miroir=False):
        self.lampes, self.miroir = lampes, miroir
        self.fil, self.ecrivains = ThreadPoolExecutor(1), ecrivains
        self.file = torch.cuda.Stream()
        torch.cuda.set_per_process_memory_fraction(part)

    def __call__(self, r, desc, ref, dossier, nom, tasse, brut):
        return self.fil.submit(self._faire, r, desc, ref, dossier, nom, tasse, brut)

    def _faire(self, r, desc, ref, dossier, nom, tasse, brut):
        from labo.sim2.stockage import ecrire, tasser

        for essai in range(3):
            try:
                self.file.wait_stream(torch.cuda.default_stream())  # les mesures viennent de la file du fil principal
                with torch.cuda.stream(self.file):
                    d, lot, e = mettre_en_forme(r, desc, ref)
                    if brut:
                        ecrire(dossier / "brut" / f"{nom}.npz", lot, e, desc)
                    if self.lampes:
                        from labo.lampes import simulee

                        simulee(lot, e, dossier / "lampes" / f"{nom}.npz", self.lampes, int(nom.split("_")[0]), self.miroir)
                break
            except torch.cuda.OutOfMemoryError:
                if essai == 2:
                    raise
                torch.cuda.empty_cache()
                time.sleep(30 * (essai + 1))
        return self.ecrivains.submit(_deposer, d, dossier / "rasters" / f"{nom}.pt", tasser if tasse else None)


def finir(taches):
    """Attend la mise en forme puis l'écriture de chaque lecture. Une erreur ressort ici."""
    for t in taches:
        t.result().result()


def _deposer(d, chemin, tasser):
    """Écrit sous un autre nom puis renomme : un arrêt ne laisse pas de lecture à moitié écrite."""
    torch.save(tasser(d) if tasser else d, chemin.with_suffix(".tmp"))
    os.replace(chemin.with_suffix(".tmp"), chemin)


def empreinte_code():
    """Somme de tout ce qui décide d'une scène : le même code, les mêmes tables, la même banque."""
    import hashlib

    ici = Path(__file__).parent
    fichiers = [ici.parent / "mesures2.py"] + [ici / f"{x}.py" for x in ("banque", "chaussures", "debruit", "etats", "habillage", "matieres", "mesurees", "mesurer", "pieces", "mesuree_loi", "contenu", "erreurs", "signatures", "reliefs", "sombre", "stockage", "appareils", "textures", "tissus_axf", "traceur", "tuile", "usine")] + [ici / "chaussures.json", ici / "textures.json", ici / "tables_cycles.npz", ici / "matieres_mesurees.json", ici / "signatures_tuiles.json"]
    return hashlib.sha256(b"".join(f.read_bytes().replace(b"\r\n", b"\n") for f in fichiers)).hexdigest()[:12]


def choisir_refs(alea, V, n):
    return [0] + sorted(alea.sample(range(1, V), min(n, V) - 1))


def vues_du_tour(alea, desc, ref):
    """La référence et ses voisines, choisies comme pour une vraie capture (`lecture.choisir_vues`). Huit le plus souvent, parfois moins ou plus."""
    from affinite_contexte.lecture import choisir_vues

    scene = SimpleNamespace(C=np.array(desc["C"]), centre=np.zeros(3), poses=range(len(desc["C"])))
    return choisir_vues(scene, ref, 8 if alea.random() < 0.85 else alea.choice([4, 6, 12]))


def autre_appareil(desc, geo, n, sc, T):
    """La même scène sous un second appareil (`appareils.py`). Les masques se gardent si rien n'y change."""
    from labo.sim2.appareils import rearmer

    d = rearmer(desc, n)
    if desc.get("loi_erreurs") is not None:  # un autre appareil a ses propres défauts
        from labo.sim2.erreurs import abimer_prise

        d = abimer_prise(d, n + 1_000_000)
    s = T.Scene(d, geo)
    if d["cote"] == desc["cote"] and (d["support"] is None) == (desc["support"] is None):
        s.masques = sc.masques
    return d, s


def principal(a):
    from labo.sim2 import traceur as T
    from labo.sim2.contenu import rapprocher
    from labo.sim2.erreurs import abimer
    from labo.sim2.mesuree_loi import caler
    from labo.sim2.mesurer import prise_de
    from labo.sim2.usine import poses_reparties, recette

    (a.sortie / "rasters").mkdir(parents=True, exist_ok=True)
    (a.sortie / "brut").mkdir(exist_ok=True)
    (a.sortie / "lampes").mkdir(exist_ok=True)
    lo, hi = map(int, a.graines.split("-"))
    journal = a.sortie / "recettes.jsonl"
    faites = {json.loads(l)["n"] for l in journal.read_text().splitlines()} if journal.exists() else set()
    a_faire = [n for n in range(lo, hi + 1) if n not in faites]
    commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True).stdout.strip() + "+" + empreinte_code()
    ctx = get_context("spawn")
    entree, sortie = ctx.Queue(), ctx.Queue(a.coeurs + 4)
    for n in a_faire:
        entree.put((n, a.famille, None))
    for _ in range(a.coeurs):
        entree.put(None)
    ouvriers = [ctx.Process(target=_ouvrier, args=(entree, sortie, a.racine, a.part_tour, a.loi), daemon=True) for _ in range(a.coeurs)]
    [o.start() for o in ouvriers]
    spp, t0, gpu, cpu, bons = tuple(int(x) for x in a.spp.split(",")), time.time(), 0.0, 0.0, 0
    ecrivains, attendu = ThreadPoolExecutor(3), 0.0
    part = PART_TORCH
    if a.carte:  # la carte est partagée : moins de tuiles gardées, des paquets de rayons plus petits
        part = a.carte * 2**30 / torch.cuda.get_device_properties(0).total_memory
        T.Scene.gpu = T.SurGPU(a.carte * 2**30 / 8)
        T.tracer = functools.partial(T.tracer, voies=a.voies)
    aval, en_vol = Aval(ecrivains, part, a.lampes, a.miroir), []

    def noter(j, garde=1):
        """Une scène n'entre au journal qu'une fois ses fichiers écrits. La dernière reste en vol : la suivante se trace pendant sa mise en forme."""
        while len(en_vol) > garde:
            n, ligne, taches = en_vol.pop(0)
            try:
                finir(taches)
            except Exception as x:
                print("ECHEC aval", n, type(x).__name__, str(x)[:300], flush=True)
                ligne = {"n": n, "echec": type(x).__name__}
            j.write(json.dumps(ligne, ensure_ascii=False) + "\n")
            j.flush()

    with open(journal, "a", encoding="utf-8") as j:
        for i in range(len(a_faire)):
            t = time.time()
            n, desc, geo, dt = sortie.get()
            attendu += time.time() - t
            cpu += dt
            if desc is None:
                print("ECHEC", n, geo.strip().splitlines()[-1], flush=True)
                j.write(json.dumps({"n": n, "echec": geo.strip().splitlines()[-1]}) + "\n")
                continue
            if a.voisine:
                desc, geo = rapprocher(desc, geo, n)
            if a.mesuree:
                desc, geo = caler(desc, n, geo)
            if a.erreurs:
                desc, geo = abimer(desc, geo, n)
            t = time.time()
            for essai in range(3):  # la carte est parfois partagée : on retente, après une attente si sa mémoire est pleine
                taches, sc2, desc2 = [], None, {"appareil": None, "I0": []}
                try:
                    if a.appareils:
                        desc["jetons"] = True
                    sc = T.Scene(desc, geo)
                    prise = prise_de(desc, sc, geo)
                    alea, V, lus = random.Random(n), len(desc["C"]), []
                    tour = desc.get("tour", False)
                    for ref in poses_reparties(desc["C"], a.refs) if tour else choisir_refs(alea, V, a.refs):
                        if tour:
                            vues = vues_du_tour(alea, desc, ref)
                        else:  # toutes les vues, ou moins : le réseau doit savoir lire peu de photos
                            k = V if alea.random() < 0.8 else alea.choice([1, 2, 4, max(2, V // 2)])
                            autres = [v for v in range(V) if v != ref]
                            vues = [ref, *(autres if k >= V else sorted(alea.sample(autres, min(k - 1, len(autres)))))]
                        r = lire(sc, prise, ref, vues, spp, n, a.remede)
                        if r is None:
                            continue
                        lus.append(ref)
                        if len(taches) > 1:  # au plus deux lectures en attente, pour la mémoire
                            taches[-2].result()
                        taches.append(aval(r, desc, ref, a.sortie, f"{n:05d}_{ref}", a.tasser, bons < a.brut))
                        del r
                        if a.appareils > 1:
                            if not sc2:
                                desc2, sc2 = autre_appareil(desc, geo, n, sc, T)
                                prise2 = prise_de(desc2, sc2, geo)
                            r = lire(sc2, prise2, ref, vues, spp, n + 1, a.remede)
                            if r is not None:  # rangée comme une autre pose de la même scène : la perte compare alors les deux appareils
                                taches.append(aval(r, desc2, ref, a.sortie, f"{n:05d}_{ref + 100}", a.tasser, False))
                                lus.append(ref + 100)
                            r = None
                        if a.carte:  # une lecture à la fois : le pic de mémoire est divisé par deux
                            taches[-1].result()
                            torch.cuda.empty_cache()
                    sc = sc2 = None
                    erreur = None
                    break
                except Exception as x:
                    erreur, sc = (type(x).__name__, str(x)[:300]), None
                    try:
                        finir(taches)  # avant de retenter : deux écritures du même fichier se marcheraient dessus
                    except Exception:
                        pass
                    torch.cuda.empty_cache()
                    T.dr.flush_malloc_cache()
                    pleine = "out of memory" in erreur[1].lower()
                    if a.carte:
                        print("reprise", n, essai, *erreur, flush=True)
                    if essai and not pleine:  # une autre erreur de la carte est parfois passagère : une seule reprise
                        break
                    time.sleep(30 * (essai + 1) if pleine and not a.carte else 2)  # carte plafonnée : la scène est trop grosse, attendre n'y change rien
            if erreur:
                print("ECHEC gpu", n, *erreur, flush=True)
                j.write(json.dumps({"n": n, "echec": erreur[0]}) + "\n")
                continue
            gpu += time.time() - t
            bons += 1
            en_vol.append((n, {"n": n, **recette(desc, commit), "remede": a.remede, **({"mesuree": True} if a.mesuree else {}), **({"voisine": desc["loi_voisine"]} if a.voisine else {}), **({"erreurs": {k: desc["prise"]["erreurs"].get(k) for k in ("gain_pose", "ombrage", "commun_mm")}, "reflets": desc["loi_erreurs"]} if a.erreurs else {}), "source": desc["source"], "licence": desc["licence"], "K": len(desc["mats"]), "vues": V, "pas": round(desc["pas"], 3), "refs": lus,
                               "mats": [{c: m.get(c) for c in ("nom", "sorte", "substance", "tuileA", "tuileB", "finitions", *(("ampA", "rebond", "reflet_mesure") if a.mesuree else ()), *(("coteA", "cl1", "te1") if a.voisine else ()))} for m in desc["mats"]], "couleurs": desc["couleurs"], "leds": len(desc["I0"]), **({"appareil": desc2["appareil"], "leds2": len(desc2["I0"])} if a.appareils > 1 else {})},
                           taches))
            noter(j)
            if a.carte:
                T.dr.flush_malloc_cache()
            if bons % 20 == 0 or i + 1 == len(a_faire):
                T.dr.flush_malloc_cache()
                reserve = torch.cuda.memory_reserved() / 2**30
                torch.cuda.empty_cache()  # la carte se partage : on rend ce que torch garde en cache
                e = time.time() - t0
                print(f"{bons} scènes en {e:.0f} s, {3600 * bons / e:.0f} par heure | GPU {gpu / bons:.2f} s, usine {cpu / (i + 1):.1f} s de cœur, GPU à attendre {100 * attendu / e:.0f} %"
                      f" | torch {reserve:.1f} Go puis {torch.cuda.memory_reserved() / 2**30:.1f}", flush=True)
        noter(j, 0)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("sortie", type=Path)
    p.add_argument("--graines", default="0-19")
    p.add_argument("--famille")
    p.add_argument("--racine", default="~/s")
    p.add_argument("--refs", type=int, default=4)
    p.add_argument("--coeurs", type=int, default=14)
    p.add_argument("--spp", default="64,48")
    p.add_argument("--brut", type=int, default=0)
    p.add_argument("--miroir", action="store_true", help="ces photos comptent deux lampes au miroir, dont une sombre (E209)")
    p.add_argument("--lampes", type=int, default=0, help="E112 : garde aussi la photo de base et autant de photos sous une seule lampe de chaque lecture (`labo.lampes`)")
    p.add_argument("--appareils", type=int, default=0, help="1 : ajoute les jetons de lampes (E232). 2 : chaque lecture est refaite sous un second appareil (`appareils.py`, E231), sous le numéro de pose + 100")
    p.add_argument("--part_tour", type=float, default=0.0, help="part des scènes dont les caméras font le tour : les poses de référence s'y répartissent, chacune aidée de ses voisines")
    p.add_argument("--loi", default="v2", help="v1 : la loi d'E083, refaite à l'identique. v2 : vraies pièces, métaux corrigés, états et lueur. v2-etats-metaux-lueur : sans eux. sombre : matières très sombres (`sombre.py`). v3+mesurees, v3-proches+mesurees : de vraies matières (`mesurees.py`). v3+tissus, v3+tissus_simules : lots d'essai")
    p.add_argument("--mesuree", action="store_true", help="E260 : force du relief et effacement par la couleur calés sur de vraies matières (`mesuree_loi.py`). Mêmes scènes, même hasard")
    p.add_argument("--voisine", action="store_true", help="E265 : matières voisines et couleurs qui varient dans une matière (`contenu.py`). Mêmes scènes, même hasard")
    p.add_argument("--erreurs", action="store_true", help="E279 : gains par pose, éclairement lent, lampes décalées ensemble, normales du maillage déformé, et reflets qui varient lentement (`erreurs.py`). Mêmes scènes, même hasard")
    p.add_argument("--carte", type=float, default=0.0, help="Gio que torch peut garder, quand la carte est partagée. 0 : comme en production")
    p.add_argument("--voies", type=int, default=6_000_000, help="rayons par paquet avec `--carte`")
    p.add_argument("--tasser", action="store_true", help="compresse les lectures (`stockage.lire_lecture`), pour les lots d'entraînement")
    p.add_argument("--remede", default=REMEDE, help="contre le grain, voir `mesurer.mesurer`. Vide : aucun")
    principal(p.parse_args())
