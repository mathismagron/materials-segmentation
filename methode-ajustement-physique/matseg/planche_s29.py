"""E068. Table complète et illustration sur le premier tirage dense."""
import csv
import json

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from scipy.optimize import linear_sum_assignment

from matseg.etape_c import MOKA_AXE, MOKA_CENTRE
from matseg.evaluer_s28 import score
from matseg.explorer_s28 import references
from matseg.mesures import racine
from matseg.partition_ouverte import appuis
from matseg.planche_s28 import colorer, projeter, ENCRE, GRIS
from matseg.stabilite_s29 import OBJETS, PARTAGES, SORTIE


def lire(f):
    return json.loads(f.read_text(encoding="utf-8"))


def marge(votes):
    """Plus faible écart entre les deux premiers taux, si au moins deux choix."""
    v = np.sort(np.asarray(votes), axis=1)
    if v.shape[1] > 1:
        return float(np.min((v[:, -1]-v[:, -2])/v.sum(1)))
    return None


def pieces(p, y, z):
    """Même appariement global que la note. Les deux régions ne sont pas réappariées."""
    ok = y >= 0
    classes, a = np.unique(y[ok], return_inverse=True)
    groupes, b = np.unique(z[ok], return_inverse=True)
    t = np.zeros((len(classes), len(groupes)))
    np.add.at(t, (a, b), 1)
    i, j = linear_sum_assignment(-t/(t.sum(1, keepdims=True)+t.sum(0)-t))
    plastique = groupes[j[classes[i] == 1]]
    haut = (p-MOKA_CENTRE) @ MOKA_AXE > 77
    gauche = p[:, 0] < -36
    bilan = {}
    for nom, region in (("bouton", haut & ~gauche), ("poignee", gauche & ~haut)):
        m = region & (y == 1)
        bilan[nom] = int(m.sum())
        bilan[nom+"_retrouves"] = int(np.isin(z[m], plastique).sum())
    return bilan


def appuis_laiton(y, nb):
    """Rejouer les indices de partition_ouverte.modes, sans calculer de nouveaux groupes."""
    appui = appuis(nb[0])[2]
    selection = y[appui]
    if len(selection) > 4000:
        selection = selection[np.random.default_rng(56).choice(len(selection), 4000, replace=False)]
    return dict(laiton=int((y == 2).sum()), laiton_appuis=int((appui & (y == 2)).sum()),
                laiton_a=int((appuis(nb[1])[1] & (y == 2)).sum()),
                laiton_b=int((appuis(nb[2])[1] & (y == 2)).sum()),
                laiton_modes=int((selection == 2).sum()),
                minimum_mode=max(4, int(np.ceil(.015*len(selection)))))


def regions(nom):
    d = SORTIE/nom
    p = np.load(racine()/"derived/mesures"/(nom+"_50000")/"points.npy")
    cle_ref = {"moka_pot_d8": "moka_laiton", "sneakers_d4": "sneakers",
               "rock_d8": "rock", "lego_d8": "lego"}[nom]
    y = references(nom, p, np.arange(len(p)))[cle_ref]
    with np.load(d/f"entrees_{PARTAGES[0]}.npz") as r:
        vu, expose, _ = appuis(r["comptes"][0])
        indices = r["ids"]
    comptes = {}
    if nom == "moka_pot_d8":
        for s in PARTAGES:
            with np.load(d/f"entrees_{s}.npz") as r:
                np.testing.assert_array_equal(indices, r["ids"])
                comptes[s] = r["comptes"]
    for cle in lire(d/"bilan.json")["notes"]:
        if cle.startswith("demi"):
            continue
        with np.load(d/f"{cle}.npz") as a:
            ids = a["ids"]
            j = np.searchsorted(indices, ids)
            np.testing.assert_array_equal(indices[j], ids)
            b = dict(objet=nom, tirage=cle, total=len(j), annotes=int((y[ids] >= 0).sum()),
                     vus=int(vu[j].sum()), exposes=int(expose[j].sum()))
            for zone, masque in (("exposes", expose[j]), ("autres", ~expose[j])):
                if (y[ids][masque] >= 0).sum() >= 2:
                    b["ari_"+zone] = score(y[ids][masque], a["e066"][masque])["ari"]
            if nom == "moka_pot_d8":
                b.update(pieces(p[ids], y[ids], a["e066"]))
                s = int(cle.split("_")[-1])
                b.update(appuis_laiton(y[ids], comptes[s][:, j]))
            yield b


def tableau():
    cellules, paires = [], []
    for nom in OBJETS:
        d = SORTIE/nom
        bilan = lire(d/"bilan.json")
        for cle, notes in bilan["notes"].items():
            info = lire(d/f"{cle}.json")
            for ref, mesures in notes.items():
                for m, r in mesures.items():
                    cellules.append(dict(objet=nom, tirage=cle, reference=ref, methode=m,
                                        choix_e065=info["choix"], fusion_e066=info["fusion"],
                                        marge_votes=marge(info["votes"]), **r))
        for cle, r in bilan["comparaison"].items():
            for m, mesures in r["mesures"].items():
                paires.append(dict(objet=nom, paire=cle, methode=m, n=r["n"], **mesures))
    zones = [ligne for nom in OBJETS for ligne in regions(nom)]
    for nom, lignes in (("cellules", cellules), ("accords", paires), ("regions", zones)):
        with (SORTIE/f"{nom}.csv").open("w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=dict.fromkeys(k for ligne in lignes for k in ligne))
            w.writeheader()
            w.writerows(lignes)


def dessiner():
    fig = plt.figure(figsize=(14, 8), facecolor="white")

    def texte(x, y, s, taille=11, gras=False, couleur=ENCRE, align="left"):
        fig.text(x, y, s, ha=align, va="center", color=couleur, fontsize=taille,
                 weight="bold" if gras else "normal")

    texte(.032, .947, "Même surface, trois partages des 84 prises de vue", 21, True)
    texte(.032, .894, "E066    /    Premier tirage à 20 000 points par objet. Seule la répartition des poses entre les deux moitiés change.", 12, couleur=GRIS)
    for ligne, (nom, ref, titre) in enumerate((
            ("moka_pot_d8", "moka_laiton", "Cafetière"),
            ("sneakers_d4", "sneakers", "Chaussure"))):
        haut = .819 - .356*ligne
        d = SORTIE/nom
        p = np.load(racine()/"derived/mesures"/(nom+"_50000")/"points.npy")
        labels = references(nom, p, np.arange(len(p)))[ref]
        notes = lire(d/"bilan.json")["notes"]
        for col, s in enumerate((*PARTAGES, None)):
            cle = f"20000_0_{s or PARTAGES[0]}"
            with np.load(d/f"{cle}.npz") as r:
                ids = r["ids"]
                y = labels[ids]
                z = y if s is None else r["e066"]
            centre = .149+.233*col
            ax = fig.add_axes([centre-.112, haut-.268, .224, .242])
            ax.axis("off")
            ax.set_aspect("equal")
            x, h, profondeur = projeter(p[ids], "moka" if not ligne else ref).T
            ordre = profondeur.argsort()
            intensite = .80+.20*(profondeur-profondeur.min())/np.ptp(profondeur)
            c = colorer(y, z)*intensite[:, None]
            ax.scatter(x[ordre], h[ordre], c=c[ordre], s=7, lw=0)
            if s is None:
                entete = "Annotation" + (" provisoire" if ligne else "")
                legende = f"{titre}   /   {len(np.unique(y[y >= 0]))} classes"
            else:
                mode = lire(d/f"{cle}.json")["choix"]
                entete = f"{s}   /   " + {"large": "division large", "local": "division locale",
                                           "e061": "modes E061"}[mode]
                a = notes[cle][ref]["e066"]
                legende = f"{a['k']} groupes     ARI  {a['ari']:.3f}".replace(".", ",")
            texte(centre, haut, entete, 12, True, align="center")
            texte(centre, haut-.285, legende, 11, couleur=GRIS, align="center")
    texte(.032, .088, "Les couleurs sont appariées après prédiction. Le gris indique les points sans avis. Les scores incluent les faces cachées annotées.", couleur=GRIS)
    texte(.032, .046, "La cafetière conserve deux groupes malgré un changement majeur de frontière. La chaussure sert à étudier la stabilité.", gras=True)
    fig.savefig(SORTIE/"comparaison.png", dpi=125)
    plt.close(fig)


if __name__ == "__main__":
    dessiner()
    tableau()
