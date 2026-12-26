"""E043 : retirer les mesures annoncées éclairées alors que le point est à l'ombre. Rien ne dépend du nombre ni de la place des LED."""

import hashlib
from dataclasses import replace
from pathlib import Path

import torch

import affinite_contexte.descripteurs as descripteurs
from affinite_contexte.descripteurs import depuis_cache, eclairement, luminance
from affinite_contexte.modele import Rasters, cote_a_cote, rasteriser

OMBRE = 0.5  # part de la lumière attendue sous laquelle un point annoncé éclairé est tenu pour ombré


@torch.no_grad()
def sans_ombres(lot, seuil=OMBRE, bloc=40_000):
    """Le même lot, où les mesures trop sombres pour un point éclairé ne sont plus annoncées éclairées. Rend aussi leur part."""
    Y = lambda c, v: torch.where((v == 0)[:, None, None], lot.Y[lot.rep[c]], lot.Ya[c, (v - 1).clamp_min(0)] if lot.Ya.shape[1] else 0.0)
    ok0 = torch.cat([lot.ok[lot.rep][:, None], lot.oka], 1)
    ci, vi = torch.nonzero(ok0.any(-1), as_tuple=True)
    ok, oka, faites, retirees = lot.ok, lot.oka.clone(), 0, 0
    ombre_ref = torch.zeros(len(lot.grille), lot.ok.shape[1], dtype=torch.bool, device=lot.P.device)
    for d in range(0, len(ci), bloc):
        c, v = ci[d:d + bloc], vi[d:d + bloc]
        r = lot.rep[c]
        l, e = eclairement(lot.P[r], lot.Lp[v], lot.La[v], lot.mu, lot.I0)
        nl = (l * lot.Ng[r][:, None]).sum(-1)
        vu = ok0[c, v] & (nl > 0.05)
        a = luminance(Y(c, v)) / (e * nl.clamp_min(0.05))
        rho = torch.where(vu & (nl > 0.2), a, torch.nan).nanmedian(1).values
        m = vu & (a < seuil * rho[:, None])  # faux partout où la médiane manque
        q = v > 0
        oka[c[q], v[q] - 1] &= ~m[q]
        ombre_ref[c[~q]] = m[~q]
        faites, retirees = faites + int(vu.sum()), retirees + int(m.sum())
    return replace(lot, ok=ok & ~ombre_ref[lot.cellule], oka=oka), retirees / max(faites, 1)


def raster_propre(chemins, vues, dossier):
    """Raster corrigé d'un cas, ou de deux objets côte à côte. Toujours relu du disque, pour que les arrondis ne dépendent pas du passage."""
    cle = hashlib.sha256(Path(descripteurs.__file__).read_bytes().replace(b"\r", b"") + Path(__file__).read_bytes().replace(b"\r", b"")).hexdigest()[:8]
    f = Path(dossier) / f"propre_{cle}" / ("+".join(c.stem for c in chemins) + f"__v{vues}.pt")
    if not f.exists():
        lots = [sans_ombres(depuis_cache(c, vues))[0] for c in chemins]
        r, objet = cote_a_cote(lots) if len(lots) > 1 else (rasteriser(lots[0]), None)
        f.parent.mkdir(parents=True, exist_ok=True)
        torch.save({"x": r.x[:, r.masque > 0].half(), "relief": r.relief[:, r.masque_px > 0].half(), "q": r.q, "masque": r.masque.bool(),
                    "masque_px": r.masque_px.bool(), "objet": objet}, f)
    d = torch.load(f, weights_only=False)
    x = torch.zeros(d["x"].shape[0], *d["masque"].shape)
    x[:, d["masque"]] = d["x"].float()
    rel = torch.zeros(d["relief"].shape[0], *d["masque_px"].shape)
    rel[:, d["masque_px"]] = d["relief"].float()
    return Rasters(x, rel, d["masque"].float(), d["masque_px"].float(), d["q"]), d["objet"]
