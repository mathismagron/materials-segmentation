"""E255 : un grand modèle de vision et langage dit quelles pièces sont de la même matière.

    python -m labo.vlm planches <mesures.pt> <dossier de l'objet dans finale_j60> <sortie> --trame <dossier> [--tirage 0] [--sans_matiere]
        Réunit très prudemment les pièces (part 0,12 du zéro relatif), numérote au hasard celles d'au moins 0,4 % de la surface, et dessine : `vues_<k>.jpg` (l'objet entier, puis les mêmes vues avec contours et numéros)
        et `details_<k>.jpg` (une ligne par pièce : où elle est, puis un gros plan en lumière moyenne, sous trois lampes, et le relief mesuré). `consigne.txt` : la question, la même pour tous. `cle.json` : numéro vers groupe, à ne pas montrer.
        `--sans_matiere` : un témoin. La forme ombrée en gris et les numéros, aucune photo. Un modèle qui répond aussi bien ainsi récite le type d'objet.
    python -m labo.vlm demander <planches...> --sortie <dossier> [--serveur http://localhost:8011/v1] [--modele qwen]
        Pose la consigne de chaque dossier à un modèle servi par vLLM, ou par tout serveur qui parle comme lui. Une réponse où un numéro manque est redemandée.
    python -m labo.vlm couples <planches...> --sortie <dossier> : une question par couple de pièces, sur des fiches agrandies (`planches --fiche 448`), sans réflexion. La cote se lit dans la probabilité du mot Yes.
    `labo.reunir faire --vlm <dossier des réponses>:<poids>:<planches,...>` ajoute ensuite cet avis au nôtre.

Pourquoi : nos pièces sont presque parfaites, tout se perd dans leur regroupement (E239). Ces groupes prudents vaudraient 0,93 à 0,99 si chacun prenait sa vraie matière, et il n'y en a que 7 à 32 par objet.
Aucune vérité n'est lue ici, et rien dans les planches ne nomme l'objet.
"""

import argparse
import json
import os
from pathlib import Path

import numpy as np
import torch
from PIL import Image, ImageDraw, ImageFont

PART, MINIMUM = 0.12, 0.004
LAMPES = ("base", "l0", "l2", "l4")
CONSIGNE = """You are looking at ONE real or rendered object, photographed from several viewpoints under several lamps. It has been cut into {n} numbered pieces. Decide which pieces are made of the SAME MATERIAL.

Images:
- vues_*.jpg: the whole object from several viewpoints. Left: the photo in averaged light. Right: the same view with the outline and number of each piece.
- details_*.jpg: one row per piece, its number at the left. Columns: (1) where the piece is, outlined in red; (2) close-up in averaged light; (3)(4)(5) the same close-up under three different single lamps; (6) the same close-up, measured surface relief as if lit from the upper left, with no colour at all.

Our definition of a material:
- Two places are the same material if the substance and its construction are the same, WHATEVER THE COLOUR. The same leather in red and black is one material. The same plastic in six colours is one material. A printed or painted pattern does not make a new material.
- Dirt, wear, scratches, creases, or a different finish (polished or brushed) of the same substance do not make a new material.
- Two different fabrics (different weave, knit, pile or yarn) are two materials, even if they have exactly the same colour. Two different plastics or rubbers, two different leathers (smooth and suede) are two materials, even if they have exactly the same colour.
- Two metals of different colour (steel and brass) are two materials.

How to answer:
- Look at how the surface behaves: gloss and highlights under each lamp, grain, weave, thickness, relief. Use what you know about how such objects are built to decide which parts to compare, but the decision must come from what you see in the close-ups. Objects here are often made of UNEXPECTED materials, so do not assume the usual material of a part.
- There may be a single material, or a dozen. Do not aim for any particular number.
- Every piece number from 1 to {n} must appear exactly once.
- Be careful with both errors: splitting one material because its colour or lighting changes, and merging two materials because they look alike.

Return only this JSON:
{{"materials": [{{"pieces": [numbers], "what": "a few words", "confidence": 0.0 to 1.0}}], "doubts": [{{"a": number, "b": number, "same_probability": 0.0 to 1.0}}]}}
"confidence" is how sure you are that all pieces of this material belong together and nothing else does. In "doubts", list the pairs you really hesitated about (at most 20), whether you finally put them together or not."""


def police(t):
    for f in ("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",):
        if Path(f).exists():
            return ImageFont.truetype(f, t)
    return ImageFont.load_default(size=t)


def prudents(M, trame=None, minimum=MINIMUM, au_plus=60):
    """(groupe de chaque pièce, groupes montrés) : réunion au niveau le plus exigeant, sans l'épreuve du décor."""
    from labo import reunir as R

    M = R.avec_doute(M, 0.5)
    M = R.avec_trame(M, trame, 1) if trame else M
    g = R.reunir(M, R.niveau_relatif(M, PART), 0, contact=0.25)
    n = M["n"].astype(float)
    u, i = np.unique(g, return_inverse=True)
    aire = np.bincount(i, n) / n.sum()
    return i, [int(k) for k in np.argsort(-aire) if aire[k] >= minimum][:au_plus]


def au_pixel(piece, place, forme):
    H, W, q = (int(x) for x in place["forme"][:3])
    m = np.full(H * W, -1, np.int64)
    m[np.sort(place["cellules"])] = piece
    m = m.reshape(H, W).repeat(q, 0).repeat(q, 1)[: forme[0], : forme[1]]
    return np.pad(m, ((0, forme[0] - m.shape[0]), (0, forme[1] - m.shape[1])), constant_values=-1)


def centre(masque):
    from scipy import ndimage

    d = ndimage.distance_transform_edt(np.pad(masque, 1))[1:-1, 1:-1]
    y, x = np.unravel_index(d.argmax(), d.shape)
    return float(d.max()), int(y), int(x)


def contours(m):
    b = np.zeros(m.shape, bool)
    b[:, 1:] |= m[:, 1:] != m[:, :-1]
    b[1:] |= m[1:] != m[:-1]
    return b


def relief_gris(d, forme):
    """Le relief mesuré par les lampes, éclairé d'en haut à gauche, sans couleur."""
    from labo.tete_fine import relief_plein

    r = relief_plein(d)[:2].float().numpy()
    m = d["masque_px"].numpy() > 0
    s = np.clip(0.5 - 0.9 * (0.7 * r[0] + 0.7 * r[1]), 0, 1)
    g = np.where(m, 255 * s, 128).astype(np.uint8)
    g = np.pad(g, ((0, max(0, forme[0] - g.shape[0])), (0, max(0, forme[1] - g.shape[1]))), constant_values=128)[: forme[0], : forme[1]]
    return g[..., None].repeat(3, -1)


def forme_grise(d, place, forme):
    """Le témoin : la seule forme, un gris uniforme sous une lumière douce."""
    H, W, q = (int(x) for x in place["forme"][:3])
    n = np.zeros((H * W, 3), np.float32)
    N = d["N"].float().numpy()
    n[np.sort(place["cellules"])] = N
    o = N.mean(0) / max(np.linalg.norm(N.mean(0)), 1e-6)
    s = np.where(np.abs(n).sum(1) > 0, 70 + 150 * np.clip(n @ o, 0, 1), 128).reshape(H, W).repeat(q, 0).repeat(q, 1)[: forme[0], : forme[1]]
    s = np.pad(s, ((0, forme[0] - s.shape[0]), (0, forme[1] - s.shape[1])), constant_values=128)
    return s.astype(np.uint8)[..., None].repeat(3, -1)


def carre(im, y, x, r, t, fond=128):
    h = int(round(r))
    p = np.pad(im, ((h, h), (h, h), (0, 0)), constant_values=fond)[y:y + 2 * h, x:x + 2 * h]
    return Image.fromarray(p).resize((t, t), Image.LANCZOS)


def planches(a):
    M = torch.load(a.mesures, weights_only=False)
    g, montres = prudents(M, a.trame, a.minimum)
    h = np.random.default_rng((255, a.tirage))
    ordre = h.permutation(len(montres))
    numero = {montres[k]: int(n) + 1 for n, k in enumerate(ordre)}
    a.sortie.mkdir(parents=True, exist_ok=True)
    photos, refs, V = a.objet / "photos", a.objet / "refs", {}
    for cas, (p, place) in M["vues"].items():
        base = np.asarray(Image.open(photos / f"{cas}__0_base.png").convert("RGB"))
        m = au_pixel(np.where(p >= 0, g[np.maximum(p, 0)], -1), place, base.shape[:2])
        V[cas] = base, m, {k: int((m == k).sum()) for k in montres}
    # six vues qui montrent le mieux toutes les pièces
    vu, choix = dict.fromkeys(montres, 0.0), []
    grand = {k: max(v[2][k] for v in V.values()) or 1 for k in montres}
    for _ in range(min(6, len(V))):
        gain = lambda c: sum(max(0.0, min(1.0, V[c][2][k] / grand[k]) - vu[k]) for k in montres)
        c = max((c for c in V if c not in choix), key=gain)
        choix.append(c)
        for k in montres:
            vu[k] = max(vu[k], min(1.0, V[c][2][k] / grand[k]))
    h.shuffle(choix)
    charger = {}

    def lire(cas, nom):
        if (cas, nom) not in charger:
            forme = V[cas][0].shape[:2]
            if nom == "relief":
                charger[cas, nom] = relief_gris(torch.load(refs / f"{cas}__0.pt", weights_only=False), forme)
            elif nom == "forme":
                charger[cas, nom] = forme_grise(torch.load(refs / f"{cas}__0.pt", weights_only=False), M["vues"][cas][1], forme)
            else:
                charger[cas, nom] = np.asarray(Image.open(photos / f"{cas}__0_{nom}.png").convert("RGB"))
        return charger[cas, nom]

    panneaux = []
    for c in choix:
        base, m, aires = V[c]
        im = lire(c, "forme") if a.sans_matiere else base
        ys, xs = np.nonzero(m >= 0)
        s = slice(max(0, ys.min() - 6), ys.max() + 7), slice(max(0, xs.min() - 6), xs.max() + 7)
        e = 760 / max(im[s].shape[:2])
        t = (round(im[s].shape[1] * e), round(im[s].shape[0] * e))
        nue = Image.fromarray(im[s]).resize(t, Image.LANCZOS)
        mm = np.asarray(Image.fromarray(m[s].astype(np.int32), "I").resize(t, Image.NEAREST))
        mm = np.where(np.isin(mm, montres), mm, -1)
        x = np.asarray(nue).copy()
        x[contours(mm)] = (255, 230, 0)
        marque = Image.fromarray(x)
        d = ImageDraw.Draw(marque)
        for k in montres:
            r, y0, x0 = centre(mm == k)
            if r >= 4:
                f = police(int(np.clip(1.1 * r, 13, 26)))
                d.text((x0, y0), str(numero[k]), font=f, fill=(255, 255, 255), stroke_width=3, stroke_fill=(200, 0, 0), anchor="mm")
        p = Image.new("RGB", (1540, t[1] + 20), (128, 128, 128))
        p.paste(nue, (0, 10)), p.paste(marque, (775, 10))
        panneaux.append(p)
    for k in range(0, len(panneaux), 2):
        q = panneaux[k:k + 2]
        f = Image.new("RGB", (1540, sum(p.height for p in q)), (128, 128, 128))
        [f.paste(p, (0, sum(x.height for x in q[:j]))) for j, p in enumerate(q)]
        f.save(a.sortie / f"vues_{k // 2 + 1}.jpg", quality=90)
    t, lignes, u = 236, [], a.fiche
    for n, k in sorted((n, k) for k, n in numero.items()) if not a.sans_matiere else ():
        c = max(V, key=lambda c: centre(V[c][1] == k)[0] if V[c][2][k] else 0)
        base, m, _ = V[c]
        r, y, x = centre(m == k)
        L = Image.new("RGB", (70 + 6 * (t + 4), t + 4), (30, 30, 30))
        d = ImageDraw.Draw(L)
        d.text((35, t // 2), str(n), font=police(34), fill=(255, 255, 255), anchor="mm")
        ctx = base.copy()
        ctx[contours(np.where(m == k, 1, 0))] = (255, 0, 0)
        R_ = max(60, min(3.2 * r + 40, 0.5 * max(base.shape[:2])))
        L.paste(carre(ctx, y, x, R_, t), (70, 2))
        z = float(np.clip(1.15 * r, 22, 70))
        if u:  # la même chose en grand, une image par pièce, pour les questions par couple
            f = Image.new("RGB", (4 * u, u), (30, 30, 30))
            [f.paste(x, (j * u, 0)) for j, x in enumerate((carre(ctx, y, x, R_, u), *(carre(lire(c, nom), y, x, z, u) for nom in ("base", "l2", "relief"))))]
            f.save(a.sortie / f"fiche_{n}.jpg", quality=93)
        # le gros plan : surtout la pièce, jamais plus de 140 pixels de côté, pour que le grain se voie
        for j, nom in enumerate((*LAMPES, "relief"), 1):
            L.paste(carre(lire(c, nom), y, x, z, t), (70 + j * (t + 4), 2))
        lignes.append(L)
    for k in range(0, len(lignes), 6):
        q = lignes[k:k + 6]
        f = Image.new("RGB", (q[0].width, sum(x.height for x in q)), (30, 30, 30))
        [f.paste(x, (0, j * x.height)) for j, x in enumerate(q)]
        f.save(a.sortie / f"details_{k // 6 + 1}.jpg", quality=92)
    texte = CONSIGNE.format(n=len(montres))
    if a.sans_matiere:
        texte = texte.replace("- details_*.jpg: one row per piece", "- NO close-ups are available for this object, and its photos were replaced by a grey shape. Do your best from the shape alone. (details_*.jpg would be: one row per piece")
    (a.sortie / "consigne.txt").write_text(texte)
    (a.sortie.parent / f"{a.sortie.name}.cle.json").write_text(json.dumps({"numero": {str(n): k for k, n in numero.items()}, "groupe": g.tolist(), "tirage": a.tirage}))
    print(a.sortie.name, len(montres), "pièces,", len(panneaux), "vues", flush=True)


def paires(reponse, n):
    """[n, n] : probabilité que deux numéros soient de la même matière, d'après une réponse. Une réponse où un numéro manque ou revient est refusée."""
    vus = [p for m in reponse["materials"] for p in m["pieces"]]
    if sorted(vus) != list(range(1, n + 1)):
        raise ValueError(f"numéros manquants ou répétés : {sorted(set(range(1, n + 1)) ^ set(vus)) or 'doublons'}")
    chez, sur = np.zeros(n, int), np.zeros(n)
    for k, m in enumerate(reponse["materials"]):
        for p in m["pieces"]:
            chez[p - 1], sur[p - 1] = k, float(np.clip(m.get("confidence", 0.8), 0, 1))
    s = np.minimum(sur[:, None], sur)
    P = np.where(chez[:, None] == chez, 0.5 + 0.45 * s, 0.5 - 0.45 * s)
    for d in reponse.get("doubts", []):
        a, b = int(d["a"]) - 1, int(d["b"]) - 1
        if 0 <= a < n and 0 <= b < n and a != b:
            P[a, b] = P[b, a] = float(np.clip(d["same_probability"], 0.05, 0.95))
    np.fill_diagonal(P, 1)
    return P



def en_ligne(fichier, e=1.0):
    import base64
    import io

    if e == 1:
        return "data:image/jpeg;base64," + base64.b64encode(fichier.read_bytes()).decode()
    im, b = Image.open(fichier), io.BytesIO()
    im.resize((round(im.width * e), round(im.height * e)), Image.LANCZOS).save(b, "JPEG", quality=93)
    return "data:image/jpeg;base64," + base64.b64encode(b.getvalue()).decode()


def demander(a):
    import urllib.request
    from concurrent.futures import ThreadPoolExecutor

    a.sortie.mkdir(parents=True, exist_ok=True)

    def un(D):
        f = a.sortie / f"{D.name}.json"
        if f.exists():
            return
        n, c = len(json.loads((D.parent / f"{D.name}.cle.json").read_text())["numero"]), []
        for p in sorted(D.glob("vues_*.jpg")) + sorted(D.glob("details_*.jpg")):
            c += [{"type": "text", "text": p.name}, {"type": "image_url", "image_url": {"url": en_ligne(p, a.agrandir)}}]
        c.append({"type": "text", "text": (D / "consigne.txt").read_text()})
        for e in range(a.essais):
            q = {"model": a.modele, "messages": [{"role": "user", "content": c}], "top_p": 0.95, "top_k": 20, "temperature": 1.0, "seed": 255 + e, "max_tokens": a.jetons, "reasoning_effort": a.effort, "chat_template_kwargs": {"reasoning_effort": a.effort}}
            r = urllib.request.Request(f"{a.serveur}/chat/completions", json.dumps(q).encode(), {"Content-Type": "application/json"} | ({"Authorization": f"Bearer {os.environ['VLM_CLE']}"} if os.environ.get("VLM_CLE") else {}))
            try:
                t = json.load(urllib.request.urlopen(r, timeout=3000))["choices"][0]["message"]["content"] or ""
                t = t.split("</think>")[-1]
                j = json.loads(t[t.index("{"):t.rindex("}") + 1])
                paires(j, n)
            except (ValueError, KeyError, TypeError, OSError) as x:
                print(D.name, "refusé", e, repr(x)[:160], x.read()[:300] if hasattr(x, "read") else "", flush=True)
                continue
            f.write_text(json.dumps(j))
            print(D.name, n, "pièces", len(j["materials"]), "matières", flush=True)
            return

    with ThreadPoolExecutor(a.ensemble) as ex:
        list(ex.map(un, a.planches))


COUPLE = """These two images show two regions, A and B, of ONE object. Each image has four tiles: (1) where the region is, outlined in red; (2) close-up in averaged light; (3) the same close-up under a single lamp; (4) the same close-up, measured surface relief with no colour at all.
Same material means the same substance and construction, WHATEVER THE COLOUR: a printed pattern, dirt, wear or a different finish do not make a new material. Two different fabrics, two different plastics or rubbers, two different leathers, two metals of different colour are different materials even if they look alike in colour. The object may be made of unexpected materials: judge the surface, not the usual material of that part.
"""
QUESTIONS = ("Are regions A and B made of the same material? Answer Yes or No.", "Are regions A and B made of two different materials? Answer Yes or No.")


def couples(a):
    """Une question par couple de pièces, dans les deux ordres et sous ses deux formes : la cote se lit dans la probabilité du mot Yes, sans réflexion. Écrit `<nom>.npz` : cote [n, n]."""
    import urllib.request
    from concurrent.futures import ThreadPoolExecutor

    a.sortie.mkdir(parents=True, exist_ok=True)

    def une(x):
        fiches, i, j, k = x
        c = [{"type": "text", "text": "Region A:"}, fiches[i], {"type": "text", "text": "Region B:"}, fiches[j], {"type": "text", "text": COUPLE + QUESTIONS[k]}]
        q = {"model": a.modele, "messages": [{"role": "user", "content": c}], "temperature": 0, "max_tokens": 1, "logprobs": True, "top_logprobs": 20, "chat_template_kwargs": {"reasoning_effort": "off", "enable_thinking": False}}
        r = urllib.request.Request(f"{a.serveur}/chat/completions", json.dumps(q).encode(), {"Content-Type": "application/json"})
        for _ in range(3):
            try:
                t = json.load(urllib.request.urlopen(r, timeout=600))["choices"][0]["logprobs"]["content"][0]["top_logprobs"]
                break
            except OSError as e:
                print("relance", repr(e)[:120], flush=True)
        oui, non = (max([y["logprob"] for y in t if y["token"].strip().lower() == m] or [-20.0]) for m in ("yes", "no"))
        return oui - non

    with ThreadPoolExecutor(a.ensemble) as ex:
        for D in a.planches:
            f = a.sortie / f"{D.name}.npz"
            n = len(json.loads((D.parent / f"{D.name}.cle.json").read_text())["numero"])
            if f.exists() or n < 2:
                continue
            F = [{"type": "image_url", "image_url": {"url": en_ligne(D / f"fiche_{i + 1}.jpg")}} for i in range(n)]
            L = [(F, i, j, k) for i in range(n) for j in range(n) if i != j for k in range(2)]
            C = np.zeros((2, n, n))
            for (_, i, j, k), x in zip(L, ex.map(une, L)):
                C[k, i, j] = x
            np.savez(f, memes=C[0], differents=C[1])
            print(D.name, n, "pièces", len(L), "questions", flush=True)


def avis(planches, reponses, groupes):
    """[groupes, groupes] : logit moyen des tirages que deux groupes soient de la même matière. NaN hors des groupes montrés."""
    L = []
    for D in planches:
        f, z = Path(reponses) / f"{D.name}.json", Path(reponses) / f"{D.name}.npz"
        if not f.exists() and not z.exists():
            continue
        c = json.loads((D.parent / f"{D.name}.cle.json").read_text())
        n = len(c["numero"])
        k = [c["numero"][str(i + 1)] for i in range(n)]
        if z.exists():  # `couples`, ou un modèle appris (`labo.vlm_apprendre repondre`) : déjà des cotes
            with np.load(z) as q:
                L_ = (q["memes"] + q["memes"].T - q["differents"] - q["differents"].T) / 4
        else:
            P = paires(json.loads(f.read_text()), n).clip(0.05, 0.95)
            L_ = np.log(P / (1 - P))
        G = np.full((groupes, groupes), np.nan)
        G[np.ix_(k, k)] = L_.clip(-3, 3)
        L.append(G)
    if not L:
        raise SystemExit("aucune réponse")
    return np.mean(L, 0)


def reunir_par_avis(U, aire):
    """Lot de chaque groupe : on réunit tant que l'avis moyen entre deux lots, pesé par l'aire, dit plutôt la même matière. Le zéro est celui du modèle, rien ne se règle."""
    W, lots = aire[:, None] * aire, [[i] for i in range(len(aire))]
    while len(lots) > 1:
        x, i, j = max(((W[np.ix_(p, q)] * U[np.ix_(p, q)]).sum() / W[np.ix_(p, q)].sum(), i, j) for i, p in enumerate(lots) for j, q in enumerate(lots) if i < j)
        if x <= 0:
            break
        lots[i] += lots.pop(j)
    h = np.zeros(len(aire), int)
    for k, p in enumerate(lots):
        h[p] = k
    return h


def avec_avis(M, brut, planches, reponses, poids, trame=None):
    """Le même objet, où l'avis du modèle s'ajoute à la cote entre les groupes prudents. Son logit est borné à 3 : avec un poids de 2 il ne renverse jamais une cote plus loin que 6 du zéro. Nos mesures gardent donc le dernier mot là où elles sont nettes (E255).

    `brut` : les mesures telles que `planches` les a lues. Le niveau de réunion se calcule avant, sur nos seuls avis."""
    g, _ = prudents(brut, trame)
    for D in planches:  # mêmes pièces que celles montrées au modèle
        assert json.loads((D.parent / f"{D.name}.cle.json").read_text())["groupe"] == g.tolist(), f"{D} : planches d'autres pièces"
    u = np.nan_to_num(avis(planches, reponses, int(g.max()) + 1))[np.ix_(g, g)] * (g[:, None] != g)
    return {**M, "T": M["T"] + poids * u * M["n"][:, None] * M["n"]}


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    s = p.add_subparsers(dest="faire", required=True)
    q = s.add_parser("planches")
    q.add_argument("mesures", type=Path)
    q.add_argument("objet", type=Path)
    q.add_argument("sortie", type=Path)
    q.add_argument("--trame", type=Path)
    q.add_argument("--tirage", type=int, default=0)
    q.add_argument("--sans_matiere", action="store_true")
    q.add_argument("--minimum", type=float, default=MINIMUM, help="part de la surface sous laquelle un groupe n'est pas montré. 0,001 : presque tout se montre, soixante groupes au plus (E257)")
    q.add_argument("--fiche", type=int, default=0, help="côté en pixels des vignettes d'une fiche par pièce, pour `couples`")
    q = s.add_parser("demander")
    q.add_argument("planches", type=Path, nargs="+")
    q.add_argument("--sortie", type=Path, required=True)
    q.add_argument("--serveur", default="http://localhost:8011/v1")
    q.add_argument("--modele", default="qwen")
    q.add_argument("--essais", type=int, default=4)
    q.add_argument("--jetons", type=int, default=16000)
    q.add_argument("--ensemble", type=int, default=8)
    q.add_argument("--agrandir", type=float, default=1.4, help="les planches agrandies avant l'envoi : un grain se lit mieux sur plus de jetons")
    q.add_argument("--effort", default="high", help="réflexion de Qwen4 : off, low, high, xhigh. Sans elle, rien ne va (E255)")
    q = s.add_parser("couples")
    q.add_argument("planches", type=Path, nargs="+")
    q.add_argument("--sortie", type=Path, required=True)
    q.add_argument("--serveur", default="http://localhost:8011/v1")
    q.add_argument("--modele", default="qwen")
    q.add_argument("--ensemble", type=int, default=24)
    a = p.parse_args()
    {"planches": planches, "demander": demander, "couples": couples}[a.faire](a)
