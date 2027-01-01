"""E114 : une tête visuelle qui lit plusieurs photos de la même vue, chacune sous une seule lampe, au lieu d'une seule image sans reflets.

    python -m labo.tete_lampes apprendre <sortie.pt> --simulees <liste.json de labo.lampes> --part 0.5 [--photos <DMS> --dumas <DuMaS> --part_dumas 0.2] [--pas 3000] [--images 5]
    python -m labo.tete_lampes decrire <photos de labo.lampes reel> <avis> --tete <tete.pt> [--lampes base+4|0-5|base|tout] [--cote 1024]
    python -m labo.tete_lampes anciennes <photos> <avis> --tete <tete de labo.tete_visuelle> [--lampes ...]      (E112) une tête à une image, lue sous chaque lampe

Le modèle visuel reste gelé, sauf avec `--affiner` (ses derniers blocs apprennent aussi, doucement). Chaque image passe seule, puis la tête réunit les images d'un jeton par leur moyenne et leur maximum : le nombre et l'ordre des lampes ne comptent pas.
Les photos ordinaires (DMS, DuMaS) servent d'exemples à une seule image : elles sont prises sous une lumière quelconque, comme nos photos à une lampe, et gardent la tête dans le monde réel.
Même formule que le réseau : log-cote = biais - |zi - zj|². Sortie au format de `labo.surface.second_avis`.
"""

import argparse
import io
import json
import math
import time
from pathlib import Path

import numpy as np
import torch
import torch.nn.functional as F
from PIL import Image
from scipy import ndimage
from torch import nn

from labo.tete_visuelle import JETONS, VOISINES, Tete, charger_modele, echantillon, jetons, paires_voulues, perte_image, varier, zones
from labo.visuel import GRIS, Neuf, nom_objet, permettre


class Contexte(nn.Module):
    """Chaque point consulte `ancres` points pris au hasard dans toute la vue. Parti de zéro : au départ, il ne change rien."""

    def __init__(self, d, tetes=8):
        super().__init__()
        self.tetes, self.nq, self.nm = tetes, nn.LayerNorm(d), nn.LayerNorm(d)
        self.q, self.kv, self.sortie = nn.Linear(d, d), nn.Linear(d, 2 * d), nn.Linear(d, d)
        self.mlp = nn.Sequential(nn.Linear(d, 2 * d), nn.GELU(), nn.Linear(2 * d, d))
        for m in (self.sortie, self.mlp[2]):
            nn.init.zeros_(m.weight), nn.init.zeros_(m.bias)

    def forward(self, x, i):
        """`x` [N, D], `i` [M] : les ancres."""
        n = self.nq(x)
        couper = lambda t: t.view(1, len(t), self.tetes, -1).transpose(1, 2)
        k, v = self.kv(n[i]).chunk(2, -1)
        y = F.scaled_dot_product_attention(couper(self.q(n)), couper(k), couper(v))
        x = x + self.sortie(y.transpose(1, 2).reshape(len(x), -1))
        return x + self.mlp(self.nm(x))


class TeteLampes(nn.Module):
    """`contexte` : nombre de couches où chaque point consulte le reste de l'objet (E123). Le zéro de la cote dépend alors aussi de la scène."""

    def __init__(self, dims, large=256, sortie=32, contexte=0, ancres=400):
        super().__init__()
        self.dims, self.ancres = list(dims), ancres
        self.projections = nn.ModuleList(nn.Linear(d, large) for d in self.dims)
        self.une = nn.Sequential(nn.GELU(), nn.Linear(len(self.dims) * large, large), nn.GELU())
        self.toutes = nn.Sequential(nn.Linear(2 * large, large), nn.GELU(), nn.Linear(large, sortie))
        self.role = nn.Parameter(torch.zeros(2, large))  # 0 : sous une lampe ou photo ordinaire, 1 : l'image de base
        self.biais = nn.Parameter(torch.tensor(2.0))
        self.contexte = nn.ModuleList(Contexte(large) for _ in range(contexte))
        if contexte:
            self.zero = nn.Linear(large, 1)
            nn.init.zeros_(self.zero.weight), nn.init.zeros_(self.zero.bias)

    def lire(self, couches, base):
        """Les lampes réunies [N, 2 large], avant la description."""
        h = self.une(torch.cat([p(F.layer_norm(c.float(), c.shape[-1:])) for p, c in zip(self.projections, couches)], -1)) + self.role[base.long()][:, None]
        return torch.cat([h.mean(0), h.amax(0)], -1)

    def forward(self, couches, base, tirage=None):
        """`couches` : un tableau [K, N, D] par couche. `base` [K] : vrai pour l'image de base. Rend z [N, 32]. Avec contexte, rend aussi le biais de cette scène."""
        h = self.lire(couches, base)
        if not self.contexte:
            return self.toutes(h)
        x = self.toutes[0](h)
        i = torch.randperm(len(x), device=x.device, generator=tirage)[: self.ancres]
        for c in self.contexte:
            x = c(x, i)
        return self.toutes[2](self.toutes[1](x)), self.biais + 3 * torch.tanh(self.zero(x[i].mean(0))[0])


# ------------------------------------------------------------------------------------------------ les données


LINEAIRE = np.where(np.arange(256) <= 0.04045 * 255, np.arange(256) / 255 / 12.92, ((np.arange(256) / 255 + 0.055) / 1.055) ** 2.4).astype(np.float32)
LUMINANCE = np.array([0.25, 0.6, 0.15], np.float32)


def teinter(vues, carte, rng, sauf=()):
    """Recoloration forte (E120) : chaque pièce d'un objet reçoit une teinte et une clarté au hasard, sans lien avec sa matière. Une même matière prend ainsi plusieurs couleurs, et deux matières la même.

    La trame et l'ombrage restent dans la luminance, et un reflet garde sa force et son blanc : c'est un indice de matière. `sauf` : les métaux, dont la teinte fait partie de la matière, gardent la leur.
    Une fois sur quatre, tout l'objet devient gris. Rend aussi le numéro de chaque plage de couleur, pour que la perte pèse les paires « même matière, autre couleur »."""
    pieces, n = np.zeros(carte.shape, np.int32), 0
    for m in np.unique(carte[carte > 0]):
        if m in sauf:
            continue
        c, k = ndimage.label(carte == m)
        pieces[c > 0], n = c[c > 0] + n, n + k
    if rng.random() < 0.5:  # un décor : des zones de couleur qui coupent les pièces sans suivre leurs bords
        decor = zones(*carte.shape, rng).astype(np.int32)
        libres = pieces > 0
        _, pieces = np.unique(np.where(libres, pieces * 16 + decor, 0), return_inverse=True)
        pieces = pieces.reshape(carte.shape) + (0 if (~libres).any() else 1)
        n = int(pieces.max())
    # une palette courte : deux pièces de matières différentes partagent souvent leur teinte
    palette = rng.dirichlet([1.2, 1.2, 1.2], int(rng.integers(1, 5))) * 3 * rng.uniform(0.15, 1.0, (1, 1)) if rng.random() < 0.75 else np.ones((1, 3))
    palette = np.clip(palette * np.exp(rng.normal(0, 0.5, (len(palette), 1))), 0.03, 2.0)
    lin = LINEAIRE[vues[0]] @ LUMINANCE
    cible = np.zeros((n + 1, 3), np.float32)
    moyennes = np.bincount(pieces.ravel(), lin.ravel(), n + 1) / np.maximum(np.bincount(pieces.ravel(), minlength=n + 1), 1)
    for k in range(1, n + 1):
        moyenne = float(moyennes[k])
        c = palette[int(rng.integers(len(palette)))]
        clarte = np.clip(np.exp(rng.normal(-0.9, 0.6)), 0.05, 0.85) if rng.random() < 0.6 else moyenne  # sinon la pièce garde sa clarté
        cible[k] = np.minimum(c / (c @ LUMINANCE) * clarte / max(moyenne, 0.02), 12.0)
    gain, sortie = cible[pieces], []
    for v in vues:
        l = LINEAIRE[v] @ LUMINANCE
        reflet = np.maximum(l - 1.03 * lin, 0)[..., None]  # la base est l'albédo : ce qui la dépasse sous une lampe est du reflet. Il s'ajoute, blanc, sans prendre la teinte ni la clarté de la pièce
        x = np.clip(np.minimum(l, 1.03 * lin)[..., None] * gain + reflet, 0, 1)
        y = np.round(255 * np.where(x <= 0.0031308, 12.92 * x, 1.055 * np.maximum(x, 1e-9) ** (1 / 2.4) - 0.055)).astype(np.uint8)
        sortie.append(np.where((pieces > 0)[..., None], y, v))
    return sortie, pieces


def effacer(vues, masque, clarte=0.35):
    """Les photos sous une lampe, chacune divisée par l'image de base, en gris (E127). Un décor et une couleur y disparaissent, sans qu'on ait à savoir où sont les pièces : restent l'ombrage, la trame et les reflets.

    `vues[0]` est la base, elle ne sort pas. Un reflet, ce qui dépasse la base, s'ajoute sans être divisé."""
    base = np.maximum(LINEAIRE[vues[0]] @ LUMINANCE, 1e-4)
    sortie = []
    for v in vues[1:]:
        l = LINEAIRE[v] @ LUMINANCE
        x = np.clip(clarte * np.minimum(l, 1.03 * base) / np.maximum(base, 0.01) + np.maximum(l - 1.03 * base, 0), 0, 1)
        y = np.round(255 * np.where(x <= 0.0031308, 12.92 * x, 1.055 * np.maximum(x, 1e-9) ** (1 / 2.4) - 0.055)).astype(np.uint8)
        sortie.append(np.where(masque[..., None], y[..., None], v).astype(np.uint8))
    return sortie


def relumer(v, k, rng):
    """`k` images de la même photo sous des lumières inventées (E136) : un dégradé dirigé, des ombres douces, parfois une ombre franche. La matière n'y change pas.

    Une photo ordinaire n'a qu'une image, une vue à plusieurs lampes en a cinq : sans cela, la tête reconnaît d'où vient l'exemple et n'applique pas aux secondes ce qu'elle apprend sur les premières."""
    lin, (h, w), sorties = LINEAIRE[v], v.shape[:2], []
    y, x = np.mgrid[:h, :w].astype(np.float32) / max(h, w)
    for _ in range(k):
        a = rng.uniform(0, 2 * math.pi)
        champ = rng.uniform(0.3, 1.6) * ((x - 0.5) * math.cos(a) + (y - 0.5) * math.sin(a))
        champ = champ + rng.uniform(0.1, 0.5) * np.asarray(Image.fromarray(rng.standard_normal((5, 5)).astype(np.float32)).resize((w, h), Image.BICUBIC))
        g = np.exp(champ + rng.normal(-0.1, 0.25))
        if rng.random() < 0.35:  # une ombre portée, sombre et à bord assez net
            b = np.asarray(Image.fromarray(rng.standard_normal((4, 4)).astype(np.float32)).resize((w, h), Image.BICUBIC))
            g = g * (1 - rng.uniform(0.7, 0.97) / (1 + np.exp(np.clip((rng.uniform(0.5, 1.2) - b) * 25, -30, 30))))
        z = np.clip(lin * g[..., None], 0, 1)
        sorties.append(np.round(255 * np.where(z <= 0.0031308, 12.92 * z, 1.055 * np.maximum(z, 1e-9) ** (1 / 2.4) - 0.055)).astype(np.uint8))
    return sorties


class Melange(torch.utils.data.Dataset):
    """`ordre` : (source, entrée, graine). Rend les toiles [K, 3, c, c], le rôle de chacune, les jetons tirés, leur morceau et leur classe. `teintes` : part des scènes recoloriées fortement. `nues` : part des scènes lues sans leur albédo (`effacer`). `relues` : part des photos ordinaires lues sous plusieurs lumières inventées (`relumer`). `couleur` : part des scènes où des zones changent de couleur sans changer de matière (E139)."""

    def __init__(self, ordre, cote, pas, n, images, teintes=0.0, nues=0.0, relues=0.0, couleur=0.5):
        self.couleur = couleur
        self.ordre, self.cote, self.pas, self.n, self.images, self.teintes, self.nues, self.relues = ordre, cote, pas, n, images, teintes, nues, relues

    def __len__(self):
        return len(self.ordre)

    def __getitem__(self, i):
        source, x, graine = self.ordre[i]
        rng = np.random.default_rng(graine)
        if source in ("simulee", "controle"):
            with np.load(x["fichier"]) as z:
                dispo = sorted((k for k in z.files if k[0] == "i" and k[1:].isdigit()), key=lambda k: int(k[1:]))
                k, nue = int(rng.integers(1, self.images + 1)), rng.random() < self.nues
                pris = list(rng.choice(dispo[1:], min(k, len(dispo) - 1), replace=False))
                if source == "controle":  # comme à la lecture : la base et les premières lampes, sans recoloration
                    pris = dispo[: self.images]
                elif nue:  # la base ne sert qu'à diviser
                    pass
                elif len(pris) == self.images or rng.random() < 0.5:  # l'image de base remplace une lampe, ou s'ajoute s'il reste de la place
                    pris = [dispo[0], *pris][: self.images]
                vues = [np.asarray(Image.open(io.BytesIO(z[p].tobytes())).convert("RGB")) for p in pris]
                carte, base = z["m"].astype(np.uint16), [p == dispo[0] for p in pris]
                if nue:
                    lues_ = pris if source != "controle" else dispo[1 : self.images + 1]
                    ref = np.asarray(Image.open(io.BytesIO(z[dispo[0]].tobytes())).convert("RGB"))
                    vues = effacer([ref, *(np.asarray(Image.open(io.BytesIO(z[p].tobytes())).convert("RGB")) for p in lues_)], carte > 0)
                    base = [False] * len(vues)
                elif rng.random() < self.teintes:  # la base sert de repère de clarté, même quand elle n'est pas lue
                    ref = np.asarray(Image.open(io.BytesIO(z[dispo[0]].tobytes())).convert("RGB"))
                    vues, plages = teinter([ref, *vues], carte, rng, x.get("metaux", ()))
                    vues, carte = vues[1:], carte.astype(np.int32) * 256 + plages % 255 + (plages > 0)
            teintee = int(carte.max()) >= 256
            classes, objet = [0, *(1000 + j for j in range(1, int(carte.max()) // (256 if teintee else 1) + 1))], True
        else:
            d = Path(x["dossier"])
            vues, base = [np.asarray(Image.open(d / "photos" / f"{x['id']}.jpg").convert("RGB"))], [False]
            teintee = False
            if rng.random() < self.relues:
                k, avec = int(rng.integers(1, self.images + 1)), rng.random() < 0.5  # `avec` : la photo telle quelle tient le rôle de l'image de base
                vues, base = ([vues[0]] if avec else []) + relumer(vues[0], max(1, k - avec), rng), [avec] + [False] * (max(1, k - avec) + avec - 1)
            carte, classes, objet = np.asarray(Image.open(d / "morceaux" / f"{x['id']}.png")), [VOISINES.get(c, c) for c in x["classes"]], source == "dumas"
        g = int(rng.integers(2**62))  # la même transformation pour toutes les images : même cadre, mêmes zones recolorées
        options = dict(couleur=0.0, miroir=0.0) if source == "controle" else dict(couleur=self.couleur) if source == "simulee" else {}
        lues = [varier(v, carte, self.cote, np.random.default_rng(g), objet=objet, **options) for v in vues]
        matiere = lues[0][1] // 256 if teintee else lues[0][1]
        e = jetons(matiere, self.pas)
        plage = jetons(lues[0][1] % 256, self.pas) if teintee else np.zeros_like(e)
        ou = echantillon(e, rng, self.n)
        toiles = np.stack([t for t, _ in lues])
        return torch.from_numpy(toiles).permute(0, 3, 1, 2), torch.tensor(base), torch.from_numpy(ou), torch.from_numpy(e[ou].astype(np.int64)), torch.as_tensor(np.asarray(classes)[e[ou]]), torch.from_numpy(plage[ou].astype(np.int64))


def ordre_de(a, rng):
    """La liste des exemples : part de scènes simulées, part de DuMaS, le reste en photos DMS. Neuf scènes sur dix ont plusieurs matières."""
    S = [x for f in a.simulees for x in json.loads(f.read_text(encoding="utf-8")) if x["pixels"] >= 15_000]
    assert not any(90000 <= int(x["id"].split("_")[0]) < 100000 for x in S), "scènes de contrôle"
    groupes = [[x for x in S if (x["matieres"] > 1) == g] for g in (True, False)]
    lire = lambda d: [{**x, "dossier": x.get("dossier", str(d))} for x in (lambda t: t["train"] if isinstance(t, dict) else t)(json.loads((d / "liste.json").read_text(encoding="utf-8")))] if d else []
    dms, dumas = lire(a.photos), [x for x in lire(a.dumas) if x.get("matieres", 2) > 1]
    ordre = []
    for i in range(a.pas * a.lot):
        u = rng.random()
        if S and u < a.part:
            g = groupes[0] if not groupes[1] or rng.random() < 0.9 else groupes[1]
            ordre.append(("simulee", g[int(rng.integers(len(g)))], (a.graine, 1, i)))
        elif dumas and u < a.part + a.part_dumas or not dms:
            ordre.append(("dumas", dumas[int(rng.integers(len(dumas)))], (a.graine, 2, i)))
        else:
            ordre.append(("dms", dms[int(rng.integers(len(dms)))], (a.graine, 3, i)))
    return ordre, len(S), len(dms), len(dumas)


def descripteurs(modele, toiles, dev, paquet=24, grad=False):
    """Une liste par couche de [N images, D, gh, gw], en demi-précision. `grad` : le corps du modèle visuel apprend aussi."""
    morceaux = []
    with torch.set_grad_enabled(grad):
        for a in range(0, len(toiles), paquet):
            x = toiles[a:a + paquet].to(dev, non_blocking=True).float() / 255
            with torch.autocast("cuda", torch.bfloat16, enabled=dev.startswith("cuda")):
                morceaux.append([c.half() if dev.startswith("cuda") and not grad else c.float() for c in modele.lot(x)])
        return [torch.cat(m) for m in zip(*morceaux)]


def degeler(modele, n):
    """Rend apprenables les `n` derniers blocs du modèle visuel et sa norme finale. Tout le reste est gelé. Rend {nom: paramètre}."""
    if isinstance(modele, Neuf):  # rien de pré-entraîné : tout apprend (E125)
        return {k: p.requires_grad_(True) for k, p in modele.m.named_parameters()}
    modele.m.requires_grad_(False)
    blocs = len(modele.m.layer)
    libres = {k: p for k, p in modele.m.named_parameters() if k.startswith("norm.") or k.startswith("layer.") and int(k.split(".")[1]) >= blocs - n}
    [p.requires_grad_(True) for p in libres.values()]
    return libres


def charger_etat(chemin, dev):
    """Une tête à plusieurs lampes et son modèle visuel, avec les blocs réappris s'il y en a."""
    etat = torch.load(chemin, map_location="cpu", weights_only=True)
    tete = TeteLampes(etat["dims"], contexte=etat.get("contexte", 0))
    tete.load_state_dict(etat["tete"])
    modele = charger_modele(etat["modele"], dev)
    if "corps" in etat:
        reste = modele.m.load_state_dict({k: v.float() for k, v in etat["corps"].items()}, strict=False)
        assert not reste.unexpected_keys, reste.unexpected_keys
    return tete.eval().to(dev), modele


def apprendre(a):
    torch.manual_seed(a.graine)
    rng = np.random.default_rng(a.graine)
    modele = charger_modele(a.modele, a.dev)
    cote = a.cote // modele.pas * modele.pas
    ordre, *tailles = ordre_de(a, rng)
    print("lectures simulées, photos DMS, DuMaS :", *tailles, flush=True)
    charger = torch.utils.data.DataLoader(Melange(ordre, cote, modele.pas, JETONS, a.images, a.teintes, a.nues, a.relues, a.couleur), batch_size=a.lot, num_workers=a.ouvriers, collate_fn=list, prefetch_factor=4 if a.ouvriers else None)
    tete = opt = None
    assert a.affiner or a.modele != "neuf", "un encodeur tiré au hasard doit apprendre : --affiner 1 --taux_corps 1e-3"
    corps = degeler(modele, a.affiner) if a.affiner else {}
    chauffe, cumul, journal, t0 = max(1, min(200, a.pas // 10)), {}, [], time.time()
    a.sortie.parent.mkdir(parents=True, exist_ok=True)
    colonnes = cote // modele.pas
    for etape, lot in enumerate(charger, 1):
        cartes = descripteurs(modele, torch.cat([x[0] for x in lot]), a.dev, grad=bool(corps))
        if tete is None:
            tete = TeteLampes([c.shape[1] for c in cartes], contexte=a.contexte).to(a.dev)
            if a.depart:
                reste = tete.load_state_dict(torch.load(a.depart, map_location="cpu", weights_only=True)["tete"], strict=False)
                assert not reste.unexpected_keys and all(k.startswith(("contexte", "zero")) for k in reste.missing_keys), reste
            opt = torch.optim.AdamW([{"params": [p for n, p in tete.named_parameters() if n != "biais"], "weight_decay": 0.05, "facteur": 1}, {"params": [tete.biais], "weight_decay": 0.0, "facteur": 10},
                                     *([{"params": list(corps.values()), "weight_decay": 0.01, "facteur": a.taux_corps / a.taux}] if corps else [])], lr=a.taux)
        for g in opt.param_groups:
            g["lr"] = a.taux * g["facteur"] * min(etape / chauffe, 0.5 * (1 + math.cos(math.pi * max(0, etape - chauffe) / max(1, a.pas - chauffe))))
        pertes, debut = [], 0
        for toiles, base, ou, e, c, plage in lot:
            k = len(toiles)
            ou, e, c = ou.to(a.dev), e.to(a.dev), c.to(a.dev)
            lieu = torch.stack([ou // colonnes, ou % colonnes], 1)
            simulee = bool(len(c) and c.max() >= 1000)
            if len(ou) > 1 and paires_voulues(e, c, lieu, 0 if simulee else a.pres).any():
                lus = [x[debut:debut + k].flatten(2)[:, :, ou].transpose(1, 2) for x in cartes]
                z = tete(lus, base.to(a.dev))
                z, biais = z if a.contexte else (z, tete.biais)
                p = perte_image(z, e, c, biais, lieu, 0 if simulee else a.pres, a.entre_pieces if simulee else 0.0, plage.to(a.dev) if bool(plage.any()) else None)
                pertes.append(p)
                cumul.setdefault("simulee" if simulee else "photo", []).append(p.detach())
            debut += k
        if pertes:
            opt.zero_grad()
            torch.stack(pertes).mean().backward()
            torch.nn.utils.clip_grad_norm_([*tete.parameters(), *corps.values()], 1.0)
            opt.step()
        if etape % a.tous_les == 0 or etape == a.pas:
            ligne = {"etape": etape, "sur": a.pas, "secondes": round(time.time() - t0, 1), "biais": round(tete.biais.item(), 3), **{k: round(float(torch.stack(v).mean()), 4) for k, v in cumul.items()}}
            cumul = {}
            journal.append(ligne)
            print(json.dumps(ligne), flush=True)
            a.sortie.with_suffix(".json").write_text(json.dumps(journal, indent=1), encoding="utf-8")
            torch.save({"tete": tete.state_dict(), "dims": tete.dims, "modele": a.modele, "cote": cote, "genre": "lampes", "contexte": a.contexte, **({"corps": {k: v.detach().half().cpu() for k, v in corps.items()}} if corps else {}), "options": {k: str(v) for k, v in vars(a).items() if k != "faire"}}, a.sortie)


@torch.no_grad()
def juger(a):
    """Têtes comparées sur des scènes de contrôle, matières et formes jamais apprises : perte, aire et exactitude au seuil zéro, moyennées par lecture, puis entre pièces qui ne se touchent pas."""
    from affinite_contexte.modele import log_cotes
    from labo.tete_visuelle import pieces
    from labo.visuel import aire

    listes = {f.stem.split(".")[0]: [x for x in json.loads(f.read_text(encoding="utf-8")) if x["matieres"] > 1 and x["pixels"] >= 15_000][: a.n] for f in a.listes}
    T = {}
    for t in a.tetes:
        nom, _, chemin = t.partition("=")
        etat = torch.load(chemin, map_location="cpu", weights_only=True)
        ancienne = etat.get("genre") != "lampes"
        if ancienne:
            tete, modele = Tete(etat["dims"]), charger_modele(etat["modele"], a.dev)
            tete.load_state_dict(etat["tete"])
            tete.eval().to(a.dev)
        else:
            tete, modele = charger_etat(chemin, a.dev)
        cote = a.cote // modele.pas * modele.pas
        for l, L in listes.items():
            jeu = Melange([("controle", x, (7, i)) for i, x in enumerate(L)], cote, modele.pas, 1000, 5, nues=float(a.nues))
            r = []
            for toiles, base, ou, e, _, _ in torch.utils.data.DataLoader(jeu, batch_size=None, num_workers=a.ouvriers):
                if len(torch.unique(e)) < 2:
                    continue
                if ancienne:
                    toiles, base = toiles[:1], base[:1]
                lus = [c.flatten(2)[:, :, ou.to(a.dev)].transpose(1, 2) for c in descripteurs(modele, toiles, a.dev)]
                z = tete([c[0].float() for c in lus]) if ancienne else tete(lus, base.to(a.dev))
                z, biais = z if isinstance(z, tuple) else (z, tete.biais)
                S, e = log_cotes(z, z, biais).float().cpu(), e
                colonnes = cote // modele.pas
                q = torch.as_tensor(pieces(e, torch.stack([ou // colonnes, ou % colonnes], 1)))
                meme, haut = e[:, None] == e[None], torch.triu(torch.ones_like(S, dtype=torch.bool), 1)
                loin = q[:, None] != q[None]
                m, m2, d = S[meme & haut], S[meme & haut & loin], S[~meme & haut]
                ce = lambda x, y: float(F.softplus(-x if y else x).mean())
                r.append((0.5 * (ce(m, 1) + ce(d, 0)), aire(-m.numpy(), -d.numpy()), 0.5 * float((m > 0).float().mean() + (d <= 0).float().mean()), float(m.mean()), float(m2.mean()) if len(m2) > 200 else float("nan"), float(d.mean())))
            T[f"{nom}|{l}"] = v = [float(x) for x in np.nanmean(np.array(r), 0)]
            print(f"{nom:14s} {l:12s} {len(r):4d} vues  perte {v[0]:.3f}  aire {v[1]:.3f}  juste {v[2]:.3f}  | même matière {v[3]:+.2f}, entre deux pièces {v[4]:+.2f}, autre matière {v[5]:+.2f}", flush=True)
    if a.sortie:
        a.sortie.write_text(json.dumps(T, indent=1, ensure_ascii=False), encoding="utf-8")


# ------------------------------------------------------------------------------------------------ la lecture


@torch.no_grad()
def lire_vue(modele, vues, masque, forme, cellules, cote, appliquer, dev="cuda", decalages=4, paquet=0):
    """Moyenne sur 4 décalages d'un demi-jeton (ou les 2 en diagonale) de ce que `appliquer` rend de [K, Nc, D] par couche. `vues` : K images [H, W, 3] uint8 du même cadre. `paquet` : cellules lues à la fois, pour une carte presque pleine. Mêmes nombres si la tête décrit chaque cellule sans regarder les autres."""
    _, w, q = (int(v) for v in forme)
    y, x = np.nonzero(masque)
    s = cote / max(np.ptp(y) + 1, np.ptp(x) + 1)
    H, W = masque.shape
    h2, w2 = round(H * s), round(W * s)
    grands = torch.from_numpy(np.stack([np.asarray(Image.fromarray(v).resize((w2, h2), Image.BICUBIC)) for v in vues])).permute(0, 3, 1, 2)
    cy = torch.as_tensor((cellules // w + 0.5) * q * h2 / H, dtype=torch.float32, device=dev)
    cx = torch.as_tensor((cellules % w + 0.5) * q * w2 / W, dtype=torch.float32, device=dev)
    p, total = modele.pas, 0.0
    th, tw = (-(-(n + p // 2) // p) * p for n in (h2, w2))
    pas = {1: [(0, 0)], 2: [(0, 0), (p // 2, p // 2)], 4: [(0, 0), (0, p // 2), (p // 2, 0), (p // 2, p // 2)]}[decalages]
    for dy, dx in pas:
        toile = torch.full((len(vues), 3, th, tw), round(255 * GRIS), dtype=torch.uint8)
        toile[:, :, dy:dy + h2, dx:dx + w2] = grands
        grille = torch.stack([2 * (cx + dx) / tw - 1, 2 * (cy + dy) / th - 1], 1)[None, None]
        cartes = descripteurs(modele, toile, dev, 6)
        lire = lambda g: appliquer([torch.stack([F.grid_sample(c[None].float(), g, mode="bilinear", padding_mode="border", align_corners=False)[0, :, 0].T for c in carte]) for carte in cartes])
        total = total + (torch.cat([lire(g) for g in grille.split(paquet, 2)]) if paquet else lire(grille))
    return total / len(pas)


def lire_tete(tete, couches, base, tirages=4):
    """z de chaque cellule. Avec contexte, le biais de la scène s'ajoute en dernière colonne, et on moyenne plusieurs tirages d'ancres."""
    if not tete.contexte:
        return tete(couches, base)
    g = torch.Generator(couches[0].device).manual_seed(0)
    r = [tete(couches, base, g) for _ in range(tirages)]
    z = torch.stack([x[0] for x in r]).mean(0)
    return torch.cat([z, torch.stack([x[1] for x in r]).mean().expand(len(z), 1)], 1)


def separer(v, biais, contexte):
    return (v[:, :-1], float(v[0, -1])) if contexte else (v, biais)


def choisir_images(photo, lesquelles):
    """Les images d'une vue à lire, et lesquelles sont la base."""
    lampes = sorted(photo.parent.glob(f"{photo.stem}_l*.png"), key=lambda f: int(f.stem.rsplit("_l", 1)[1]))
    base = [photo.with_name(f"{photo.stem}_base.png")]
    if lesquelles == "base":
        f = base
    elif lesquelles == "tout":
        f = base + lampes
    elif lesquelles.startswith("base+"):  # `base+4` : la base et les quatre premières lampes, autant d'images qu'à l'apprentissage. `base+4@2` : à partir de la troisième
        n, _, d = lesquelles[5:].partition("@")
        f = base + lampes[int(d or 0):][: int(n)]
    else:
        a, _, b = lesquelles.partition("-")
        f = lampes[int(a):int(b or a) + 1]
    return [np.asarray(Image.open(x).convert("RGB")) for x in f], torch.tensor([x == base[0] for x in f])


def decrire(a, anciennes=False):
    fichiers = sorted(a.photos.glob("*__*.npz"))
    assert fichiers, f"aucune photo dans {a.photos}"
    [permettre(nom_objet(f.stem)[0], a.preuve_finale) for f in fichiers]
    if anciennes:
        etat = torch.load(a.tete, map_location="cpu", weights_only=True)
        tete, modele = Tete(etat["dims"]), charger_modele(etat["modele"], a.dev)
        tete.load_state_dict(etat["tete"])
        tete.eval().to(a.dev)
    else:
        tete, modele = charger_etat(a.tete, a.dev)
    a.sortie.mkdir(parents=True, exist_ok=True)
    if not anciennes:
        (a.sortie / "yeux.txt").write_text(f"{a.tete} {a.lampes} {a.cote}\n")  # lisible aussi par le réseau (`labo.yeux`)
    for f in fichiers:
        if (a.sortie / f.name).exists() or a.objets and nom_objet(f.stem)[0] not in a.objets.split(","):
            continue
        with np.load(f) as z:
            masque, forme, cellules = z["masque"], z["forme"], z["cellules"].astype(np.int64)
        total, choix = 0.0, a.lampes.split(",")  # plusieurs choix de lampes : leurs descriptions se moyennent
        for lampes in choix:
            vues, base = choisir_images(f, lampes)
            if a.nues:
                assert bool(base[0]) and len(vues) > 1, "il faut la base et au moins une lampe"
                vues, base = effacer(vues, masque), torch.zeros(len(vues) - 1, dtype=torch.bool)
            if anciennes:  # la moyenne des log-cotes de K lampes est la log-cote du vecteur mis bout à bout, divisé par racine de K
                faire = lambda c: torch.cat(list(tete([x for x in c])), -1) / math.sqrt(len(vues))
            else:
                faire = lambda c: lire_tete(tete, c, base.to(a.dev))
            total = total + lire_vue(modele, vues, masque, forme, cellules, a.cote, faire, a.dev, a.decalages, 0 if not anciennes and tete.contexte else a.paquet)
        v = total / len(choix)
        v, biais = separer(v, tete.biais.item(), not anciennes and len(tete.contexte) > 0)
        np.savez(a.sortie / f.name, tete=v.half().cpu().numpy(), biais=np.float32(biais))
    print("décrit", len(fichiers), "vues dans", a.sortie, flush=True)


def principal(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    s = p.add_subparsers(dest="commande", required=True)
    b = s.add_parser("apprendre")
    b.add_argument("sortie", type=Path)
    b.add_argument("--simulees", type=Path, nargs="*", default=[])
    b.add_argument("--photos", type=Path)
    b.add_argument("--dumas", type=Path)
    b.add_argument("--part", type=float, default=0.5)
    b.add_argument("--part_dumas", type=float, default=0.0)
    b.add_argument("--pas", type=int, default=3000)
    b.add_argument("--images", type=int, default=5)
    b.add_argument("--lot", type=int, default=8)
    b.add_argument("--cote", type=int, default=768)
    b.add_argument("--modele", default="dinov3")
    b.add_argument("--graine", type=int, default=1)
    b.add_argument("--taux", type=float, default=1e-3)
    b.add_argument("--contexte", type=int, default=0, help="couches où chaque point consulte le reste de la vue (E123). Avec --depart, seules ces couches partent de zéro")
    b.add_argument("--teintes", type=float, default=0.0, help="part des scènes à plusieurs lampes dont chaque pièce est recoloriée fortement (`teinter`)")
    b.add_argument("--nues", type=float, default=0.0, help="part des scènes à plusieurs lampes lues sans leur albédo (`effacer`)")
    b.add_argument("--relues", type=float, default=0.0, help="part des photos ordinaires lues sous plusieurs lumières inventées (`relumer`)")
    b.add_argument("--couleur", type=float, default=0.5, help="part des scènes où des zones changent de couleur sans changer de matière")
    b.add_argument("--affiner", type=int, default=0, help="nombre de blocs du modèle visuel qui apprennent aussi, depuis le dernier. 0 : gelé")
    b.add_argument("--taux_corps", type=float, default=2e-5)
    b.add_argument("--pres", type=int, default=6)
    b.add_argument("--entre_pieces", type=float, default=0.5)
    b.add_argument("--ouvriers", type=int, default=12)
    b.add_argument("--tous_les", type=int, default=100)
    b.add_argument("--depart", type=Path)
    b.add_argument("--dev", default="cuda")
    b.set_defaults(faire=apprendre)
    d = s.add_parser("juger")
    d.add_argument("listes", type=Path, nargs="+", help="fichiers de labo.lampes lister, sur des lots de contrôle")
    d.add_argument("--tetes", nargs="+", required=True, help="nom=<tete.pt>, à plusieurs lampes ou d'avant (lue sur la base)")
    d.add_argument("--nues", action="store_true", help="lire sans l'albédo (`effacer`)")
    d.add_argument("--n", type=int, default=150)
    d.add_argument("--cote", type=int, default=768)
    d.add_argument("--ouvriers", type=int, default=6)
    d.add_argument("--sortie", type=Path)
    d.add_argument("--dev", default="cuda")
    d.set_defaults(faire=juger)
    for nom in ("decrire", "anciennes"):
        c = s.add_parser(nom)
        c.add_argument("photos", type=Path)
        c.add_argument("sortie", type=Path)
        c.add_argument("--tete", type=Path, required=True)
        c.add_argument("--lampes", default="base+4" if nom == "decrire" else "0-5")
        c.add_argument("--cote", type=int, default=1024)
        c.add_argument("--objets")
        c.add_argument("--decalages", type=int, default=2, choices=(1, 2, 4), help="lectures décalées d'un demi-jeton que l'on moyenne")
        c.add_argument("--nues", action="store_true", help="lire sans l'albédo : chaque photo divisée par la base (E127). `--lampes base+5` : cinq photos")
        c.add_argument("--paquet", type=int, default=16_000, help="cellules lues à la fois : la mémoire de carte, pas le résultat")
        c.add_argument("--dev", default="cuda")
        c.add_argument("--preuve_finale", action="store_true")
        c.set_defaults(faire=lambda a, x=nom == "anciennes": decrire(a, x))
    a = p.parse_args(argv)
    a.faire(a)


if __name__ == "__main__":
    principal()
