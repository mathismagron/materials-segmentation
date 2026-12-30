"""Proposition d'annotation d'un objet entièrement décrit par des fichiers. Lancement : `python -m donnees.proposition_dessin obj_13_mushroom`.

Deux annotateurs dessinent les pièces séparément. Là où leurs dessins s'accordent, on garde le cœur de chaque pièce. Les limites se calent ensuite
sur les ruptures de couleur (`contours.py`), puis au milieu de la transition vue sur les photos (`frontieres.py`). Aucun réseau. Quelle pièce est
faite de quelle matière est décidé dans la légende, avec les raisons.

Un objet a un dossier `dessins/<jeu>/<objet>/` dans ce paquet. Celui d'un objet de preuve, à ne pas publier, reste sous
`MATERIALS_SEG_DATA/<jeu>/preuves/<objet>/`, où il est cherché ensuite :

    legende.json    materiaux, zones (avec leurs `pieces`), variantes, paires, et les réglages ci-dessous
    dessins.json    {"A": {pose: formes}, "B": {pose: formes}, "final": {pose: formes}}
    fiche.md        la fiche, avec des `@CLE@` remplacées par les chiffres mesurés

Réglages de `legende.json` :

- `pieces` : largeur de la bande laissée libre le long des bords de chaque pièce dessinée, en mm
- `noms` : pour chaque annotateur, sa pièce vers la nôtre. Une pièce absente ne compte pas
- `couleurs` : pièces qu'un dessin suit mal et que la couleur sépare. `{"dans": ["chapeau"], "trait": "rouge_vert", "seuil": 0.4,
  "haut": "tissu_rouge", "bas": "pastilles", "ilot": 2.0}`
- `vue` : photos où lire la couleur. `eclairee` par défaut, pour un objet mat à plis. `mediane` pour un objet brillant
- `portee`, `lissage` : déplacement le plus grand d'une limite et rayon de son lissage, en mm. `scan` : vrai si le maillage est un vrai scan, dont le
  relief fin aide à placer les limites
- `lisses` : couples de pièces dont la limite se lisse largement, `[["pied", "dessous", 3.0]]` (rayon en mm) : même matière, ou creux que le
  maillage bouche, donc rien sur quoi se caler
- `bandes` : zones de doute le long d'une limite, `[["fourrure", ["peluche", "nez"], 0.7, "lisiere"]]` : tout ce qui est à moins de 0,7 mm de la
  limite entre la fourrure et ces pièces, des deux côtés, va à la pièce `lisiere`. Là où de longs poils recouvrent un tissu ras, aucune photo ne dit
  où l'un finit
- `retouches` : corrections à la main, dans l'ordre, `{"pose": 3, "contour": [...], "vers": "...", "depuis": ["..."], "raison": "..."}`, ou
  `"ligne"` et `"largeur"` au lieu de `contour`. Avec `"apres": true`, elles passent après le recalage des limites, qui n'y touche plus
"""

import argparse
import json
from importlib.resources import files

import numpy as np
from scipy.spatial import cKDTree

from . import cellules, commun, contours, dessiner, frontieres, photometrie, proposition

NOM, TIER = "claude", "d8"
TRAITS = ("clarte", "rouge_vert", "bleu_vert")
MIETTE = 12.0  # mm2, plus petite tache jamais vue qui compte
VU = 0.3  # poids des photos à partir duquel la couleur d'une cellule compte


def dossier_objet(jeu, objet):
    ici = files("donnees").joinpath("dessins", jeu, objet)
    return ici if ici.joinpath("legende.json").is_file() else commun.racine() / jeu / "preuves" / objet


def lire(jeu, objet):
    base = dossier_objet(jeu, objet)
    legende, dessins = (json.loads(base.joinpath(n).read_text(encoding="utf-8")) for n in ("legende.json", "dessins.json"))
    return legende, dessins, base.joinpath("fiche.md").read_text(encoding="utf-8")


def couleur(surface, vue="eclairee"):
    """Couleur de chaque cellule sur les photos, gardée dans le cache tant que rien ne change."""
    from . import geometrie, photos

    obj = geometrie.charger(surface.obj.jeu, surface.obj.nom, surface.obj.tier)
    photos.verifier_cache(obj)
    marque = f"{vue}_{len(surface)}_{commun.empreinte(p for k in range(obj.n_poses) for p in obj.fichiers_images(k))}"
    fichier = surface.dossier / "couleur.npz"
    if fichier.exists():
        with np.load(fichier) as z:
            if str(z["marque"]) == marque:
                return z["couleur"], z["poids"]
    rvb, poids = frontieres.couleurs(surface, surface.position, surface.normale, np.arange(len(surface)), vue=vue)
    commun.remplacer(fichier, lambda f: np.savez(f, couleur=rvb, poids=poids, marque=marque))
    return rvb, poids


def traits(surface, rvb, poids, rayon):
    """Clarté et teinte (logarithmes) de chaque cellule, moyennées dans `rayon` pour effacer les fibres. NaN sans photo."""
    log = np.log(np.maximum(rvb, 0) + 0.01)
    brut = np.where((poids > VU)[:, None], np.stack([log.mean(1), log[:, 0] - log[:, 1], log[:, 2] - log[:, 1]], 1), np.nan)
    i, ok = photometrie.voisinage(surface, rayon, 40, 0.2)
    ok &= np.isfinite(brut[:, 0])[i]
    moyenne = (np.nan_to_num(brut)[i] * ok[..., None]).sum(1) / np.maximum(ok.sum(1), 1)[:, None]
    return np.where((ok.sum(1) > 0)[:, None], moyenne, np.nan).astype(np.float32)


def appliquer(surface, piece, retouches, numero):
    """Corrections à la main, dans l'ordre, sur une copie. Rend aussi les cellules changées."""
    piece, touchees = piece.copy(), np.zeros(len(piece), bool)
    for r in retouches:
        k = r["pose"]
        forme = {"zone": "x", "points": r["contour"]} if "contour" in r else {"zone": "x", "ligne": r["ligne"], "largeur": r["largeur"]}
        masque = contours.carte(surface.obj.masque(k)[surface.zone(k)], [forme], ["x"])
        ids, v, u = surface.visibles(k)
        ids = ids[masque[v, u] > 0]
        if r.get("depuis"):
            ids = ids[np.isin(piece[ids], [numero[x] for x in r["depuis"]])]
        piece[ids] = numero[r["vers"]]
        touchees[ids] = True
    return piece, touchees


def lisser_limite(surface, piece, a, b, rayon, voisines=60):
    """Limite entre les pièces `a` et `b` seulement : chaque cellule prend celle des deux qui domine dans `rayon`."""
    piece, ici = piece.copy(), np.flatnonzero(np.isin(piece, (a, b)))
    # Un tirage régulier suffit : un disque de 3 mm contient des centaines de cellules.
    sources = ici[:: max(int(np.pi * rayon**2 / surface.taille**2 / voisines), 1)]
    d, i = cKDTree(surface.position[sources]).query(surface.position[ici], k=voisines, distance_upper_bound=rayon, workers=-1)
    ok = np.isfinite(d)
    i[~ok] = 0
    part = ((piece[sources][i] == a) & ok).sum(1) / np.maximum(ok.sum(1), 1)
    piece[ici] = np.where(ok.any(1), np.where(part > 0.5, a, b), piece[ici])
    return piece


def bande(surface, liens, piece, une, autres, demi_largeur):
    """Cellules de `une` et des `autres` à moins de `demi_largeur` de leur limite commune, le long de la surface."""
    a, b = liens
    dehors = np.isin(piece, autres)
    contact = ((piece[a] == une) & dehors[b]) | ((piece[b] == une) & dehors[a])
    bord = np.zeros(len(surface), bool)
    bord[a[contact]] = bord[b[contact]] = True
    return (contours.distance(surface, liens, bord, demi_largeur)[0] <= demi_largeur) & ((piece == une) | dehors)


def reunir(votes, final):
    """Avis commun des dessins. Le dessin `final`, fait après avoir regardé leurs désaccords, l'emporte là où il parle."""
    commun_ = contours.unanimes(votes, minimum=1)
    return np.where(final > 0, final, commun_).astype(np.uint8)


def decouper(surface, legende, dessins):
    """Pièce de chaque cellule avant le recalage fin, mesures de couleur et avis des annotateurs."""
    pieces = legende["pieces"]
    noms = list(pieces)
    numero = {n: i + 1 for i, n in enumerate(noms)}
    votes = {}
    for auteur, dessin in dessins.items():
        vers = legende.get("noms", {}).get(auteur)
        if vers is not None:  # une pièce que l'on n'a pas gardée efface ce qu'elle recouvre
            dessin = {k: [{**f, "zone": vers.get(f["zone"], "_rien")} for f in formes] for k, formes in dessin.items()}
        votes[auteur] = contours.poser(surface, dessin, [*noms, "_rien"])
        votes[auteur][votes[auteur] > len(noms)] = 0
    final = votes.pop("final", np.zeros(len(surface), np.uint8))
    poses = np.stack(list(votes.values()))
    rvb, poids = couleur(surface, legende.get("vue", "eclairee"))
    t = traits(surface, rvb, poids, legende.get("rayon", 0.5))
    liens = contours.voisines(surface)
    graines = contours.coeurs(surface, liens, reunir(poses, final), [0, *pieces.values()])
    piece = contours.ajuster(surface, liens, graines, np.column_stack([1.5 * t[:, 0], 3 * t[:, 1], 3 * t[:, 2], *(0.8 * surface.normale.T)])).astype(np.uint8)
    seuils = np.array([0.0, *(legende.get("ilots", {}).get(n, 3.0) for n in noms)])
    for r in legende.get("couleurs", []):
        ici = np.isin(piece, [numero[x] for x in r["dans"]])
        connue = np.isfinite(t[:, 0])
        haut = t[:, TRAITS.index(r["trait"])] > r["seuil"]
        piece[ici & connue] = np.where(haut[ici & connue], numero[r["haut"]], numero[r["bas"]])
        # Une cellule sans couleur sûre (bord d'une touffe) suit la plus proche qui en a une, au lieu de garder la pièce du dessin.
        sources, aveugles = np.flatnonzero(ici & connue), np.flatnonzero(ici & ~connue)
        if len(sources) and len(aveugles):
            piece[aveugles] = piece[sources[cKDTree(surface.position[sources]).query(surface.position[aveugles], workers=-1)[1]]]
    piece = lisser_ilots(surface, piece, seuils)
    piece, _ = appliquer(surface, piece, [r for r in legende.get("retouches", []) if not r.get("apres")], numero)
    return piece, numero, liens, (rvb, poids), {**votes, "final": final}


def lisser_ilots(surface, piece, seuils, rayon=1.5, voisines=40):
    """Une tache plus petite que le seuil de sa pièce rejoint la pièce la plus présente autour d'elle."""
    for _ in range(2):
        petite = proposition.ilots(surface, piece) < seuils[piece]
        ids = np.flatnonzero(petite)
        if not len(ids):
            break
        d, i = cKDTree(surface.position).query(surface.position[ids], k=voisines, distance_upper_bound=rayon, workers=-1)
        ok = np.isfinite(d)
        i[~ok] = 0
        ok &= (np.einsum("ijk,ik->ij", surface.normale[i], surface.normale[ids]) > 0) & ~petite[i]
        votes = np.stack([((piece[i] == g) & ok).sum(1) for g in range(len(seuils))])
        piece = piece.copy()
        piece[ids] = np.where(votes.max(0) > 0, votes.argmax(0), piece[ids])
    return piece


def chiffres(surface, zone, liste, rvb, poids, votes, vers, sures, cachee):
    """`P:zone` : part de la surface vue. `C:zone` : rouge et bleu pour un vert de 1. `NOTE` et `INCERTAIN` : parts de la surface vue. `CACHE` : part du
    maillage jamais vue (zone `cachee`). `ACCORD` : part où les deux annotateurs donnent la même matière, parmi ce qu'ils couvrent tous les deux."""
    valeurs, aire = {}, surface.aire
    vu = zone != cachee
    for z in liste:
        ici = zone == z["id"]
        valeurs[f"P:{z['nom']}"] = proposition.nombre(100 * aire[ici & vu].sum() / aire[vu].sum(), 1)
        ok = ici & (poids > VU)
        if ok.sum() > 50:
            m = np.median(rvb[ok], 0)
            valeurs[f"C:{z['nom']}"] = f"{proposition.nombre(m[0] / max(m[1], 1e-6))} et {proposition.nombre(m[2] / max(m[1], 1e-6))}"
    note = np.isin(zone, sures)
    valeurs["NOTE"] = proposition.nombre(100 * aire[note & vu].sum() / aire[vu].sum(), 1)
    valeurs["INCERTAIN"] = proposition.nombre(100 * aire[~note & vu].sum() / aire[vu].sum(), 1)
    valeurs["CACHE"] = proposition.nombre(100 * aire[~vu].sum() / aire.sum(), 0)
    deux = [v for n, v in votes.items() if n != "final"]
    if len(deux) == 2:
        a, b = (vers[v] for v in deux)
        tous = (deux[0] > 0) & (deux[1] > 0)
        valeurs["ACCORD"] = proposition.nombre(100 * aire[tous & (a == b)].sum() / aire[tous].sum(), 1)
        valeurs["COMMUN"] = proposition.nombre(100 * aire[tous & vu].sum() / aire[vu].sum(), 0)
    return valeurs


def generer(jeu, objet, ecrire=True):
    legende, dessins, fiche = lire(jeu, objet)
    surface = cellules.ouvrir(jeu, objet, TIER)
    piece, numero, liens, (rvb, poids), votes = decouper(surface, legende, dessins)
    cache = numero[legende["cache"]]  # la pièce de ce que les photos ne montrent pas
    vues = np.zeros(len(surface), bool)
    for k in range(surface.obj.n_poses):
        vues[surface.visibles(k)[0]] = True
        c = surface.carte(k)
        vues[c[c >= 0]] = True
    piece[((poids <= 0) | proposition.jamais_vues(surface, 0.8)) & ~vues] = cache
    seuils = np.zeros(len(numero) + 1)
    seuils[cache] = MIETTE  # un pli du maillage au milieu d'une pièce bien vue
    piece = lisser_ilots(surface, piece, seuils)
    avant = piece
    muettes = tuple(numero[n] for n in legende.get("muettes", [legende["cache"]]))
    grains, fine = frontieres.affiner(surface, piece, muettes=muettes, portee=legende.get("portee", 0.8), lissage=legende.get("lissage", 0.35),
                                      garder=surface.dossier / "couleurs_fines.npz", relief_fin=legende.get("scan", False),
                                      posees=legende.get("scan", False), vue=legende.get("vue", "eclairee"))
    fine = frontieres.nettoyer(grains, fine, 1.0)
    fine = np.where((fine == cache) & vues[grains.cellule], avant[grains.cellule], fine).astype(fine.dtype)  # ce qu'une photo montre garde sa pièce
    piece = frontieres.vers_cellules(surface, piece, grains, fine)
    for a, b, rayon in legende.get("lisses", []):
        lisse = lisser_limite(surface, piece, numero[a], numero[b], rayon)
        fine = np.where(lisse[grains.cellule] != piece[grains.cellule], lisse[grains.cellule], fine)
        dedans = np.isin(fine, (numero[a], numero[b]))
        fine[dedans] = np.where(np.isin(lisse[grains.cellule[dedans]], (numero[a], numero[b])), lisse[grains.cellule[dedans]], fine[dedans])
        piece = lisse
    for une, autres, demi, vers_piece in legende.get("bandes", []):
        ici = bande(surface, liens, piece, numero[une], [numero[x] for x in autres], demi)
        piece = np.where(ici, numero[vers_piece], piece).astype(piece.dtype)
        fine = np.where(ici[grains.cellule], numero[vers_piece], fine).astype(piece.dtype)
    dernieres = [r for r in legende.get("retouches", []) if r.get("apres")]
    piece, touchees = appliquer(surface, piece, dernieres, numero)
    fine = np.where(touchees[grains.cellule], piece[grains.cellule], fine)

    zones = [dict(z) for z in legende["zones"]]
    pieces_de = {z["nom"]: z.pop("pieces") for z in zones}
    numeros = proposition.numeroter(zones)
    vers = np.zeros(len(numero) + 1, np.uint8)
    for nom, morceaux in pieces_de.items():
        vers[[numero[m] for m in morceaux]] = numeros[nom]
    zone, faces = vers[piece], vers[frontieres.vers_faces(surface, piece, grains, fine)]
    sures = [z["id"] for z in zones if z["statut"] == "sur"]
    matieres = {m["nom"]: i + 1 for i, m in enumerate(legende["materiaux"])}
    matiere_de = np.zeros(256, np.int32)
    for z in zones:
        matiere_de[z["id"]] = matieres.get(z.get("matiere"), 100 + z["id"])
    valeurs = chiffres(surface, zone, zones, rvb, poids, votes, matiere_de[vers], sures, vers[cache])
    zones, fiche = proposition.remplir(zones, valeurs), proposition.remplir(fiche, valeurs)
    contenu = {
        "materiaux": legende["materiaux"], "annotateur": NOM, "date": legende["date"], "tier": TIER, "ignorer_dos": True, "zones": zones,
        "variantes": legende.get("variantes", []), "doutes": [f"{z['nom']} : {z['raison']}" for z in zones if z["statut"] == "incertain"],
        "methode": "pièces dessinées par deux annotateurs indépendants, limites calées sur la couleur vue par toutes les photos, voir fiche.md",
        "statut": "proposition à relire",
    }
    liste = proposition.remplir(proposition.paires(surface, zone, numeros, [
        (tuple(p["a"]), tuple(p["b"]), p["reponse"], p["confiance"], p["raison"]) for p in legende.get("paires", [])], NOM,
        ecart=3.0, dans_cadre=True), valeurs)
    resultat = {"zone": zone, "piece": piece, "votes": votes, "numero": numero, "valeurs": valeurs, "zones": zones}
    if ecrire:
        resultat["dossier"], resultat["changes"] = proposition.ecrire(jeu, objet, legende.get("nom", NOM), contenu, faces, liste, fiche,
                                                                       limites=(grains, vers[fine]))
    return resultat


def main():
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("objet")
    p.add_argument("--jeu", default="openillumination")
    p.add_argument("--essai", help="n'écrit pas la proposition, seulement la zone et la pièce de chaque cellule, dans <ESSAI>_zone.npy et <ESSAI>_piece.npy")
    a = p.parse_args()
    r = generer(a.jeu, a.objet, not a.essai)
    if a.essai:
        np.save(f"{a.essai}_zone.npy", r["zone"])
        np.save(f"{a.essai}_piece.npy", r["piece"])
    else:
        print(r["dossier"], "écrits :", r["changes"] or "rien, déjà à jour")
    for z in r["zones"]:
        print(f"{z['id']:3} {z['nom']:30} {z['statut']:10} {r['valeurs'][f'P:{z['nom']}']:>6} % de la surface vue")
    print({c: v for c, v in r["valeurs"].items() if ":" not in c})


if __name__ == "__main__":
    main()
