"""E256 : apprendre à un petit modèle de vision et langage ouvert à regrouper des pièces par matière, sur des scènes simulées à vérité exacte.

    python -m labo.vlm_apprendre voir <liste.json> <sortie> [--combien 4]                     quelques exemples, à regarder
    python -m labo.vlm_apprendre apprendre <liste.json> <sortie> --modele <dossier> [--pas 1500]
    python -m labo.vlm_apprendre repondre <planches...> --sortie <dossier> --modele base|appris [--tirages 16]              par un serveur : cluster/vlm_servir.sh qwen3vl8

Pourquoi : un modèle fort (Opus) regroupe bien nos pièces, les modèles ouverts bien moins (E255). Ils voient, mais ils ne savent pas quelle question on leur pose. Ici ils apprennent notre définition.
Un exemple : une vue d'une scène simulée, découpée en pièces par matière et par couleur, aux mêmes planches que `labo.vlm`. Les pièces sont recoloriées au hasard, avec des couleurs partagées entre matières :
la couleur ne dit donc plus rien. La réponse est une lettre par pièce, sans réflexion. La lecture tire plusieurs réponses : la part où deux pièces ont la même lettre est leur probabilité.
Rien de réel, aucun objet de `dev2`, `dev3`, du banc ni du juge n'entre ici.
"""

import argparse
import io
import json
import re
import time
import zlib
from pathlib import Path

import numpy as np
import torch
from PIL import Image, ImageDraw
from scipy import ndimage

from labo.vlm import CONSIGNE, carre, centre, contours, police

T, PAR_FEUILLE, MAX_PIECES, MINIMUM = 236, 6, 16, 0.006
LETTRES = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
REPONSE = """Return only one line: for each piece in order, its number, a colon and the letter of its material. Letters follow the order of first appearance. Example for five pieces: 1:A 2:B 3:A 4:C 5:B"""


def question(n):
    return CONSIGNE.format(n=n).split("Return only this JSON:")[0] + REPONSE


def ligne(lettres):
    """La réponse écrite : lettres dans l'ordre d'apparition."""
    vu = {}
    return " ".join(f"{i}:{LETTRES[vu.setdefault(x, len(vu)) % 26]}" for i, x in enumerate(lettres, 1))


def lire_ligne(t, n):
    """Lettres de la réponse, ou rien si un numéro manque."""
    d = {int(a): b for a, b in re.findall(r"(\d+)\s*:\s*([A-Z])", t)}
    return [d[i] for i in range(1, n + 1)] if all(i in d for i in range(1, n + 1)) else None


def pieces_de(m, base, h):
    """[H, W] pièce de chaque pixel (-1 dehors), et la matière de chaque pièce. Une matière se coupe par couleur et par morceau."""
    from scipy.cluster.vq import kmeans2

    dans = m > 0
    c = base[dans].astype(np.float32) + 8
    c = np.concatenate([c[:, :2] / c.sum(1, keepdims=True) * 3, c.mean(1, keepdims=True) / 255], 1)
    k = int(h.integers(1, 6))
    coul = np.zeros(m.shape, np.int32)
    coul[dans] = kmeans2(c[:, :3], k, minit="++", seed=int(h.integers(1 << 30)))[1] if k > 1 else 0
    coul = ndimage.median_filter(coul, 9)
    p, mat, total = np.full(m.shape, -1, np.int32), [], dans.sum()
    for j in np.unique(m[dans]):
        for q in range(k):
            a, n = ndimage.label((m == j) & (coul == q))
            if h.random() < 0.4:
                a, n = (a > 0).astype(np.int32), 1
            t = np.bincount(a.ravel(), minlength=n + 1)
            for i in range(1, n + 1):
                if t[i] >= MINIMUM * total and centre(a == i)[0] >= 5:
                    p[a == i] = len(mat)
                    mat.append(int(j))
    if len(mat) > MAX_PIECES:
        garde = h.permutation(len(mat))[:MAX_PIECES]
        q = np.full(len(mat) + 1, -1)
        q[garde] = np.arange(MAX_PIECES)
        p, mat = q[p], [mat[i] for i in garde]
    return p, mat


def recolorier(images, p, mat, metaux, h):
    """Chaque pièce non métallique prend, une fois sur deux, une couleur tirée d'une courte palette commune à tout l'objet : même matière en deux couleurs, et deux matières de même couleur."""
    lin = [(x.astype(np.float32) / 255) ** 2.2 for x in images]
    palette = h.uniform(0.05, 0.75, (int(h.integers(1, 4)), 3))
    if h.random() < 0.5:
        palette = palette.mean(1, keepdims=True) * h.uniform(0.9, 1.1, palette.shape)  # des blancs, des gris et des noirs, comme sur une chaussure
    part = h.choice([0.0, 0.5, 1.0])
    for i, j in enumerate(mat):
        if j in metaux or h.random() >= part:
            continue
        a = p == i
        g = palette[h.integers(len(palette))] / np.maximum(lin[0][a].mean(0), 0.01)
        for x in lin:
            y = x[a]
            clair = np.median(y, 0)
            x[a] = np.where(y > 2.5 * clair + 0.05, y - clair + clair * g, y * g)  # un reflet garde la couleur de la lampe
    return [(255 * np.clip(x, 0, 1) ** (1 / 2.2)).astype(np.uint8) for x in lin]


def planche(images, relief, p, ordre):
    """Les images d'une vue, aux formats de `labo.vlm.planches`. `ordre[k]` : la pièce du numéro k + 1."""
    base = images[0]
    numero = {int(q): k + 1 for k, q in enumerate(ordre)}
    ys, xs = np.nonzero(p >= 0)
    s = slice(max(0, ys.min() - 6), ys.max() + 7), slice(max(0, xs.min() - 6), xs.max() + 7)
    e = 760 / max(base[s].shape[:2])
    t = (round(base[s].shape[1] * e), round(base[s].shape[0] * e))
    nue = Image.fromarray(base[s]).resize(t, Image.LANCZOS)
    mm = np.asarray(Image.fromarray(p[s].astype(np.int32), "I").resize(t, Image.NEAREST))
    x = np.asarray(nue).copy()
    x[contours(mm)] = (255, 230, 0)
    marque = Image.fromarray(x)
    d = ImageDraw.Draw(marque)
    for q, n in numero.items():
        r, y0, x0 = centre(mm == q)
        if r >= 4:
            d.text((x0, y0), str(n), font=police(int(np.clip(1.1 * r, 13, 26))), fill=(255, 255, 255), stroke_width=3, stroke_fill=(200, 0, 0), anchor="mm")
    v = Image.new("RGB", (1540, t[1] + 20), (128, 128, 128))
    v.paste(nue, (0, 10)), v.paste(marque, (775, 10))
    lignes = []
    for n, q in enumerate(ordre, 1):
        r, y, x = centre(p == q)
        L = Image.new("RGB", (70 + 6 * (T + 4), T + 4), (30, 30, 30))
        ImageDraw.Draw(L).text((35, T // 2), str(n), font=police(34), fill=(255, 255, 255), anchor="mm")
        ctx = base.copy()
        ctx[contours(np.where(p == q, 1, 0))] = (255, 0, 0)
        L.paste(carre(ctx, y, x, max(60, min(3.2 * r + 40, 0.5 * max(base.shape[:2]))), T), (70, 2))
        z = float(np.clip(1.15 * r, 22, 70))
        for j, im in enumerate((*images, relief), 1):
            L.paste(carre(im, y, x, z, T), (70 + j * (T + 4), 2))
        lignes.append(L)
    F = []
    for k in range(0, len(lignes), PAR_FEUILLE):
        q = lignes[k:k + PAR_FEUILLE]
        f = Image.new("RGB", (q[0].width, sum(a.height for a in q)), (30, 30, 30))
        [f.paste(a, (0, j * a.height)) for j, a in enumerate(q)]
        F.append(f)
    return [v, *F]


def exemple(x, graine):
    """(images, question, réponse) d'une lecture simulée, ou rien si elle n'a pas au moins trois pièces."""
    from labo.tete_fine import relief_de

    h = np.random.default_rng(graine)
    with np.load(x["fichier"]) as z:
        m = z["m"].astype(np.int32)
        k = sorted((k for k in z.files if re.fullmatch(r"i\d+", k)), key=lambda k: int(k[1:]))
        k = [k[0], *h.permutation(k[1:])[:3]]
        if len(k) < 4:
            return None
        images = [np.asarray(Image.open(io.BytesIO(z[q].tobytes())).convert("RGB")) for q in k]
    p, mat = pieces_de(m, images[0], h)
    if len(mat) < 3:
        return None
    images = recolorier(images, p, mat, set(x.get("metaux", [])), h)
    r = relief_de(Path(x["fichier"]))
    if r is None:
        return None
    r = r.float().numpy()
    g = np.where(m > 0, 255 * np.clip(0.5 - 0.9 * 0.7 * (r[0] + r[1]), 0, 1), 128).astype(np.uint8)[..., None].repeat(3, -1)
    ordre = h.permutation(len(mat))
    return planche(images, g, p, ordre), question(len(mat)), ligne([mat[i] for i in ordre])


class Exemples(torch.utils.data.Dataset):
    def __init__(self, liste, n, graine):
        self.liste, self.n, self.graine = liste, n, graine

    def __len__(self):
        return self.n

    def __getitem__(self, i):
        for e in range(50):
            h = np.random.default_rng((self.graine, i, e))
            x = exemple(self.liste[int(h.integers(len(self.liste)))], (self.graine, i, e))
            if x is not None:
                return x
        raise RuntimeError("aucun exemple")


def conversation(images, texte):
    return [{"role": "user", "content": [*({"type": "image", "image": im} for im in images), {"type": "text", "text": texte}]}]


def ouvrir(modele):
    from transformers import AutoModelForImageTextToText, AutoProcessor

    return AutoProcessor.from_pretrained(modele), AutoModelForImageTextToText.from_pretrained(modele, dtype=torch.bfloat16, attn_implementation="sdpa").cuda()


def apprendre(a):
    from peft import LoraConfig, PeftModel, get_peft_model

    proc, M = ouvrir(a.modele)
    M = PeftModel.from_pretrained(M, a.depart, is_trainable=True) if a.depart else get_peft_model(M, LoraConfig(r=a.rang, lora_alpha=2 * a.rang, lora_dropout=0.05, target_modules=r".*language_model.*\.(q_proj|k_proj|v_proj|o_proj|up_proj|down_proj|gate_proj)"))
    M.print_trainable_parameters()
    M.gradient_checkpointing_enable(gradient_checkpointing_kwargs={"use_reentrant": False})
    M.enable_input_require_grads()
    liste = [x for x in json.loads(a.liste.read_text()) if x["matieres"] > 1 or zlib.crc32(x["id"].encode()) % 4 == 0]
    print(len(liste), "lectures", flush=True)
    D = torch.utils.data.DataLoader(Exemples(liste, a.pas * a.lot, a.graine), batch_size=None, num_workers=a.ouvriers, prefetch_factor=4)
    P = [p for p in M.parameters() if p.requires_grad]
    opt = torch.optim.AdamW(P, lr=a.taux, weight_decay=0.01)
    t0, L, M_ = time.time(), [], M.train()
    for i, (images, q, r) in enumerate(D):
        c = conversation(images, q)
        avant = proc.apply_chat_template(c, add_generation_prompt=True, tokenize=True, return_dict=True, return_tensors="pt")["input_ids"].shape[1]
        e = proc.apply_chat_template([*c, {"role": "assistant", "content": [{"type": "text", "text": r}]}], tokenize=True, return_dict=True, return_tensors="pt").to("cuda")
        but = e["input_ids"].clone()
        but[:, :avant] = -100
        perte = M_(**e, labels=but).loss
        (perte / a.lot).backward()
        L.append(float(perte.detach()))
        if (i + 1) % a.lot == 0:
            n = (i + 1) // a.lot
            for g in opt.param_groups:
                g["lr"] = a.taux * min(1, n / 20) * max(0.05, 0.5 * (1 + np.cos(np.pi * n / a.pas)))
            torch.nn.utils.clip_grad_norm_(P, 1.0)
            opt.step(), opt.zero_grad(set_to_none=True)
            if n % 10 == 0:
                print(json.dumps({"pas": n, "sur": a.pas, "perte": round(float(np.mean(L[-10 * a.lot:])), 4), "secondes": round(time.time() - t0), "jetons": e["input_ids"].shape[1], "go": round(torch.cuda.max_memory_allocated() / 1e9, 1)}), flush=True)
            if n % 100 == 0 or n == a.pas:
                M.save_pretrained(a.sortie)


def probabilites(textes, n):
    """Cote [n, n] que deux pièces aient la même lettre, d'après les réponses lisibles, ou rien."""
    R = [x for x in (lire_ligne(t, n) for t in textes) if x]
    if not R:
        return None, 0
    R = np.array([[LETTRES.index(c) for c in x] for x in R])
    q = ((R[:, :, None] == R[:, None]).sum(0) + 0.5) / (len(R) + 1)
    return np.log(q / (1 - q)), len(R)


def repondre(a):
    """Par un serveur vLLM : les tirages d'un objet partagent la lecture de ses images."""
    import urllib.request
    from concurrent.futures import ThreadPoolExecutor

    from labo.vlm import en_ligne

    a.sortie.mkdir(parents=True, exist_ok=True)

    def un(D):
        f, n = a.sortie / f"{D.name}.npz", len(json.loads((D.parent / f"{D.name}.cle.json").read_text())["numero"])
        if f.exists() or n < 2:
            return
        c = [*({"type": "image_url", "image_url": {"url": en_ligne(x)}} for x in (*sorted(D.glob("vues_*.jpg")), *sorted(D.glob("details_*.jpg")))), {"type": "text", "text": question(n)}]
        q = {"model": a.modele, "messages": [{"role": "user", "content": c}], "temperature": 1.0, "top_p": 1.0, "n": a.tirages, "seed": 0, "max_tokens": 8 * n + 20}
        r = urllib.request.Request(f"{a.serveur}/chat/completions", json.dumps(q).encode(), {"Content-Type": "application/json"})
        for _ in range(120):  # le serveur met quelques minutes à démarrer
            try:
                urllib.request.urlopen(a.serveur.rsplit("/v1", 1)[0] + "/health", timeout=5)
                break
            except OSError:
                time.sleep(5)
        t = [x["message"]["content"] or "" for x in json.load(urllib.request.urlopen(r, timeout=900))["choices"]]
        c, lus = probabilites(t, n)
        if c is None:
            print(D.name, "aucune réponse lisible :", repr(t[0][:120]), flush=True)
            return
        np.savez(f, memes=c, differents=-c)
        print(D.name, n, "pièces", lus, "réponses :", t[0][:150], flush=True)

    with ThreadPoolExecutor(4) as ex:
        list(ex.map(un, a.planches))


def voir(a):
    a.sortie.mkdir(parents=True, exist_ok=True)
    liste = json.loads(a.liste.read_text())
    for i in range(a.combien):
        images, q, r = Exemples(liste, a.combien, a.graine)[i]
        [im.save(a.sortie / f"{i}_{j}.jpg", quality=88) for j, im in enumerate(images)]
        print(i, r)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    s = p.add_subparsers(dest="faire", required=True)
    q = s.add_parser("voir")
    q.add_argument("liste", type=Path)
    q.add_argument("sortie", type=Path)
    q.add_argument("--combien", type=int, default=4)
    q.add_argument("--graine", type=int, default=256)
    q = s.add_parser("apprendre")
    q.add_argument("liste", type=Path)
    q.add_argument("sortie", type=Path)
    q.add_argument("--modele", required=True)
    q.add_argument("--depart", type=Path, help="un adaptateur à prolonger")
    q.add_argument("--pas", type=int, default=1500)
    q.add_argument("--lot", type=int, default=4)
    q.add_argument("--taux", type=float, default=1e-4)
    q.add_argument("--rang", type=int, default=16)
    q.add_argument("--graine", type=int, default=256)
    q.add_argument("--ouvriers", type=int, default=5)
    q = s.add_parser("repondre")
    q.add_argument("planches", type=Path, nargs="+")
    q.add_argument("--sortie", type=Path, required=True)
    q.add_argument("--serveur", default="http://localhost:8011/v1")
    q.add_argument("--modele", required=True, help="nom servi : `base` pour le témoin, `appris` pour l'adaptateur (cluster/vlm_servir.sh qwen3vl8)")
    q.add_argument("--tirages", type=int, default=16)
    a = p.parse_args()
    {"voir": voir, "apprendre": apprendre, "repondre": repondre}[a.faire](a)
