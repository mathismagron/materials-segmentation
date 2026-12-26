"""A5 : apprend à fusionner les avis des poses, sur des scènes simulées seulement.

python -m labo.surface2_apprendre cache <rasters> <fichier> --poids n.pt[,n2.pt]     # les log-cotes par pose de paires tirées, une fois
python -m labo.surface2_apprendre apprendre <fichier> <sortie.pt> [--joint]        # quelques minutes
"""

import argparse
import time
from pathlib import Path

import numpy as np
import torch
import torch.nn.functional as F

from labo.gpu import charger
from labo.surface2 import BORNE, N_INFO, RASANT, Agregateur, Objet, joint, lire_vues, objets_de

PAIRES = 20_000


def tirer_paires(o, e, n=PAIRES, g=None):
    """Paires de points étiquetés vus ensemble par au moins une pose, moitié de même matière, chaque matière à égalité."""
    ok = torch.nonzero((e >= 0) & o.vu.any(1))[:, 0]
    compte = torch.bincount(e[ok])
    poids = 1 / compte[e[ok]].float()
    i = ok[torch.multinomial(poids, 3 * n, replacement=True, generator=g)]
    j = ok[torch.multinomial(poids, 3 * n, replacement=True, generator=g)]
    u = torch.rand(len(i), device=i.device, generator=g) < 0.5
    for k in range(len(compte)):  # la moitié des paires : le second point dans la matière du premier. L'autre moitié : hors d'elle
        for moitie, membres in ((u, ok[e[ok] == k]), (~u, ok[e[ok] != k])):
            ici = torch.nonzero(moitie & (e[i] == k))[:, 0]
            if len(ici) and len(membres):  # hors de la matière, chacune des autres à égalité
                j[ici] = membres[torch.multinomial(poids[torch.searchsorted(ok, membres)], len(ici), replacement=True, generator=g)]
    bon = (i != j) & (o.vu[i] & o.vu[j]).any(1)
    i, j = i[bon][:n], j[bon][:n]
    pese = 1 / (compte[e[i]].float() * compte[e[j]].float()).sqrt()
    return i, j, e[i] == e[j], pese / pese.mean()


def cache(a):
    dev = torch.device("cuda")
    reseaux = [charger(p, dev) for p in a.poids.split(",")]
    s, t0 = [], time.time()
    objets = objets_de(a.rasters, a.objets and a.objets.split(","))
    g = torch.Generator(dev).manual_seed(0)
    with torch.no_grad():
        for n, (nom, cas) in enumerate(objets.items()):
            if len(cas) < 4:
                continue
            brut = [torch.load(f, weights_only=False)["e"].long() for _, f in cas]
            o = Objet([c for c, _ in cas], [f for _, f in cas], dev, a.points)
            e = torch.as_tensor(np.array([int(brut[k][c]) for k, c in zip(o.pose, o.cel)]), device=dev)
            lire_vues(o, reseaux, a.essais, None)
            i, j, meme, pese = tirer_paires(o, e, g=g)
            geo = torch.stack([(o.geo[i, :3] - o.geo[j, :3]).norm(dim=1), (o.geo[i, 3:] * o.geo[j, 3:]).sum(1)], 1)
            sj = joint(o, reseaux, a.essais)[0][i, j]
            s.append({"nom": nom, "s": o.sv[:, i, j].T.cpu(), "i": i.to(torch.int32).cpu(), "j": j.to(torch.int32).cpu(), "infos": o.infos.half().cpu(),
                      "meme": meme.cpu(), "pese": pese.half().cpu(), "geo": geo.half().cpu(), "sj": sj.half().cpu()})
            if n % 25 == 0:
                print(n + 1, "/", len(objets), round(time.time() - t0), "s", flush=True)
            del o
    torch.save(s, a.fichier)
    print(len(s), "scènes en", round(time.time() - t0), "s", flush=True)


def ranger(s, dev):
    """Toutes les scènes bout à bout, complétées au plus grand nombre de poses."""
    K = max(x["s"].shape[1] for x in s)
    pad = lambda t, d=1: F.pad(t, (0, 0) * (t.dim() - 1 - d) + (0, K - t.shape[d]))
    debut = np.cumsum([0] + [len(x["infos"]) for x in s])
    d = {"s": torch.cat([pad(x["s"]) for x in s]), "infos": torch.cat([pad(x["infos"]) for x in s])}
    for c in ("i", "j"):
        d[c] = torch.cat([x[c].long() + int(n) for x, n in zip(s, debut)])
    for c in ("meme", "pese", "geo", "sj"):
        d[c] = torch.cat([x[c] for x in s])
    d = {k: v.to(dev) for k, v in d.items()}
    d["vu"] = d["infos"].float().abs().sum(-1) > 0  # [points, K]
    return d


def lot(d, k, g, oubli):
    i, j = d["i"][k], d["j"][k]
    vu = d["vu"][i] & d["vu"][j]
    if oubli:  # moins de poses qu'à la production, une fois sur deux : l'agrégateur doit en accepter un nombre quelconque
        garde = torch.rand(vu.shape, device=vu.device, generator=g) < 1 - 0.6 * (torch.rand(len(k), 1, device=vu.device, generator=g) < 0.5) * torch.rand(len(k), 1, device=vu.device, generator=g)
        vu = torch.where((vu & garde).any(1, keepdim=True), vu & garde, vu)
    s = d["s"][k].float() * vu
    ii, ij = d["infos"][i].float(), d["infos"][j].float()
    return s, vu, ii, ij, d["geo"][k].float(), d["sj"][k].float()


def perte(logit, meme, pese):
    pos, neg = pese * meme, pese * ~meme
    return 0.5 * ((F.softplus(-logit) * pos).sum() / pos.sum().clamp_min(1e-6) + (F.softplus(logit) * neg).sum() / neg.sum().clamp_min(1e-6))


def apprendre(a):
    dev = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    torch.manual_seed(a.graine)
    s = torch.load(a.fichier, weights_only=False)
    h = np.random.default_rng(0).permutation(len(s))
    n_val = max(1, len(s) // 20)
    d, v = ranger([s[i] for i in h[n_val:]], dev), ranger([s[i] for i in h[:n_val]], dev)
    m = Agregateur(joint=a.joint).to(dev)
    opt = torch.optim.AdamW(m.parameters(), a.lr, weight_decay=0.05)
    plan = torch.optim.lr_scheduler.OneCycleLR(opt, a.lr, total_steps=a.pas, pct_start=0.1)
    g = torch.Generator(dev).manual_seed(a.graine)

    @torch.no_grad()
    def juger():
        m.eval()
        sorties, temoin = [], []
        for k in torch.arange(len(v["i"]), device=dev).split(100_000):
            s_, vu, ii, ij, geo, sj = lot(v, k, g, False)
            sorties.append(m(s_, vu, ii, ij, geo, sj).clamp(-BORNE, BORNE))
            w = ii[..., 0].clamp(RASANT, 1) ** 2 * ij[..., 0].clamp(RASANT, 1) ** 2 * vu
            temoin.append((s_ * w).sum(1) / w.sum(1).clamp_min(1e-12))
        m.train()
        y, t = torch.cat(sorties), torch.cat(temoin)
        # Majorité fausse : plus de la moitié des poses disent le contraire de la vérité, au seuil zéro
        vu = v["vu"][v["i"]] & v["vu"][v["j"]]
        faux = (((v["s"].float() > 0) != v["meme"][:, None]) & vu).sum(1) > vu.sum(1) / 2
        juste = lambda x, q: float(((x > 0) == v["meme"])[q].float().mean())
        return (f"perte {float(perte(y, v['meme'], v['pese'])):.4f} (A1 {float(perte(t, v['meme'], v['pese'])):.4f}) | majorités fausses ({float(faux.float().mean()):.3f} des paires)"
                f" justes {juste(y, faux):.3f} (A1 {juste(t, faux):.3f}) | autres {juste(y, ~faux):.3f} (A1 {juste(t, ~faux):.3f})")

    t0 = time.time()
    for pas in range(a.pas):
        k = torch.randint(len(d["i"]), (a.taille,), device=dev, generator=g)
        s_, vu, ii, ij, geo, sj = lot(d, k, g, True)
        L = perte(m(s_, vu, ii, ij, geo, sj), d["meme"][k], d["pese"][k].float())
        opt.zero_grad()
        L.backward()
        opt.step()
        plan.step()
        if pas % max(1, a.pas // 6) == 0 or pas == a.pas - 1:
            print(pas, f"{float(L.detach()):.4f}", juger(), f"{time.time() - t0:.0f} s", flush=True)
    torch.save({"config": m.config, "poids": m.state_dict(), "scenes": len(s), "pas": a.pas}, a.sortie)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    q = p.add_subparsers(dest="quoi", required=True)
    c = q.add_parser("cache")
    c.add_argument("rasters", type=Path)
    c.add_argument("fichier", type=Path)
    c.add_argument("--poids", required=True)
    c.add_argument("--objets")
    c.add_argument("--essais", type=int, default=4)
    c.add_argument("--points", type=int, default=2000)
    c.set_defaults(f=cache)
    c = q.add_parser("apprendre")
    c.add_argument("fichier", type=Path)
    c.add_argument("sortie", type=Path)
    c.add_argument("--joint", action="store_true")
    c.add_argument("--pas", type=int, default=6000)
    c.add_argument("--taille", type=int, default=8192)
    c.add_argument("--lr", type=float, default=1e-3)
    c.add_argument("--graine", type=int, default=0)
    c.set_defaults(f=apprendre)
    a = p.parse_args()
    a.f(a)
