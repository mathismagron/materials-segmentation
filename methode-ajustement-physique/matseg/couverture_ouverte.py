"""E059. Contrôle apparié du reflet et recherche des centres sur les appuis proches."""
import argparse
import json
import math
from pathlib import Path

import numpy as np
import torch

from matseg.apprendre import charger
from matseg.materiaux_continus import profil
from matseg.mesures import racine
from matseg.partition_ouverte import lots_mesures, ouvrir, partition, unitaire

ARCHIVES = Path("runs/E056")
SORTIE = Path("runs/E059")
MOKA = "moka_pot_d8_50000"


def scenes():
    from matseg.banc_cluster import SCENES
    return [s+"_d8_6000" for s in SCENES if s != "s00_ensemble"]


def archive_banc(nom):
    p = ARCHIVES/"medium"/nom/"partition.npz"
    return p if p.exists() else SORTIE/"complement"/nom/"partition.npz"


def verifier_fichiers(fichiers):
    manquants = [str(p) for p in fichiers if not p.is_file()]
    if manquants:
        raise FileNotFoundError("Expérience incomplète, fichiers absents : " + ", ".join(manquants))


def retraits(nl, nv, nh, ok, generateur):
    """Deux masques de retrait. Même nombre par pose, sans toucher à la base diffuse."""
    valide = ok & (nl > .25) & (nv > .25)
    loin = valide & (nh < math.cos(math.radians(22)))
    proche = valide & (torch.rad2deg(nh.clamp(-1, 1).acos()) <= 5)
    milieu = valide & ~loin & ~proche
    nombre = proche.sum(-1, keepdim=True)
    permis = (loin.sum(-1, keepdim=True) >= 5) & (milieu.sum(-1, keepdim=True) >= nombre)
    ordre = torch.rand(nh.shape, generator=generateur).masked_fill(~milieu, 2.)
    rang = ordre.argsort(-1).argsort(-1)
    return permis & proche, permis & (rang < nombre)


@torch.no_grad()
def intervention(table, net, archive):
    """Réencoder uniquement les points qui ont des observations proches du miroir."""
    indices = np.flatnonzero(archive["comptes"][:, :3].sum(1) > 0)
    generateur = torch.Generator().manual_seed(59)
    changements, initiaux, sans_pic, temoins = [], [], [], []
    for m, nl, nv, nh, ok in lots_mesures(table, archive["ids"][indices]):
        pic, temoin = retraits(nl, nv, nh, ok, generateur)
        changements.append(pic.sum((1, 2)).numpy())
        for masque, cible in ((ok, initiaux), (ok & ~pic, sans_pic), (ok & ~temoin, temoins)):
            x, _ = profil(m, nl, nv, nh, masque)
            cible.append(net(x).numpy())
    z = np.concatenate(initiaux)
    np.testing.assert_allclose(z, archive["signatures"][indices], atol=1e-5, rtol=1e-5)
    return dict(indices=indices, retraits=np.concatenate(changements), initial=z,
                sans_pic=np.concatenate(sans_pic), temoin=np.concatenate(temoins))


def bilan_intervention(archive, essai):
    nb = archive["comptes"]
    proche = nb[:, :3].sum(1) > 0
    faible = archive["expose"] & ~proche
    groupes = {}
    for g in np.unique(archive["labels"]):
        masque = archive["labels"] == g
        groupes[int(g)] = [int((masque & m).sum()) for m in (proche, faible, ~archive["expose"])]
    # Ancre disjointe des points modifiés, définie sans utiliser les groupes prédits.
    centre = unitaire(archive["signatures"][faible].mean(0))
    actifs = essai["retraits"] > 0
    z = essai["initial"][actifs]
    bilan = dict(groupes=groupes, modifies=len(z), retraits=int(essai["retraits"].sum()))
    for cle in ("sans_pic", "temoin"):
        v = essai[cle][actifs]
        distance = 1 - (z*v).sum(1)
        gain = (v-z) @ centre
        bilan[cle] = dict(distance=float(distance.mean()), mediane=float(np.median(distance)),
                          gain=float(gain.mean()), rapproches=int((gain > 0).sum()))
    return bilan


def partitions(r, bandes=3):
    """Varier uniquement les points pouvant proposer un centre."""
    args = r["points"], r["normales"], r["signatures"], r["comptes"]
    base, _, expose = partition(*args)
    np.testing.assert_array_equal(base, r["labels"])
    np.testing.assert_array_equal(expose, r["expose"])
    proche = args[-1][:, :bandes].sum(1) > 0
    resultats = dict(base=base, proche=partition(*args, candidats=proche)[0])
    for graine in range(10):
        tirage = np.zeros_like(proche)
        tirage[np.random.default_rng(graine).choice(np.flatnonzero(expose), proche.sum(), replace=False)] = True
        resultats[f"tirage{graine}"] = partition(*args, candidats=tirage)[0]
    return dict(**resultats, ids=r["ids"], points=args[0], appuis=expose.sum(), proches=proche.sum())


def predire(sortie, poids, premiere=False):
    archives = {nom: archive_banc(nom) for nom in scenes()}
    archives["moka_6000"] = ARCHIVES/"medium"/MOKA/"partition.npz"
    archives["moka_20000"] = ARCHIVES/"medium-moka-20k"/MOKA/"partition.npz"
    verifier_fichiers(archives.values())
    net = None if premiere else charger(poids)
    sortie.mkdir(parents=True, exist_ok=False)
    for nom, fichier in archives.items():
        with np.load(fichier) as r:
            if len(r["ids"]) != (20000 if nom == "moka_20000" else 6000):
                raise ValueError(f"Tirage inattendu dans {fichier}")
            if not premiere and nom.startswith("s00_sphere_"):
                table = ouvrir(racine()/"derived/mesures/synthetic-cluster"/nom)
                essai = intervention(table, net, r)
                np.savez_compressed(sortie/f"ablation_{nom}.npz", **essai)
                print(nom, bilan_intervention(r, essai), flush=True)
            np.savez_compressed(sortie/f"{nom}.npz", **partitions(r, 1 if premiere else 3))
            print(nom, flush=True)


def noter(sortie, premiere=False):
    from matseg.etape_c import verite_moka
    from matseg.noter_ouverte import mesurer, reference_banc

    bilan = {}
    noms = scenes() + ["moka_6000", "moka_20000"]
    if not premiere:
        noms.extend("ablation_"+s for s in scenes() if s.startswith("s00_sphere_"))
    fichiers = [sortie/f"{nom}.npz" for nom in noms]
    verifier_fichiers(fichiers)
    for fichier in fichiers:
        nom = fichier.stem
        with np.load(fichier) as r:
            if nom.startswith("ablation_"):
                with np.load(archive_banc(nom.removeprefix("ablation_"))) as a:
                    bilan[nom] = bilan_intervention(a, r)
                continue
            if nom.startswith("moka_"):
                suffixe = "-moka-20k" if len(r["points"]) == 20000 else ""
                with np.load(ARCHIVES/f"medium{suffixe}-hybride"/MOKA/"partition.npz") as h:
                    for col in ("ids", "points"):
                        np.testing.assert_array_equal(h[col], r[col])
                    pics = h["labels"]
                y = verite_moka(r["points"], "labels_3")
                references = dict(labels_2=np.where(y == 2, -1, y), labels_3=y,
                                  geometrique=verite_moka(r["points"], "geometrique"))
            else:
                references = dict(banc=reference_banc(nom, r["ids"], r["points"]))
            for ref, y in references.items():
                scores = {k: mesurer(y, r[k]) for k in r.files if k in ("base", "proche") or k.startswith("tirage")}
                if ref != "banc":
                    scores["hybride"] = mesurer(y, pics)
                bilan[f"{nom}/{ref}"] = dict(appuis=int(r["appuis"]), proches=int(r["proches"]), **scores)
                print(nom, ref, *(f"{scores[k]['k']} / {scores[k]['miou']:.4f}" for k in ("base", "proche")))
    (sortie/"bilan.json").write_text(json.dumps(bilan, indent=2, allow_nan=False), encoding="utf-8")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("action", choices=["predire", "noter", "couleur"])
    ap.add_argument("--premiere", action="store_true", help="E059b, première bande seule (1,5°)")
    ap.add_argument("--sortie", type=Path)
    ap.add_argument("--poids", type=Path, default=Path("runs/E055/moyen-g55/meilleur.pt"))
    a = ap.parse_args()
    sortie = a.sortie or SORTIE/("premiere" if a.premiere else "partitions")
    torch.set_num_threads(2)
    if a.action == "predire":
        predire(sortie, a.poids, a.premiere)
    elif a.action == "couleur":
        from matseg.couleur_ouverte import controle
        torch.set_num_threads(6)
        controle(a.sortie or SORTIE/"couleur", charger(a.poids))
    else:
        noter(sortie, a.premiere)
