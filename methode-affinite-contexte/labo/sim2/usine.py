"""L'usine à scènes : une graine donne une scène complète au format 2, avec sa vérité exacte. Le traceur et Blender lisent la même.

    from labo.sim2.usine import Ressources, fabriquer
    desc, geo = fabriquer(graine, Ressources("~/s"))

Une scène, c'est une famille (`FAMILLES`), une géométrie découpée en pièces, des substances séparables deux à deux (`matieres.py`), un état par matière, des couleurs qui ne disent rien de la
matière, un dispositif et une prise de vue. Tout sort de la graine, des fichiers de `Ressources` et du code : une scène se garde donc en une ligne (`recette`).
"""

import copy
import functools
import json
import math
import random
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import torch

from affinite_contexte.geometrie_sim import Forme
from affinite_contexte.maillages import lire_glb
from affinite_contexte.simulateur import _dispositif, _regard
from labo.sim2 import matieres as M
from labo.trace.fabriquer import cavites, decouper, distance_aretes, mailler

# Famille : (poids, thème des substances, d'où vient la forme)
FAMILLES = {
    "chaussure_scan": (9, None, "chaussure"),       # pièces suivies sur la couleur du scan
    "chaussure_patron": (11, None, "chaussure"),    # panneaux de cordonnerie tracés sans regarder la couleur
    "chaussure_neuve": (10, None, "chaussure"),     # forme entièrement procédurale
    "objet_usage": (12, "usage", "modele"),
    "metal_assemble": (8, "metal", "modele"),       # le métal qui se reflète dans son voisin
    "cuisine": (8, "cuisine", "modele"),
    "recipient": (7, "cuisine", "recipient"),       # une matière, ou une autre à l'intérieur : paires jumelles
    "textile": (8, "textile", "modele"),
    "jouet": (6, "jouet", "modele"),                # une matière en plusieurs couleurs
    "petites_pieces": (6, "usage", "modele"),       # visserie, liserés, treillis
    "bibelot": (6, "tout", "modele"),               # une seule matière décorée, usée ou salie
    "bois_meuble": (4, "bois", "modele"),
    "pierre_galet": (4, "pierre", "forme"),
    "nature_morte": (6, "tout", "groupe"),          # plusieurs objets qui se touchent et s'éclairent
    "echantillons": (5, "tout", "plaque"),          # des matières côte à côte sur une surface bombée
    "forme_abstraite": (5, "tout", "forme"),
}
CATEGORIES = {
    "usage": "camera binoculars lamp telephone headset microphone clock alarm_clock flashlight iron_(for_clothing) hair_dryer remote_control calculator stapler_(stapling_machine) tape_(sticky_cloth_or_paper) "
             "tape_measure screwdriver hammer power_shovel drill padlock key wallet lighter pen pencil scissors toothbrush razorblade comb hairbrush bottle thermos_bottle water_bottle can fan radio_receiver "
             "speaker_(stero_equipment) television_camera typewriter sewing_machine vacuum_cleaner toaster coffee_maker kettle blender mouse_(computer_equipment) joystick gun helmet goggles sunglasses watch".split(),
    "metal": "wrench faucet padlock trophy_cup candlestick bell teakettle kettle corkscrew lantern chalice doorknob key knife fork spoon ladle can_opener pan_(for_cooking) saucepan frying_pan sword dagger axe anvil "
             "kitchen_sink bolt nut_(hardware) gear bullet_train medal coin crown ring bracelet necklace belt_buckle hinge pliers handcuff cylinder fire_hydrant propeller motor".split(),
    "cuisine": "bowl mug cup teacup teapot plate saucer pitcher_(vessel_for_liquid) vase pot jar bottle cooking_utensil salad_plate saltshaker pepper_mill sugar_bowl coffeepot wineglass tray egg_cup cruet butter "
               "tankard cookie_jar flowerpot urn ashtray sauce_boat".split(),
    "textile": "backpack handbag suitcase hat cap_(headwear) cushion pillow teddy_bear doll glove mitten sock scarf tote_bag beanbag pouch wallet purse jacket coat shirt sweater boxing_glove baseball_glove cowboy_hat "
               "helmet saddlebag slipper_(footwear) sofa armchair ottoman blanket towel".split(),
    "jouet": "toy figurine doll teddy_bear car_(automobile) toy train_(railroad_vehicle) dinosaur robot boat airplane truck duck penguin elephant horse lion rubber_duck domino checkerboard dice game_board puppet gnome "
             "snowman pinwheel yo-yo tricycle kite".split(),
    "bois": "chair stool table desk cabinet drawer dresser rocking_chair bookcase violin guitar drum_(musical_instrument) banjo clock wooden_spoon rolling_pin chopping_board birdhouse barrel crate basket wagon_wheel "
            "mallet baseball_bat pipe chess_board ladle".split(),
    "tout": "figurine statue_(sculpture) mask owl cat dog frog shell seashell skull pumpkin apple pear bust_(sculpture) vase bird fish turtle gargoyle pinecone egg lemon mushroom pineapple bell_pepper crab snail".split(),
}
# Loi v2 : les anciennes familles gardent 60 % des scènes, 40 % sont faites de vraies pièces (`pieces.py`, `habillage.py`), dont 10 % sur les configurations que nous ratons
FAMILLES_V2 = {k: (0.6 * 100 * p / sum(x for x, *_ in FAMILLES.values()), t, o) for k, (p, t, o) in FAMILLES.items()} | {
    "pieces_usage": (8, "usage", "pieces"), "pieces_metal": (4, "metal", "pieces"), "pieces_cuisine": (5, "cuisine", "pieces"), "pieces_jouet": (4, "jouet", "pieces"),
    "pieces_textile": (3, "textile", "pieces"), "pieces_tout": (4, "tout", "pieces"),
    "poignee": (3, "metal", "pieces"),              # grand corps métallique et poignée en plastique noir mat
    "laiton": (1.5, "metal", "pieces"),             # petite pièce de laiton sur aluminium
    "bronze_peint": (1.5, "tout", "pieces"),        # statue de bronze peinte par endroits
    "plastiques": (1.5, "jouet", "pieces"),         # plastique brillant contre plastique mat, même couleur
    "blancs": (1.5, "textile", "pieces"),           # tissu, cuir et caoutchouc blancs
    "socle_figurine": (3, "tout", "pieces"),        # statuette patinée, métal nu aux arêtes, sur un bloc
}
# Loi v3 (E100) : ni chaussure, ni statue, ni recette conçue d'après un objet annoté. Deux matières aux reflets proches coexistent dès qu'un indice visible les distingue
FAMILLES_V3 = {k: (p, *FAMILLES_V2[k][1:]) for k, p in {
    "objet_usage": 9, "metal_assemble": 6, "cuisine": 6, "recipient": 4, "textile": 8, "jouet": 5, "petites_pieces": 4, "bibelot": 3, "bois_meuble": 4, "pierre_galet": 2, "nature_morte": 5,
    "echantillons": 6, "forme_abstraite": 3, "pieces_usage": 9, "pieces_metal": 6, "pieces_cuisine": 6, "pieces_jouet": 5, "pieces_textile": 7, "pieces_tout": 9, "plastiques": 1}.items()}
# Loi v4 (E145) : la loi v3, et six scènes sur dix sont une chaussure. Permise depuis le 2026-12-29, une fois la preuve lue sur `sneakers`
FAMILLES_V4 = {k: (0.4 * p, t, o) for k, (p, t, o) in FAMILLES_V3.items()} | {k: (p, None, "chaussure") for k, p in {"chaussure_scan": 12, "chaussure_patron": 16, "chaussure_neuve": 14, "chaussure_vraie": 18}.items()}
# Catégories trop proches de `moka_pot`, `minotaur`, `buddha` et `sneakers`
INTERDITES = {"coffee_maker", "coffeepot", "statue_(sculpture)", "bust_(sculpture)", "sculpture", "gargoyle", "figurine", "gravestone", "bull", "shoe", "boot", "ski_boot", "arctic_(type_of_shoe)", "running_shoe"}
RECETTES = {"poignee", "laiton", "bronze_peint", "plastiques", "blancs"}
# Catégories LVIS où puiser en priorité, par famille à vraies pièces
PIECES = {
    "pieces_usage": CATEGORIES["usage"] + "wrench pliers axe shovel saw lock hearing_aid earphone speaker_(stero_equipment) computer_keyboard electric_shaver".split(),
    "pieces_metal": CATEGORIES["metal"], "pieces_cuisine": CATEGORIES["cuisine"] + CATEGORIES["usage"][-30:], "pieces_jouet": CATEGORIES["jouet"],
    "pieces_textile": CATEGORIES["textile"] + ["shoe", "boot"], "pieces_tout": (),
    "poignee": "pan_(for_cooking) saucepan frying_pan kettle teakettle coffee_maker coffeepot pot knife screwdriver hammer flashlight thermos_bottle pitcher_(vessel_for_liquid) iron_(for_clothing) pepper_mill blender toaster".split(),
    "laiton": "faucet lamp lantern candlestick candle_holder key bell doorknob padlock trumpet telephone clock alarm_clock chandelier saxophone french_horn".split(),
    "bronze_peint": "statue_(sculpture) bust_(sculpture) figurine gargoyle horse elephant lion owl frog dog cat".split(),
    "plastiques": CATEGORIES["usage"] + CATEGORIES["jouet"], "blancs": "shoe boot backpack handbag glove hat cap_(headwear) suitcase helmet tote_bag slipper_(footwear) baseball_glove boxing_glove".split(),
    "socle_figurine": "figurine statue_(sculpture) bust_(sculpture) toy rubber_duck duck elephant horse lion dinosaur robot owl gnome".split(),
}
RESERVE = (12_000, 20_000)  # scènes du réseau qui lit l'avis d'une tête (loi v4) : d'autres modèles de chaussures que ceux de la tête
# Loi v5 (E155) : la loi v4, où une même matière moulée est nervurée ici et lisse là
# Loi v6 (E190) : la loi v4 sans chaussures ni recettes d'habillage, où deux ou trois matières voisines cohabitent toujours (`matieres.voisines`)
# Loi v7 (E216) : la loi v6 où les voisines sont lisses et de la même couleur, parfois de deux couleurs croisées avec les matières. Seul l'éclat donne la réponse
FAMILLES_V6 = {"objet_usage": (10, "usage", "modele"), "metal_assemble": (8, "metal", "modele"), "cuisine": (6, "cuisine", "modele"), "textile": (5, "textile", "modele"), "petites_pieces": (5, "usage", "modele"),
               "nature_morte": (6, "tout", "groupe"), "echantillons": (7, "tout", "plaque"), "forme_abstraite": (6, "tout", "forme")}
FIN = 1300  # pixels au plus dans le diamètre d'une chaussure (loi v4)
VUES = ([4, 5, 6, 8, 12, 16, 24, 32], [0.06, 0.05, 0.09, 0.5, 0.12, 0.08, 0.06, 0.04])


class Ressources:
    """Où trouver les modèles, les chaussures et les textures. Les listes sont triées : le tirage ne dépend pas du disque."""

    def __init__(self, racine="~/s", controle=False):
        self.racine, self.controle = Path(racine).expanduser(), controle
        self.glb, self.chaussures = self.racine / "glb", self.racine / "chaussures"
        fiches = json.loads((self.glb / "modeles.json").read_text(encoding="utf-8"))
        self.fiches = {u: m for u, m in sorted(fiches.items()) if u.startswith("f") == controle}  # un modèle sur seize ne sert qu'au contrôle
        self.par_categorie, self.tous = {}, list(self.fiches)
        for u, m in self.fiches.items():
            self.par_categorie.setdefault(m["categorie"], []).append(u)
        v = self.racine / "chaussures_vraies"  # modèles à vraies pièces (`texverse.py`), s'ils sont là
        self.vraies = v if (v / "modeles.json").exists() else None
        self.pieces, f = self.racine / "pieces", self.racine / "pieces/modeles.json"
        fiches = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
        self.fiches_pieces = {u: m for u, m in sorted(fiches.items()) if u.startswith("f") == controle}
        self.pieces_par_categorie = {}
        for u, m in self.fiches_pieces.items():
            self.pieces_par_categorie.setdefault(m["categorie"], []).append(u)

    def sans_interdites(self):
        """Les mêmes modèles, sans les catégories trop proches des objets annotés."""
        if not hasattr(self, "_v3"):
            r = copy.copy(self)
            for liste, par in (("fiches", "par_categorie"), ("fiches_pieces", "pieces_par_categorie")):
                setattr(r, liste, {u: m for u, m in getattr(self, liste).items() if m["categorie"] not in INTERDITES})
                setattr(r, par, {c: u for c, u in getattr(self, par).items() if c not in INTERDITES})
            r.tous = list(r.fiches)
            self._v3 = r
        return self._v3

    def piece(self, alea, famille):
        cats = [c for c in dict.fromkeys(PIECES[famille]) if c in self.pieces_par_categorie]
        if not cats or alea.random() < 0.25:
            return alea.choice(list(self.fiches_pieces))
        u = [u for c in cats for u in self.pieces_par_categorie[c]]  # à parts égales entre modèles, pas entre catégories : certaines n'en ont que deux
        return alea.choice(u)

    def modele(self, alea, theme):
        cats = [c for c in dict.fromkeys(CATEGORIES.get(theme, ())) if c in self.par_categorie]
        if not cats or alea.random() < 0.65:  # le plus souvent n'importe quel modèle, sinon quelques centaines de formes reviendraient sans cesse
            return alea.choice(self.tous)
        return alea.choice(self.par_categorie[alea.choice(cats)])


# ------------------------------------------------------------------------------------------------ géométrie

def normales(v, f):
    n = np.zeros_like(v, dtype=np.float64)
    c = np.cross(v[f[:, 1]] - v[f[:, 0]], v[f[:, 2]] - v[f[:, 0]])
    for j in range(3):
        for k in range(3):
            n[:, k] += np.bincount(f[:, j], c[:, k], len(v))
    return n / np.linalg.norm(n, axis=1, keepdims=True).clip(1e-20)


def de_modele(alea, res, theme, taille, faces_max=260_000):
    for _ in range(40):
        u = res.modele(alea, theme)
        try:
            v, f, n, piece = lire_glb(res.glb / res.fiches[u]["chemin"], alea, alea.random() < 0.5)
        except Exception:
            continue
        if (m := placer_modele(alea, v, f, n, piece, taille, faces_max)) is not None:
            m.source, m.licence = u, res.fiches[u]["licence"]
            return m
    raise RuntimeError("aucun modèle")


def placer_modele(alea, v, f, n, piece, taille, faces_max):
    """Centre le modèle, le met à la taille voulue, le tourne et l'étire. Rien s'il est trop grand ou dégénéré."""
    if not 300 <= len(f) <= 220_000 or not np.isfinite(v).all():
        return None
    c = (v.min(0) + v.max(0)) / 2
    r = np.linalg.norm(v - c, axis=1).max()
    if not r > 0:
        return None
    v = (v - c) * (1.25 * taille / r)
    a = alea.uniform(0, 2 * math.pi)
    R = np.array([[math.cos(a), -math.sin(a), 0], [math.sin(a), math.cos(a), 0], [0, 0, 1.0]])
    if alea.random() < 0.3:  # couché ou penché
        b = alea.choice([math.pi / 2, math.pi / 2, alea.uniform(0.2, 1.4)])
        R = np.array([[1, 0, 0], [0, math.cos(b), -math.sin(b)], [0, math.sin(b), math.cos(b)]]) @ R
    e = np.array([math.exp(alea.uniform(-0.3, 0.3)) for _ in range(3)])  # étiré : le même modèle ne revient jamais deux fois pareil
    v, n = (v * e) @ R.T, (n / e) @ R.T
    n /= np.linalg.norm(n, axis=1, keepdims=True).clip(1e-9)
    v, f, n, piece = decouper(v, f, n, piece, max(2.0, taille / 28))  # les limites se coupent à part : ces faces ne portent que des variations lentes
    if len(f) <= faces_max:
        return SimpleNamespace(v=v, f=f, n=n, piece=piece, forme=None)


def de_pieces(alea, res, famille, taille, faces_max=260_000):
    """Un modèle à vraies pièces : `piece` suit les nœuds nommés, `slot` les emplacements de matière, `infos` dit ce que le modèle en sait."""
    from labo.sim2.pieces import lire_pieces

    for _ in range(40):
        u = res.piece(alea, famille)
        try:
            v, f, n, piece, slot, _ = lire_pieces(res.pieces / res.fiches_pieces[u]["chemin"])
        except Exception:
            continue
        de_piece = np.zeros(int(piece.max()) + 1, int)
        de_piece[piece] = slot
        if (m := placer_modele(alea, v, f, n, piece, taille, faces_max)) is not None:
            m.slot, m.infos = de_piece[m.piece], res.fiches_pieces[u]["emplacements"]
            m.source, m.licence = u, res.fiches_pieces[u]["licence"]
            return m
    raise RuntimeError("aucun modèle à pièces")


def socle(m, alea, taille):
    """Un socle rond ou carré sous l'objet : une pièce et un emplacement de matière de plus. Rend la hauteur de son dessus."""
    bas = float(m.v[:, 2].min())
    r = float(np.quantile(np.linalg.norm(m.v[:, :2], axis=1), 0.98)) * alea.uniform(0.6, 1.1)
    h, n = taille * alea.uniform(0.1, 0.35), alea.choice([4, 6, 64, 64, 64])
    a = alea.uniform(0, 6.28) + 2 * math.pi * np.arange(n + 1) / n
    rond = np.stack([np.cos(a), np.sin(a)], 1) * r
    haut, z0 = bas + 0.01 * taille, bas - h  # l'objet s'enfonce à peine dans le socle
    v, f, nn = [], [], []

    def face(points, normale):
        k = sum(len(x) for x in v)
        v.append(np.asarray(points, float)), nn.append(np.tile(normale, (len(points), 1)))
        f.extend([(k, k + i, k + i + 1) for i in range(1, len(points) - 1)])

    face([[*p, haut] for p in rond[:-1]], (0, 0, 1.0))
    for i in range(n):
        c = (a[i] + a[i + 1]) / 2
        face([[*rond[i], z0], [*rond[i + 1], z0], [*rond[i + 1], haut], [*rond[i], haut]], (math.cos(c), math.sin(c), 0))
    v, f, nn = np.vstack(v), np.array(f), np.vstack(nn)
    v, f, nn, _ = decouper(v, f, nn, np.zeros(len(f), int), max(2.0, taille / 28))
    n_slot, n_piece = len(m.infos), int(m.piece.max()) + 1
    m.f = np.vstack([m.f, f + len(m.v)])
    m.v, m.n = np.vstack([m.v, v]), np.vstack([m.n, nn])
    m.piece = np.concatenate([m.piece, np.full(len(f), n_piece)])
    m.slot = np.concatenate([m.slot, np.full(len(f), n_slot)])
    m.infos = m.infos + [{"nom": "socle"}]
    return haut


def user_aretes(m, alea, h, taille, haut, metal):
    """Le métal à nu sur les parties saillantes de la statuette, au-dessus du socle : une limite irrégulière, qui suit la forme."""
    from scipy.spatial import cKDTree

    k = courbure(m)
    ici = m.v[:, 2] > haut + 0.3
    if ici.sum() < 100:
        return
    saillant = m.v[ici & (k > max(float(np.quantile(k[ici], alea.uniform(0.82, 0.96))), 0.02))]
    if len(saillant) < 8:
        return
    arbre, e, b = cKDTree(saillant), math.exp(alea.uniform(math.log(0.6), math.log(0.05 * taille))), bruit(h, alea.uniform(4, 25))
    poser(m, "mat", lambda x: np.where(x[:, 2] > haut + 0.3, e * (1 + 0.8 * b(x)) - np.minimum(arbre.query(x, distance_upper_bound=4 * e)[0], 4 * e), -1.0), metal)


def de_forme(alea, g, creux=False, galet=False, n=150):
    for _ in range(200):
        forme = Forme(alea, g, "cpu")
        if creux and not (forme.genre == "revolution" and forme.pieces[0][3][2] > 0):
            continue
        if galet and forme.genre not in ("bosse", "polyedre", "plat"):
            continue
        m = mailler(forme, n)
        if m is None or len(m[1]) > 260_000:
            continue
        v, f, _ = m
        v = v.astype(np.float64)
        return SimpleNamespace(v=v, f=f, n=normales(v, f), piece=forme.piece(torch.as_tensor(v[f].mean(1), dtype=torch.float32)).numpy(), source=forme.genre, licence="CC0-1.0", forme=forme)
    raise RuntimeError("aucune forme")


def de_plaque(alea, h):
    """Une plaque bombée ou ondulée, découpée en échantillons : grille, bandes ou cellules."""
    n, L = 330, alea.uniform(90, 200)
    u = np.linspace(-0.5, 0.5, n) * L
    X, Y = np.meshgrid(u, u * alea.uniform(0.6, 1.0), indexing="ij")
    z = -((X / L) ** 2 + (Y / L) ** 2) * L * alea.uniform(0.2, 1.3)
    for _ in range(alea.randint(0, 4)):
        k = h.normal(size=2) * 2 * math.pi / L * alea.uniform(0.8, 3)
        z = z + alea.uniform(0.01, 0.045) * L * np.cos(k[0] * X + k[1] * Y + alea.uniform(0, 6.28))
    v = np.stack([X, Y, z], -1).reshape(-1, 3)
    i = np.arange(n * n).reshape(n, n)
    a, b, c, d = i[:-1, :-1].ravel(), i[1:, :-1].ravel(), i[1:, 1:].ravel(), i[:-1, 1:].ravel()
    f = np.concatenate([np.stack([a, b, c], 1), np.stack([a, c, d], 1)])
    m = SimpleNamespace(v=v, f=f, n=normales(v, f), piece=np.zeros(len(f), int), source="plaque", licence="CC0-1.0", forme=None)
    return couper_en_cellules(m, alea, h, L)


def couper_en_cellules(m, alea, h, L):
    genre = alea.choice(["grille", "bandes", "cellules", "cellules"])
    k = alea.randint(2, 4)
    if genre == "cellules":
        S = h.uniform(-0.5, 0.5, (alea.randint(4, 14), 2)) * L
        for i in range(len(S)):
            for j in range(i):
                w = S[i] - S[j]
                couper(m, lambda x: (x[:, :2] - (S[i] + S[j]) / 2) @ w / np.linalg.norm(w))
        c = m.v[m.f].mean(1)
        m.piece = np.linalg.norm(c[:, None, :2] - S[None], axis=2).argmin(1)
    else:
        t = np.linspace(-0.5, 0.5, k + 1)[1:-1] * L * 0.9
        axes = (0,) if genre == "bandes" else (0, 1)
        for ax in axes:
            for x0 in t:
                couper(m, lambda x: x[:, ax] - x0)
        c = m.v[m.f].mean(1)
        m.piece = sum(np.searchsorted(t, c[:, ax]) * (k + 1) ** i for i, ax in enumerate(axes))
    m.piece = np.unique(m.piece, return_inverse=True)[1]
    return m


def de_groupe(alea, g, res, h):
    """Deux à quatre objets posés sur le même plan, assez près pour s'éclairer."""
    parts, places = [], []
    for k in range(alea.choice([2, 2, 3, 3, 4])):
        t = alea.uniform(28, 60)
        o = de_modele(alea, res, alea.choice(["usage", "cuisine", "metal", "jouet", "tout"]), t, 110_000) if alea.random() < 0.65 else de_forme(alea, g, n=110)
        if o.forme is not None:
            s = t / o.forme.taille
            o.v = o.v * s
        o.v = o.v - np.array([0, 0, o.v[:, 2].min()])
        r = np.linalg.norm(o.v[:, :2], axis=1).max()
        for essai in range(200):  # au plus près des autres sans les traverser
            d = 0 if not places else essai * 1.5
            a = alea.uniform(0, 2 * math.pi)
            p = np.array([d * math.cos(a), d * math.sin(a)])
            if all(np.linalg.norm(p - q) > 0.86 * (r + s_) for q, s_ in places):
                break
        places.append((p, r))
        o.v[:, :2] += p
        parts.append(o)
    v, f, n, piece, dv, dp = [], [], [], [], 0, 0
    for o in parts:
        v.append(o.v), f.append(o.f + dv), n.append(o.n), piece.append(o.piece + dp)
        dv, dp = dv + len(o.v), dp + int(o.piece.max()) + 1
    return SimpleNamespace(v=np.vstack(v), f=np.vstack(f), n=np.vstack(n), piece=np.concatenate(piece), source=" + ".join(o.source for o in parts), licence="by" if any(o.licence == "by" for o in parts) else "cc0",
                           forme=None, objet=np.concatenate([np.full(len(o.f), i) for i, o in enumerate(parts)]))


def couper(m, champ, garde=None):
    """Coupe les triangles le long de la ligne où `champ` (fonction des points) s'annule : une frontière lisse, pas un escalier. Les tableaux par face suivent."""
    d = champ(m.v)
    d = np.where(np.abs(d) < 1e-5, 1e-5, d)
    s = d[m.f] > 0
    k = s.sum(1)
    i = np.flatnonzero((k == 1) | (k == 2)) if garde is None else np.flatnonzero(((k == 1) | (k == 2)) & garde)
    if not len(i):
        return
    seul = np.where(k[i, None] == 1, s[i], ~s[i]).argmax(1)
    a, b, c = (m.f[i, (seul + j) % 3] for j in range(3))
    cote = np.sort(np.concatenate([np.stack([a, b], 1), np.stack([a, c], 1)]), 1)
    u, inv = np.unique(cote, axis=0, return_inverse=True)
    t = (d[u[:, 0]] / (d[u[:, 0]] - d[u[:, 1]]))[:, None]
    inv = inv.reshape(-1) + len(m.v)
    p, q = inv[:len(i)], inv[len(i):]
    m.v = np.vstack([m.v, m.v[u[:, 0]] * (1 - t) + m.v[u[:, 1]] * t])
    nn = m.n[u[:, 0]] * (1 - t) + m.n[u[:, 1]] * t
    m.n = np.vstack([m.n, nn / np.linalg.norm(nn, axis=1, keepdims=True).clip(1e-9)])
    n0 = len(m.f)
    f = m.f.copy()
    f[i] = np.stack([a, p, q], 1)
    m.f = np.vstack([f, np.stack([p, b, c], 1), np.stack([p, c, q], 1)])
    if getattr(m, "uv", None) is not None:  # coordonnées de texture par coin : interpolées sur les mêmes arêtes
        U = m.uv.reshape(n0, 3, 2)
        ua, ub, uc = (U[i, (seul + j) % 3] for j in range(3))
        tab = np.where(cote[:len(i), :1] == a[:, None], t[inv[:len(i)] - len(d)], 1 - t[inv[:len(i)] - len(d)])
        tac = np.where(cote[len(i):, :1] == a[:, None], t[inv[len(i):] - len(d)], 1 - t[inv[len(i):] - len(d)])
        up, uq = ua * (1 - tab) + ub * tab, ua * (1 - tac) + uc * tac
        U = U.copy()
        U[i] = np.stack([ua, up, uq], 1)
        m.uv = np.concatenate([U, np.stack([up, ub, uc], 1), np.stack([up, uc, uq], 1)]).reshape(-1, 2)
    for nom in ("piece", "slot", "objet", "couleur", "bord", "mat", "teinte", "axe"):
        x = getattr(m, nom, None)
        if x is not None:
            setattr(m, nom, np.concatenate([x, x[i], x[i]]))


# ------------------------------------------------------------------------------------------------ champs et zones

def bruit(h, echelle, octaves=3, etirement=1.0):
    """Bruit lisse d'écart-type 1 dans l'espace."""
    k, a, ax = [], [], h.normal(size=3)
    ax /= np.linalg.norm(ax)
    for o in range(octaves):
        w = h.normal(size=(8, 3))
        w -= (1 - 1 / etirement) * (w @ ax)[:, None] * ax
        k.append(w * 2.2**o / echelle * 3), a.append(np.full(8, 0.62**o))
    k, a = np.vstack(k), np.concatenate(a)
    a, phi = a / math.sqrt((a**2).sum() / 2), h.uniform(0, 2 * math.pi, len(a))
    return lambda x: (np.cos(x @ k.T + phi) * a).sum(1)


def zone(alea, h, m, taille, fin=False, pas=0.3):
    """Un champ dont le signe découpe la surface : positif dedans."""
    P = m.v[m.f[alea.randrange(len(m.f))]].mean(0)
    w = h.normal(size=(2, 3))
    w /= np.linalg.norm(w, axis=1, keepdims=True)
    if fin:
        e = math.exp(alea.uniform(math.log(1.5), math.log(10))) * pas
        boite = taille * alea.uniform(0.5, 2.0)
        genre = alea.choice(["lisere", "treillis", "anneaux", "pastilles"])
        if genre == "lisere" and (d := distance_aretes(m.v, m.f)) is not None:
            return genre, lambda x: np.minimum(e / 2 - d(torch.as_tensor(x)).numpy().clip(0, 50), boite - np.linalg.norm(x - P, axis=1))
        if genre == "treillis":
            T, k = e * alea.uniform(3, 9), alea.choice([1, 2])
            tri = lambda y: np.abs(np.remainder(y, T) - T / 2)
            return genre, lambda x: np.minimum(np.max([tri((x - P) @ w[j]) - (T - e) / 2 for j in range(k)], 0), boite - np.linalg.norm(x - P, axis=1))
        if genre == "anneaux":
            R = taille * (0.15 + 0.9 * h.random(alea.randint(1, 4)))
            return genre, lambda x: e / 2 - np.abs(np.linalg.norm(x - P, axis=1)[:, None] - R).min(1)
        from scipy.spatial import cKDTree

        C = cKDTree(m.v[m.f[h.integers(0, len(m.f), alea.randint(5, 30))]].mean(1))
        return "pastilles", lambda x: 1.5 * e - C.query(x)[0]
    genre = alea.choices(["demi", "bande", "boule", "secteur", "bruit", "pastille", "pave", "raies", "ondes"], [0.17, 0.17, 0.13, 0.08, 0.14, 0.08, 0.1, 0.06, 0.07])[0]
    if genre == "demi":
        return genre, lambda x: (x - P) @ w[0]
    if genre == "bande":
        e = math.exp(alea.uniform(math.log(2.5), math.log(max(6.0, 0.6 * taille))))
        return genre, lambda x: e / 2 - np.abs((x - P) @ w[0])
    if genre in ("boule", "pastille"):
        r = taille * alea.uniform(0.15, 0.7) if genre == "boule" else alea.uniform(2.5, 14)
        return genre, lambda x: r - np.linalg.norm(x - P, axis=1)
    if genre == "secteur":
        a0, o = alea.uniform(-math.pi, math.pi), alea.uniform(0.3, 1.5)
        return genre, lambda x: (o - np.abs(np.angle(np.exp(1j * (np.arctan2(x[:, 1], x[:, 0]) - a0))))) * np.linalg.norm(x[:, :2], axis=1).clip(1e-3)
    if genre == "bruit":
        b, s, e = bruit(h, taille * alea.uniform(0.3, 1.8), alea.choice([1, 1, 2])), alea.uniform(-0.3, 0.9), taille
        return genre, lambda x: (b(x) - s) * 0.2 * e
    if genre == "pave":
        Q, a = np.linalg.qr(h.normal(size=(3, 3)))[0], taille * h.uniform(0.08, 0.6, 3)
        return genre, lambda x: (a - np.abs((x - P) @ Q)).min(1)
    T, part, ampl = alea.uniform(5, 40), alea.uniform(0.2, 0.7), alea.uniform(0, 0.3) * (genre == "ondes")
    return genre, lambda x: part * T / 2 - np.abs(np.remainder((x - P) @ w[0] + ampl * T * np.sin(6.28 * (x - P) @ w[1] / T / 2), T) - T / 2)


def courbure(m):
    """Courbure moyenne signée par sommet (1/mm), positive sur une arête sortante, lue sur les faces voisines."""
    p = m.v[m.f]
    nc = m.n[m.f]
    s, w = np.zeros(len(m.v)), np.zeros(len(m.v))
    for a, b in ((0, 1), (1, 2), (2, 0)):
        d = p[:, b] - p[:, a]
        l2 = (d * d).sum(1).clip(1e-6)
        k = ((nc[:, b] - nc[:, a]) * d).sum(1) / l2
        for j in (a, b):
            s += np.bincount(m.f[:, j], k, len(s))
            w += np.bincount(m.f[:, j], minlength=len(s))
    return s / w.clip(1)


def coordonnees(m, alea, taille):
    """Texture en millimètres sur chaque pièce : projection par axe, ou enroulée autour de la verticale, avec une rotation et un décalage par pièce."""
    tri = m.v[m.f]
    fn = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
    fn /= np.linalg.norm(fn, axis=1, keepdims=True).clip(1e-20)
    axe = np.abs(fn).argmax(1)
    autres = np.array([[1, 2], [0, 2], [0, 1]])[axe]
    uv = np.take_along_axis(tri, np.repeat(autres[:, None], 3, 1), 2)
    if alea.random() < 0.35:  # objet tourné : la texture fait le tour
        c = tri.mean(1)
        a = np.arctan2(tri[..., 1], tri[..., 0])
        a0 = np.arctan2(c[:, 1], c[:, 0])[:, None]
        a = a0 + np.angle(np.exp(1j * (a - a0)))
        r = np.linalg.norm(c[:, :2], axis=1)[:, None]
        cote = np.abs(fn[:, 2]) < 0.75
        uv = np.stack([a * np.maximum(np.where(cote[:, None], np.median(r[cote]) if cote.any() else 1.0, r), 1.0), np.where(cote[:, None], tri[..., 2], np.linalg.norm(tri[..., :2], axis=2))], -1)
    n = int(m.piece.max()) + 1
    h = np.random.default_rng(alea.randrange(2**32))
    b = np.where(h.random(n) < 0.6, 0.0, h.uniform(0, math.pi, n))[m.piece][:, None]
    d = h.uniform(0, 300, (n, 2))[m.piece][:, None]
    c, s = np.cos(b), np.sin(b)
    return (np.stack([c * uv[..., 0] - s * uv[..., 1], s * uv[..., 0] + c * uv[..., 1]], -1) + d).reshape(-1, 2)


def couleur(alea):
    """Couleur diffuse : beaucoup de blancs, de noirs et de gris, comme les vrais objets."""
    import colorsys

    t = alea.random()
    if t < 0.2:
        l, s = alea.uniform(0.6, 0.88), alea.uniform(0, 0.08)
    elif t < 0.38:
        l, s = math.exp(alea.uniform(math.log(0.012), math.log(0.07))), alea.uniform(0, 0.35)
    elif t < 0.5:
        l, s = alea.uniform(0.08, 0.5), alea.uniform(0, 0.08)
    else:
        l, s = alea.uniform(0.08, 0.75), alea.uniform(0.2, 0.92)
    c = np.array(colorsys.hsv_to_rgb(alea.random(), s, 1.0)) + 0.02
    return np.minimum(0.92, l * c / c.mean())


# ------------------------------------------------------------------------------------------------ dispositif et prise de vue

def cameras(alea, dist, n):
    """Une première direction, puis des vues autour d'elle, comme les choisit l'extraction : de plus en plus serrées quand elles sont nombreuses."""
    from affinite_contexte.simulateur import _direction

    bas, haut = (14, 62) if alea.random() < 0.6 else (6, 82)  # les vraies prises voient surtout des flancs
    d, proche = [_direction(alea, "cpu", bas, min(haut, 74))], 11.0 if n <= 8 else 8.0 if n <= 16 else 5.0
    for essai in range(20_000):
        if len(d) == n:
            break
        c = _direction(alea, "cpu", bas, haut)
        a = [math.degrees(math.acos(max(-1.0, min(1.0, float(c @ x))))) for x in d]
        if a[0] < 74 and min(a) > proche * (0.9995**essai):
            d.append(c)
    return torch.stack([dist * alea.uniform(0.96, 1.04) * x for x in d])


POSES_TOUR = (24, 32, 48)


def cameras_tour(alea, dist, n):
    """`n` poses tout autour de l'objet, comme une vraie capture : azimuts réguliers un peu bousculés, élévations étalées en quinconce."""
    bas, haut = (18, 70) if alea.random() < 0.7 else (6, 80)
    depart, phase = alea.uniform(0, 2 * math.pi), alea.random()
    s = []
    for k in range(n):
        a = depart + 2 * math.pi * (k + alea.uniform(-0.3, 0.3)) / n
        e = math.radians(bas + (haut - bas) * min(1.0, max(0.0, (phase + 0.618034 * k) % 1 + alea.uniform(-0.05, 0.05))))
        s.append(dist * alea.uniform(0.96, 1.04) * torch.tensor([math.cos(e) * math.cos(a), math.cos(e) * math.sin(a), math.sin(e)]))
    return torch.stack(s)


def poses_reparties(C, n):
    """`n` poses de référence qui font le tour : à partir de la première, toujours la plus éloignée de celles déjà prises."""
    d = np.asarray(C, float)
    d = d / np.linalg.norm(d, axis=1, keepdims=True)
    proche, s = d @ d[0], [0]
    while len(s) < min(n, len(d)):
        k = int(proche.argmin())
        s.append(k)
        proche = np.maximum(proche, d @ d[k])
    return s


def prise_de_vue(alea, h, desc, propre):
    """Défauts tirés au hasard, au format JSON : `mesurer.Prise` les applique. Ordres de grandeur : `docs/martine.md`, E063, E066."""
    L, V = len(desc["I0"]), len(desc["C"])
    p = {"grain_deg": math.exp(alea.uniform(math.log(1.5), math.log(12))) if alea.random() < 0.75 else None, "graine": alea.randrange(2**31), "bruit": [10 ** alea.uniform(-9.5, -8), 10 ** alea.uniform(-5.6, -4.3)], "flou": alea.uniform(0.35, 0.6)}
    if propre:
        return p
    u = np.array(desc["led_pos"])
    u = u[:, :2] / np.linalg.norm(u, axis=1).max()
    gain = alea.choice([0.0, 0.02, 0.05]) * h.normal(size=L)
    if alea.random() < 0.5:  # écart lisse le long du dôme, vu sur tous les objets de MARTINE
        c = u @ [math.cos(a := alea.uniform(0, 6.28)), math.sin(a)]
        gain = gain - alea.uniform(0.02, 0.16) * (c - c.min()) / max(np.ptp(c), 1e-6)
    if alea.random() < 0.15:
        gain[alea.randrange(L)] -= alea.uniform(0.2, 0.7)  # une LED faible que la calibration ignore
    couleur_led = alea.choice([0.008, 0.02]) * h.normal(size=(L, 3))  # chaque LED a sa teinte, et parfois l'une d'elles est franchement jaune
    if alea.random() < 0.3:
        couleur_led[alea.randrange(L)] += np.array([0.14, 0.11, -0.26]) * alea.uniform(0.4, 1.4)  # la LED 24 de MARTINE, mesurée sur la sphère mate
    p["gain"] = np.exp(gain[:, None] + couleur_led).tolist()
    # Blanc faux : une faute commune à toute la scène, le long de l'axe du jaune au bleu. MARTINE en a une de (-0,11, 0, +0,14) sur ses reflets (E066)
    p["teinte"] = np.exp(alea.gauss(0.03, 0.11) * np.array([-0.85, -0.1, 1.0]) + 0.03 * h.normal(size=3)).tolist()
    if alea.random() < 0.6:
        p["flou"] = alea.uniform(0.4, 1.3)
    if alea.random() < 0.35:
        p["voile"] = math.exp(alea.uniform(math.log(0.001), math.log(0.02)))
    if alea.random() < 0.6:
        p["recalage_px"] = alea.uniform(0.05, 0.7)
    if alea.random() < 0.5:
        p["led_mm"], p["led_deg"] = alea.uniform(0.3, 4), alea.uniform(0.1, 1.5)
    if alea.random() < 0.45:
        p["maillage_mm"], p["maillage_echelle"] = alea.uniform(0.01, 0.08), alea.uniform(4, 20)
    if alea.random() < 0.3:
        p["arrondi"] = alea.randint(1, 4)
    if alea.random() < 0.4:  # images noires : quelques LED sur certaines poses, comme les 24 et 25 de MARTINE
        p["pannes"] = sorted({(alea.randrange(V), alea.randrange(L)) for _ in range(alea.randint(1, max(1, V * L // 25)))})
        if alea.random() < 0.4:
            j = alea.randrange(L)
            p["pannes"] = sorted(set(p["pannes"]) | {(v, j) for v in range(V) if alea.random() < 0.6})
    return p


def dispositif(alea, g, dist):
    if alea.random() < 0.35:  # trois anneaux serrés autour de l'axe, comme beaucoup de dômes fixés à la caméra
        k = [alea.randint(4, 9), alea.randint(6, 12), alea.randint(8, 14)]
        t = np.radians([alea.uniform(12, 22), alea.uniform(26, 38), alea.uniform(40, 56)])
        P = []
        for n, a in zip(k, t):
            f = alea.uniform(0, 6.28) + 2 * math.pi * np.arange(n) / n
            P.append(np.stack([np.sin(a) * np.cos(f), np.sin(a) * np.sin(f), np.full(n, -np.cos(a))], 1))
        P = np.concatenate(P)
        r = dist * alea.uniform(0.85, 1.1)
        pos = torch.as_tensor(np.array([0, 0, dist]) + r * P, dtype=torch.float32)
        return pos, torch.as_tensor(-P, dtype=torch.float32), torch.full((len(P),), alea.choice([0.0, 1.0, 1.0])), torch.full((len(P),), r**2 * 0.07 * alea.uniform(0.7, 1.4))
    return _dispositif(alea, g, "cpu", dist, 40)


# ------------------------------------------------------------------------------------------------ la scène

def _choisir_famille(alea, familles=FAMILLES):
    return alea.choices(list(familles), [p for p, *_ in familles.values()])[0]


def fabriquer(graine, res, famille=None, jumeau=None, tour=False, loi="v1"):
    """Rend (description, tableaux). `jumeau` 0 ou 1 : pour un récipient, une seule matière, ou une autre à l'intérieur, toutes choses égales par ailleurs.

    `loi` « v1 » : celle des lots d'E083 et E084, refaite à l'identique. « v2 » : vraies pièces assemblées, métaux à leur vrai niveau, états qui varient dans
    une même pièce et lueur de la pièce. « v2-etats-metaux-lueur » : la même scène sans ce qui est nommé, pour mesurer ce que chacun apporte.
    « sombre » : les objets et les états de « v2 », faits de matières très sombres qui ne diffèrent que par la finition et le relief (`sombre.py`).
    `tour` : les caméras font le tour de l'objet (`cameras_tour`) au lieu de se serrer autour d'une direction. Même graine, même objet et mêmes matières."""
    alea, h, g = random.Random(f"usine {graine}"), np.random.default_rng([2076, graine]), torch.Generator().manual_seed(graine % 2**31)
    alea_f = random.Random(f"famille {graine}")
    nu, _, plus = loi.partition("+")
    base, *sans = nu.split("-")
    plus, _, moitie = plus.partition("/")  # « v3+tissus/A » : une moitié des tissus mesurés seulement (E115)
    if plus:
        from labo.sim2 import mesurees as B

        assert base in ("v3", "v4", "v5") and plus in ("mesurees", "vrais", *B.FORCEES), loi
    forcee = plus in ("tissus", "tissus_simules", "souples")
    nervures = base == "v5"  # la loi v4, où une même matière moulée peut être nervurée ici et lisse là
    riche, voisins, eclat_seul = base in ("v4", "v5", "v6", "v7"), base in ("v6", "v7"), base == "v7"  # comme la loi v3, avec des chaussures plus riches
    assert base in ("v1", "v2", "v3", "v4", "v5", "v6", "v7", "sombre") and set(sans) <= {"etats", "metaux", "lueur", "proches", "chaussures"}, loi
    familles = {"v2": FAMILLES_V2, "v3": FAMILLES_V3, "v4": FAMILLES_V4, "v5": FAMILLES_V4, "v6": FAMILLES_V6, "v7": FAMILLES_V6}.get(base, FAMILLES)
    base = "v3" if riche else base
    if "chaussures" in sans:  # « v4-chaussures » : les autres objets seuls, avec leurs décors francs
        familles = {k: x for k, x in familles.items() if not k.startswith("chaussure")}
    if riche and not res.vraies:
        familles = {k: x for k, x in familles.items() if k != "chaussure_vraie"}
    proches = base == "v3" and "proches" not in sans and not voisins
    if base == "v3":
        res = res.sans_interdites()
    if base == "sombre":
        from labo.sim2 import sombre as S

        familles = {k: (p, *FAMILLES_V2[k][1:]) for k, p in S.FAMILLES.items()}
    famille = famille or _choisir_famille(alea_f, familles)
    _, theme, origine = familles[famille]
    theme_mat = "croise" if base == "v3" and random.Random(f"croise {graine}").random() < 0.3 else theme  # les matières seules, pas la forme
    if famille == "recipient" and jumeau is None:
        jumeau = 1 if base == "sombre" else alea_f.randrange(2)
    taille = math.exp(alea.uniform(math.log(32), math.log(115)))
    roles, dedans = None, None
    if origine == "chaussure":
        from labo.sim2.chaussures import chaussure

        L = alea.uniform(120, 290)
        if famille == "chaussure_vraie":
            from labo.sim2.texverse import vraie

            c = vraie(graine, res.vraies, L, reserve=RESERVE[0] <= graine < RESERVE[1])
        else:
            mode = {"chaussure_scan": alea.choice(["scan", "scan", "mixte"]), "chaussure_patron": "patron", "chaussure_neuve": "procedural"}[famille]
            c = chaussure(graine, res.chaussures, echelle=L, mode=mode)
        m = SimpleNamespace(v=c["v"].astype(np.float64), f=c["f"].astype(np.int64), n=c["n"].astype(np.float64), piece=np.asarray(c["piece"], int), uv=np.asarray(c["uv"], np.float64), source=c["id"], licence=c["licence"],
                            forme=None, couleur=c.get("couleur"))
        roles, taille = c["noms"], L / 2.5
    elif origine == "modele":
        m = de_modele(alea, res, theme, taille)
    elif origine == "pieces":
        m = de_pieces(alea, res, famille, taille)
        if famille == "socle_figurine":
            haut_socle = socle(m, alea, taille)
    elif origine == "forme":
        m = de_forme(alea, g, galet=famille == "pierre_galet")
        taille = m.forme.taille
    elif origine == "recipient":
        for _ in range(12):
            m = de_forme(alea, g, creux=True) if alea.random() < 0.55 else de_modele(alea, res, "cuisine", taille)
            part, ouverture = cavites(m.v, m.f, g, 12_000)
            if 0.06 < (part > 0.5).mean() < 0.7:
                break
        s = alea.uniform(0.42, 0.55)
        dedans = lambda x: (ouverture(torch.as_tensor(x, dtype=torch.float32)).numpy() - s) * 10
        taille = m.forme.taille if m.forme else taille
    elif origine == "groupe":
        m = de_groupe(alea, g, res, h)
    else:
        m = de_plaque(alea, h)
        taille = float(np.ptp(m.v[:, 0])) / 2
    centre = (m.v.min(0) + m.v.max(0)) / 2
    m.v = m.v - centre
    if dedans is not None:
        dedans_ = dedans
        dedans = lambda x: dedans_(x + centre)
    rayon = float(np.linalg.norm(m.v, axis=1).max())

    # Dispositif et cadrage : le pixel fait 0,12 à 0,6 mm sur l'objet
    V = alea.choices(*VUES)[0]
    dist = alea.uniform(450, 950) + rayon
    C = cameras(alea, dist, V)
    C_defaut = C
    if tour:  # tirage à part : celui par défaut est consommé quand même, pour que le reste de la scène ne change pas
        autre = random.Random(f"tour {graine}")
        V = autre.choice(POSES_TOUR)
        C = cameras_tour(autre, dist, V)
    pas = min(max(math.exp(alea.uniform(math.log(0.14), math.log(0.6))), 2 * rayon / 760), 2 * rayon / 190)
    if riche and roles is not None:  # une chaussure entière à la finesse des vraies photos : `sneakers` fait 1 266 pixels de long, 0,24 mm chacun
        pas = min(max(math.exp(alea.uniform(math.log(0.16), math.log(0.42))), 2 * rayon / FIN), 2 * rayon / 300)
    cote = int(2.06 * rayon / pas)
    cadrer = lambda C: cote / 2 / math.tan(math.asin(min(0.9, 1.03 * rayon / float(C.norm(dim=1).min()))))
    focale, pas = cadrer(C), dist / cadrer(C_defaut)  # `pas` sert aux motifs fins : il ne doit pas dépendre du tour
    pos, axe, mu, I0 = dispositif(alea, g, dist)
    bas = float(m.v[:, 2].min())
    support = {"z": bas - alea.choice([0.0, 0.0, alea.uniform(0, 3), alea.uniform(0, 14)]) - 0.02, "rayon": alea.choice([350.0, rayon * alea.uniform(1.1, 5)]),
               "albedo": math.exp(alea.uniform(math.log(0.015), math.log(0.7)))} if alea.random() < 0.75 else None

    # Substances et leur place
    uniforme = famille == "bibelot" or alea.random() < (0.08 if roles is not None else 0.25)  # un vrai objet n'a souvent qu'une matière
    if base == "sombre":
        mats, palette, veines = S.habiller(m, alea, h, pas, taille, famille, dedans)
    elif roles is not None:
        mats, affecte = habiller_chaussure(alea, h, roles, pas, alea.random() < 0.04 if riche else uniforme, riche)
        m.mat = affecte[m.piece]
    elif origine == "pieces":
        from labo.sim2.habillage import habiller, statuette

        aires = np.bincount(m.slot, np.linalg.norm(np.cross(m.v[m.f[:, 1]] - m.v[m.f[:, 0]], m.v[m.f[:, 2]] - m.v[m.f[:, 0]]), axis=1), len(m.infos))
        vues_ = np.array([e.get("part", 0.0) for e in m.infos])
        aires = np.where(vues_ > 0, vues_, 1e-9 * aires)
        if famille == "socle_figurine":
            mats, de_slot, palette, teinte_slot, nu = statuette(alea, len(m.infos), pas, couleur)
            mode, m.mat = "recette", de_slot[m.slot]
            if nu is not None:
                haut_socle -= centre[2]
                user_aretes(m, alea, h, taille, haut_socle, nu)
        else:
            mats, de_slot, palette, teinte_slot, mode = habiller(alea, m.infos, aires, theme_mat, pas, famille if famille in RECETTES else None, couleur, proches)
            m.mat = de_slot[m.slot]
            if famille == "bronze_peint":  # plages de peinture en plus des pièces peintes
                peint = next((k for k, x in enumerate(mats) if not x["metal"]), None)
                if peint is not None:
                    for _ in range(alea.randint(1, 3)):
                        poser(m, "mat", zone(alea, h, m, taille)[1], peint)
            elif len(mats) > 1 and alea.random() < 0.08 and not (proches and M.verifier_scene(mats, pas)):  # liserés et pastilles d'une autre matière
                poser(m, "mat", zone(alea, h, m, taille, True, pas)[1], alea.randrange(len(mats)))
    else:
        n_pieces = int(m.piece.max()) + 1
        K = 1 if uniforme else alea.choices(range(1, 13), [0.1, 0.24, 0.22, 0.16, 0.1, 0.07, 0.04, 0.03, 0.01, 0.01, 0.01, 0.01])[0]
        if famille in ("nature_morte", "echantillons", "petites_pieces"):
            K = max(K, 2)
        if origine == "recipient":
            K = 2
        if voisins:
            K = alea.choices((2, 3, 4, 5, 6), (0.3, 0.3, 0.2, 0.12, 0.08))[0]
            mats, genre, _ = M.voisines(alea, K, theme_mat, pas, genre="eclat seul" if eclat_seul else None)
        else:
            mats = M.assortiment(alea, K, theme_mat, pas, regle=functools.partial(M.distinctes, couleur_nette=True) if proches else None)
        K = len(mats)
        aire = np.bincount(m.piece, np.linalg.norm(np.cross(m.v[m.f[:, 1]] - m.v[m.f[:, 0]], m.v[m.f[:, 2]] - m.v[m.f[:, 0]]), axis=1), n_pieces)
        if origine == "recipient":
            m.mat = np.full(len(m.f), alea.randrange(2))
            if jumeau:
                couper(m, dedans)
                m.mat = np.where(dedans(m.v[m.f].mean(1)) > 0, 1 - m.mat, m.mat)
        elif n_pieces > 1 and alea.random() < 0.8:
            t = np.empty(n_pieces, int)
            for r, p in enumerate(np.argsort(-aire)):  # les plus grandes pièces portent d'abord toutes les matières
                t[p] = r if r < K and alea.random() < 0.75 else alea.randrange(K)
            m.mat = t[m.piece]
        else:
            m.mat = np.zeros(len(m.f), int)
            for k in range(1, K):
                poser(m, "mat", zone(alea, h, m, taille)[1], k)
        for _ in range(alea.choice([0, 0, 0, 1]) if K > 1 and origine != "recipient" else 0):
            poser(m, "mat", zone(alea, h, m, taille)[1], alea.randrange(K))
        if K > 1 and (famille == "petites_pieces" or alea.random() < 0.12 and origine != "recipient"):
            for _ in range(alea.randint(1, 3)):
                poser(m, "mat", zone(alea, h, m, taille, True, pas)[1], alea.randrange(K))
    presents, m.mat = np.unique(m.mat, return_inverse=True)
    trou = roles is not None and mats[int(presents[-1])] is None  # perforations : ni matière ni étiquette
    mats = [mats[k] for k in presents]
    if plus:
        table = B.fiches(res.racine / "btf")
        mats, m.mat = B.substituer(graine, plus, mats, m.mat, B.moitie(table, moitie), res.controle, pas, m.piece, riche)
    commune = B.couleurs_souples(graine, len(mats)) if plus == "souples" else B.couleur_commune(graine) if forcee else None
    if base != "v1":  # tiré à part, pour ne rien déplacer d'autre
        from labo.sim2 import etats as E

        alea_e = random.Random(f"etats {graine}")
        if "metaux" not in sans:
            corriger_metaux(mats, alea_e, pas, E, functools.partial(M.distinctes, couleur_nette=True) if proches else None)
    assert not (deux := M.verifier_scene([x for x in mats if x], pas, functools.partial(M.distinctes, couleur_nette=True) if proches else None)), f"matières indiscernables {deux}"

    # Loi v3 : paires que la règle d'avant aurait interdites, et paires que seule la couleur distingue
    paires = [(i, j) for i in range(len(mats)) for j in range(i) if mats[i] and mats[j]] if proches else []
    nouvelles = [(i, j) for i, j in paires if not M.separables(mats[i], mats[j], pas)]
    voisines = [(i, j) for i, j in nouvelles if not M.distinctes(mats[i], mats[j], pas)]

    # Couleurs, sans lien avec la matière sauf une fois sur quatre
    if forcee:  # une seule couleur, et les mêmes tirages ensuite pour les tissus mesurés et simulés
        mode, palette = "unique", [commune[0].mean(0) if plus == "souples" else commune]
        m.teinte = np.zeros(len(m.f), int)
        alea, h = random.Random(f"forcee {graine}"), np.random.default_rng([2099, graine])
    elif base == "sombre":  # `sombre.py` a déjà posé les teintes
        mode, palette = "sombre", list(palette)
    elif origine == "pieces":
        palette, n_pieces = list(palette), int(m.piece.max()) + 1
        m.teinte = m.mat.copy() if mode == "liee" else teinte_slot[m.slot]
        if mode == "liee":
            palette = [couleur(alea) for _ in mats]
            ecarter_couleurs(palette, voisines, alea)
    else:
        mode = alea.choices(["liee", "libre", "unique", "origine"], [0.55, 0.27, 0.18, 0.0] if base == "v3" else
                            [0.22, 0.4, 0.28, 0.0 if getattr(m, "couleur", None) is None or famille == "chaussure_neuve" else 0.6])[0]
        if famille == "jouet":
            mode = "libre"
        if riche and roles is not None:
            mode = alea.choices(["ton", "liee", "libre", "origine"], [0.55, 0.15, 0.15, 0.15 if getattr(m, "couleur", None) is not None and famille != "chaussure_neuve" else 0.0])[0]
        if voisines:  # deux reflets proches et aucune trame pour les distinguer : la couleur doit le faire
            mode = "liee"
        if voisins and genre != "metaux" and alea.random() < 0.7:  # tout du même blanc, du même noir ou de la même teinte : seul l'éclat ou la trame parle
            mode = "ton"
        if eclat_seul:
            mode = "commune"
        n_pieces, palette = int(m.piece.max()) + 1, [couleur(alea)]
        m.teinte = np.zeros(len(m.f), int)
    if origine == "pieces" or base == "sombre" or forcee:
        pass
    elif mode == "liee":
        palette = [couleur(alea) for _ in mats]
        m.teinte = m.mat.copy()
        ecarter_couleurs(palette, voisines, alea)
        if voisines and alea.random() < 0.5:  # une seconde couleur sur l'une des deux, parfois celle d'une autre matière : la couleur seule ne donne pas la réponse
            k = alea.choice(alea.choice(voisines))
            palette.append(alea.choice([c for j, c in enumerate(palette) if j != k]) if alea.random() < 0.4 else couleur(alea))
            poser(m, "teinte", zone(alea, h, m, taille)[1], len(palette) - 1)
            m.teinte = np.where(m.mat == k, m.teinte, m.mat)
    elif mode == "commune":  # les voisines partagent une couleur, ou deux tirées par pièce sans regarder la matière. Les autres ont la leur
        if alea.random() < 0.5:
            palette.append(couleur(alea))
        m.teinte = h.integers(0, len(palette), n_pieces)[m.piece]
        for k, x in enumerate(mats):
            if not x.get("voisine"):
                palette.append(couleur(alea))
                m.teinte = np.where(m.mat == k, len(palette) - 1, m.teinte)
    elif mode == "ton":
        if alea.random() < 0.65:  # le plus souvent, une même matière sort du même bain : son blanc est à elle, un peu différent des autres
            palette, accents = ton_sur_ton(alea, h, len(mats), n_pieces)
            m.teinte = np.where(accents[m.piece] >= 0, accents[m.piece], m.mat)
        else:
            palette, accents = ton_sur_ton(alea, h, n_pieces, n_pieces)
            m.teinte = np.where(accents[m.piece] >= 0, accents[m.piece], m.piece)
    elif mode == "libre":
        palette = [couleur(alea) for _ in range(alea.randint(2, 6))]
        if n_pieces > 1 and alea.random() < 0.6:
            m.teinte = h.integers(0, len(palette), n_pieces)[m.piece]
        else:
            for k in range(1, len(palette)):
                poser(m, "teinte", zone(alea, h, m, taille)[1], k)
    decore = riche and roles is None and not eclat_seul and alea.random() < 0.55  # loi v4 : plus de décors francs, surtout sous un vernis ou un émail, où l'avis visuel se trompe le plus (E149)
    if base != "sombre" and not forcee and not eclat_seul and (decore or alea.random() < (0.55 if famille == "bibelot" else 0.25)):  # imprimés et décors : que de la couleur
        for _ in range(alea.randint(2, 6) if decore else alea.randint(1, 4)):
            palette.append(couleur(alea))
            poser(m, "teinte", zone(alea, h, m, taille, alea.random() < 0.35, pas)[1], len(palette) - 1)

    # État et réflectance aux coins
    if getattr(m, "uv", None) is None:
        m.uv = coordonnees(m, alea, taille)
    propre = alea.random() < (0.6 if riche and roles is not None else 0.25) or eclat_seul  # une chaussure photographiée est le plus souvent propre
    vrais = [k if x else -1 for k, x in enumerate(mats)]
    if riche and roles is not None and not plus:
        changer_de_trame(m, mats, vrais, alea, h, taille)
    if nervures:
        nervurer(m, mats, vrais, random.Random(f"nervures {graine}"), np.random.default_rng([2154, graine]), taille)
    etats = [M.tirer_etat(alea, x, 0.15 if propre else 0.7) if x else None for x in mats]
    if plus:  # ni état ni usure sur une matière mesurée : elle est telle qu'elle a été mesurée
        etats = [M.tirer_etat(random.Random(0), x, -1.0) if x and "mesuree" in x else e for x, e in zip(mats, etats)]
    lent = None
    if base != "v1" and "etats" not in sans and not propre:  # tuiles d'état mesurées sur le réel, et variation lente dans une même pièce
        for x, e in zip(mats, etats):
            if x is not None and "mesuree" not in x and alea_e.random() < 0.35 and (ref := E.etat(alea_e, x["sur"])) and e["masque"] != "finition":
                e["tuile"], e["dose"] = ref, min(alea_e.uniform(0.6, 1.2) * ampleur(x), 0.4 / max(1e-3, -M.Fiches.lire(ref, "s_moyen")))
                e["masque"] = alea_e.choices(["partout", "taches", "aretes", "contact"], [0.65, 0.2, 0.05, 0.1])[0]
        if alea_e.random() < 0.8:
            lent = (alea_e, np.random.default_rng([2085, graine]))
    geo, fiches = attributs(m, mats, etats, np.array(palette), h, alea, mode, taille, bas, g, lent, base != "v1" and "metaux" not in sans)
    if base == "sombre":  # pas d'imprimé : une vraie image est claire
        S.veiner(alea, h, m, geo, mats, [veines[k] for k in presents], taille)
    elif not forcee and not eclat_seul:
        imprimer(m, geo, fiches, mats, alea, taille, {k for x in voisines for k in x})
        if base == "v3" and any(x and x["sur"] in ("pierre", "bois") for x in mats):  # marbre veiné, fil du bois : de la couleur dans une même matière
            from labo.sim2 import sombre as S

            S.veiner(alea, h, m, geo, mats, [0.0 if x is None or "mesuree" in x else {"pierre": 0.75, "bois": 0.5}.get(x["sur"], 0.0) for x in mats], taille, (0.3, 1.4))
    if plus:
        B.finir(graine, m, mats, geo, fiches, palette, table, commune)
    n = np.linalg.norm(m.n, axis=1)
    m.n = np.where(n[:, None] > 0.5, m.n, [0, 0, 1.0])
    geo |= {"v": m.v.astype(np.float32), "f": m.f.astype(np.int32), "n": m.n.astype(np.float32), "e": m.mat.astype(np.uint8), "uv": m.uv.astype(np.float32)}
    if trou or len(vrais) > len(presents):
        geo["e_vrai"] = np.array(vrais)[m.mat].astype(np.int8)
    liste = lambda x: np.asarray(x, float).tolist()
    desc = {"format": 2, "graine_usine": graine, "famille": famille, "jumeau": jumeau, "source": m.source, "licence": m.licence, "taille": taille, "cote": cote, "focale": focale, "cible": [0.0, 0.0, 0.0],
            "R": liste(np.stack([_regard(c).numpy() for c in C])), "C": liste(C), "led_pos": liste(pos), "led_axe": liste(axe), "mu": liste(mu), "I0": liste(I0), "support": support,
            "mats": fiches, "couleurs": mode, "propre": propre, "graine": graine % 2**31, "pas": pas, "n": graine}
    if tour:
        desc["tour"] = True
    if nouvelles:
        desc["proches"] = nouvelles
    if loi != "v1":
        desc["loi"] = loi
        if "lueur" not in sans:  # la pièce n'est pas tout à fait noire
            desc["lueur"] = E.lueur(random.Random(f"lueur {graine}"))
    if forcee:
        alea, h = random.Random(f"prise forcee {graine}"), np.random.default_rng([2100, graine])
    desc["prise"] = prise_de_vue(alea, h, desc, propre)
    return desc, geo


def changer_de_trame(m, mats, vrais, alea, h, taille):
    """Loi v4 : un même tissu dont le tissage change au milieu d'une pièce, sans couture, reste une seule matière (P1). De même un caoutchouc ou un cuir lisse sur une pièce, à motif ou grainé sur une autre.
    Ajoute une matière jumelle à `mats`, sous le numéro vrai de la première dans `vrais`."""
    from labo.sim2.chaussures import TABLE

    for k in [k for k, x in enumerate(mats) if x and x["nom"] in CAOUTCHOUCS | CUIRS]:
        ses = np.unique(m.piece[m.mat == k])
        famille = CAOUTCHOUCS if mats[k]["nom"] in CAOUTCHOUCS else CUIRS
        tuiles = [t for n in sorted(famille) for t in TABLE["matieres"][n]["tuiles"] if t and (not mats[k]["A"] or t != mats[k]["A"][1])]
        if len(ses) > 1 and alea.random() < 0.6 and tuiles:
            autres = alea.sample(list(ses), alea.randint(1, len(ses) - 1))
            m.mat = np.where((m.mat == k) & np.isin(m.piece, autres), len(mats), m.mat)
            mats.append({**mats[k], "A": ("relief", alea.choice(tuiles), alea.randrange(M.VARIANTES)), "r": min(1.0, max(0.05, mats[k]["r"] * alea.uniform(0.75, 1.3)))})
            vrais.append(k)

    for k in [k for k, x in enumerate(mats) if x and x["nom"] in ("mesh", "maille", "toile", "nylon") and x["A"] and x["A"][0] == "relief"]:
        autres = [t for t in TABLE["matieres"][mats[k]["nom"]]["tuiles"] if t and t != mats[k]["A"][1]]
        if alea.random() < 0.3 and autres and len(m.f) < 420_000:
            champ = zone(alea, h, m, taille)[1]
            couper(m, champ)
            m.mat = np.where((m.mat == k) & (champ(m.v[m.f].mean(1)) > 0), len(mats), m.mat)
            mats.append({**mats[k], "A": ("relief", alea.choice(autres), alea.randrange(M.VARIANTES))})
            vrais.append(k)


MOULEES = ("strie", "strie", "strie", "gaufre", "picots_caoutchouc", "plastique_vdi", "soft_touch")


def nervurer(m, mats, vrais, alea, h, taille, part=0.6):
    """Loi v5 (E155) : un plastique, un caoutchouc ou une mousse moulés portent des nervures, un quadrillage ou un grain sur une partie seulement, sans changer de matière. Le film et la semelle d'une vraie chaussure sont ainsi.
    Tantôt une zone à travers une pièce, tantôt quelques pièces entières. Ajoute des matières jumelles à `mats`, sous leur numéro vrai dans `vrais`."""
    for k in [k for k, x in enumerate(mats) if x and x["sur"] in ("plastique", "caoutchouc", "mousse") and "mesuree" not in x]:
        if alea.random() > part or len(m.f) > 420_000:
            continue
        ses = np.unique(m.piece[m.mat == k])
        tuiles = [t for t in MOULEES if not mats[k]["A"] or t != mats[k]["A"][1]]
        for _ in range(alea.choice([1, 1, 2])):
            if len(ses) > 1 and alea.random() < 0.35:
                ici = np.isin(m.piece, alea.sample(list(ses), alea.randint(1, len(ses) - 1)))
            else:
                champ = zone(alea, h, m, taille)[1]
                couper(m, champ)
                ici = champ(m.v[m.f].mean(1)) > 0
            m.mat = np.where((m.mat == k) & ici, len(mats), m.mat)
            mats.append({**mats[k], "A": ("relief", alea.choice(tuiles), alea.randrange(M.VARIANTES))})
            vrais.append(vrais[k])


def ton_sur_ton(alea, h, n, n_pieces):
    """Loi v4 : `n` couleurs presque pareilles (blanc cassé le plus souvent), et quelques pièces d'une couleur vive. Rend la palette, et par pièce le rang de sa couleur vive ou -1."""
    r = alea.random()
    if r < 0.62:
        fond = alea.uniform(0.45, 0.85) * np.exp(alea.uniform(0, 0.12) * np.array([0.3, 0.0, -1.0]) + 0.02 * h.normal(size=3))
    elif r < 0.8:
        fond = np.full(3, math.exp(alea.uniform(math.log(0.02), math.log(0.12))))
    else:
        fond = np.asarray(couleur(alea), float)
    ecart = alea.choice([0.02, 0.06, 0.12])
    P = [np.clip(fond * np.exp(ecart * h.normal() + 0.5 * ecart * h.normal(size=3)), 0.01, 0.92) for _ in range(n)]
    vives = [np.asarray(couleur(alea), float) for _ in range(alea.randint(1, 3))]
    part = alea.choice([0.0, 0.12, 0.25, 0.4])
    return P + vives, np.where(h.random(n_pieces) < part, n + h.integers(0, len(vives), n_pieces), -1)


def ecarter_couleurs(palette, voisines, alea):
    """Loi v3 : retire la couleur d'une matière tant qu'elle ressemble trop à celle d'une autre que seule la couleur distingue."""
    for _ in range(200 if voisines else 0):
        pareilles = [i for i, j in voisines if np.abs(np.sqrt(palette[i]) - np.sqrt(palette[j])).max() < 0.12]
        if not pareilles:
            return
        palette[pareilles[0]] = couleur(alea)


def poser(m, nom, champ, valeur):
    """Donne `valeur` aux faces où `champ` est positif, après les avoir coupées le long de la limite."""
    if len(m.f) < 420_000:
        couper(m, champ)
    x = getattr(m, nom)
    setattr(m, nom, np.where(champ(m.v[m.f].mean(1)) > 0, valeur, x))


BRILLANCES = {"mousse_eva": (0.28, 0.8), "tpu_lisse": (0.15, 0.5), "tpu_mat": (0.35, 0.7), "plastique_moule": (0.2, 0.6), "impression": (0.2, 0.6), "caoutchouc": (0.3, 0.8), "caoutchouc_motif": (0.3, 0.8)}
CAOUTCHOUCS = {"caoutchouc", "caoutchouc_motif", "caoutchouc_brillant"}
CUIRS = {"cuir_lisse", "cuir_graine", "cuir_perfore", "cuir_use"}


def habiller_chaussure(alea, h, roles, pas, uniforme, riche=False):
    """Une matière plausible par rôle. Les rôles voisins peuvent partager la leur : une paire de chaussures a 3 à 10 matières, pas une par pièce.

    `riche` (loi v4) : deux tissus de trames différentes font deux matières, deux matières aux reflets proches coexistent dès qu'un indice visible les distingue (`matieres.distinctes`), et mousses, coques et films ont les brillances
    relevées sur de vraies chaussures : la peau d'une mousse moulée brille parfois plus qu'une coque."""
    from labo.sim2.chaussures import TABLE, tirer_matiere

    regle, part_reprise = (M.distinctes, 0.2) if riche else (M.separables, 0.3)
    cle = lambda t: (t["matiere"], t["tuile"]) if riche and t["substance"] == "tissu" else t["matiere"]

    SORTE = {"tissu": "tissu", "cuir": "cuir_lisse", "caoutchouc": "caoutchouc", "mousse": "mousse", "plastique": "plastique_satine", "metal": "metal", "bois": "bois_cire", "papier": "papier"}
    mats, noms, affecte = [], [], np.zeros(len(roles), int)
    r_h = np.random.default_rng(alea.randrange(2**32))
    libre = alea.random() < 0.12  # chaussure de fantaisie : n'importe quelle matière partout
    trou = False
    for i in alea.sample(range(len(roles)), len(roles)):
        if TABLE["matieres_par_role"].get(roles[i], True) in ({}, None, []):
            affecte[i], trou = -1, True
            continue
        roles_ = roles[i].split(":")[0]
        if mats and (uniforme or alea.random() < part_reprise):
            affecte[i] = alea.randrange(len(mats))
            continue
        for _ in range(25):
            t = tirer_matiere(roles_, r_h)
            if t is None:
                affecte[i], trou = -1, True
                break
            if cle(t) in noms:
                affecte[i] = noms.index(cle(t))
                break
            if riche and t["matiere"] in CAOUTCHOUCS and (deja := [k for k, n in enumerate(noms) if isinstance(n, str) and n in CAOUTCHOUCS]):  # lisse ou moulé en motif : du caoutchouc
                affecte[i] = deja[0]
                break
            if t["matiere"] in CUIRS and (deja := [k for k, n in enumerate(noms) if isinstance(n, str) and n in CUIRS]):  # cuir plein, grainé, perforé ou usé : du cuir
                affecte[i] = deja[0]
                break
            if libre:
                x = M.substance(alea, alea.choice(["metal", *M.SORTES]), pas)
            else:
                x = M.substance(alea, SORTE.get(t["substance"], "plastique_satine"), pas)
                x["r"] = min(1.0, max(0.05, t["rugosite"]))
                x["nom"] = t["matiere"]
                if riche and t["matiere"] in BRILLANCES:
                    x["r"] = alea.uniform(*BRILLANCES[t["matiere"]])
                    if alea.random() < 0.6:  # un pic et une base large
                        x["w2"], x["ratio2"] = alea.uniform(0.2, 0.7), alea.uniform(1.4, 2.6)
                vraies = M._textures(t["substance"], "relief")
                if t["tuile"]:
                    x["A"] = ("relief", t["tuile"], alea.randrange(M.VARIANTES)) if alea.random() < 0.72 or not vraies else ("texture", alea.choice(vraies), 0)
                else:
                    x["A"] = None
                if "verni" in t["matiere"]:
                    x["vernis"] = alea.uniform(0.7, 1.0)
                if t["matiere"] in ("daim", "nubuck", "velours", "feutre", "fourrure_doublure"):
                    x["sheen"], x["sheen_r"] = alea.uniform(0.15, 0.6), alea.uniform(0.3, 0.6)
            if all(regle(x, y, pas) for y in mats):
                affecte[i] = len(mats)
                mats.append(x), noms.append(cle(t))
                break
        else:
            affecte[i] = alea.randrange(len(mats)) if mats else 0
    if not mats:
        mats = [M.substance(alea, "cuir_lisse", pas)]
    if trou:
        affecte[affecte < 0] = len(mats)
        mats.append(None)
    return mats, affecte


def attributs(m, mats, etats, palette, h, alea, mode, taille, bas, g, lent=None, clairs=False):
    """Réflectance, masque d'état et tangente aux coins des faces, et la fiche de chaque matière."""
    F = len(m.f)
    e3, coin = np.repeat(m.mat, 3), m.f.reshape(-1)
    X = m.v[coin]
    besoin = any(e and (e["aretes"] or e["creux"] or e["masque"] in ("aretes", "creux")) for e in etats)
    arete = creux = None
    if besoin:
        k = courbure(m)
        lisse = np.clip(k * 2.0, -1, 1)  # rayon de 2 mm : arête franche
        arete = np.clip(lisse, 0, 1)[coin]
        _, ouv = cavites(m.v, m.f, g, 6000)
        creux = np.clip((ouv(torch.as_tensor(m.v, dtype=torch.float32)).numpy() - 0.15) / 0.5, 0, 1)[coin]
    rho = palette[np.repeat(m.teinte, 3)]
    if mode == "origine":  # les vraies couleurs du scan, avec un léger changement de ton
        o = np.repeat(np.asarray(m.couleur, float), 3, 0)
        rho = np.where((np.repeat(m.teinte, 3) > 0)[:, None], rho, np.clip(o ** alea.uniform(0.8, 1.3), 0.01, 0.92))
    if alea.random() < 0.5:  # décoloration lente
        rho = rho * np.exp(alea.uniform(0.03, 0.25) * bruit(h, alea.uniform(8, 90))(X))[:, None]
    f0, r1, r2, mk = np.zeros((3 * F, 3)), np.zeros(3 * F), np.zeros(3 * F), np.zeros(3 * F)
    halo = np.zeros(3 * F)
    geo, fiches = {}, []
    n_pieces = int(m.piece.max()) + 1
    piece3 = np.repeat(m.piece, 3)
    for k, (x, e) in enumerate(zip(mats, etats)):
        ici = e3 == k
        if x is None:  # fond d'une perforation
            rho[ici], f0[ici], r1[ici], r2[ici] = 0.02, 0.03, 0.9, 0.9
            fiches.append({"nom": "trou", "sorte": "trou", "substance": "trou", "metal": 0.0, "w2": 0.0, "sigma": 0.0, "sheen": 0.0, "vernis": 0.0, "aniso": 0.0, "fond": 1.0, "creux": 0.0})
            continue
        r = np.full(int(ici.sum()), x["r"])
        niveau = np.zeros(len(r))
        P = X[ici]
        if x["finitions"]:  # même métal, finitions différentes d'une pièce ou d'une zone à l'autre
            t = np.array([math.exp(alea.uniform(-1.1, 0.7) if x["metal"] else alea.uniform(-0.5, 0.35)) for _ in range(x["finitions"])])
            if n_pieces > 1:
                z = h.integers(0, len(t), n_pieces)[piece3[ici]]
            else:
                b = bruit(h, taille * alea.uniform(0.5, 1.5), 1)
                z = np.digitize(b(P), np.linspace(-0.6, 0.6, len(t) - 1) if len(t) > 2 else [0.0])
            r = np.clip(r * t[z], 0.06, 0.95)
            if x["metal"] and alea.random() < 0.6:  # usiné ici, brut de fonte là : le même métal renvoie jusqu'à 2,6 fois plus
                niveau += np.array([alea.uniform(-0.8, 0.2) for _ in t])[z] * (0.2 if clairs else 1.0)  # loi v2 : un métal reste clair
            if x["metal"] and e["tuile"] is None and alea.random() < 0.55:  # moleté, brossé ou martelé sur une zone nette, lisse ailleurs : toujours le même métal
                e["tuile"], e["dose"] = ("relief", alea.choice(["brosse_droit", "brosse_circulaire", "sable", "moletage_croise", "moletage_droit", "martele", "tole_gaufree"]), alea.randrange(M.VARIANTES)), 1.0
                e["masque"], zone_relief = "finition", (z == 0).astype(float)
        if e["usure"]:
            r = r * np.exp(np.clip(e["usure"] * bruit(h, e["echelle"], 3, alea.choice([1, 1, 5]))(P), -0.8, 0.8))
        if e["aretes"]:
            r = r * np.exp(-e["aretes"] * arete[ici])
        if e["creux"]:
            r = r * np.exp(0.35 * e["creux"] * creux[ici])
            rho[ici] *= np.exp(-1.2 * e["creux"] * creux[ici])[:, None]
            niveau -= 0.5 * e["creux"] * creux[ici]
        q = np.ones(len(r))
        if e["masque"] == "taches":
            q = 1 / (1 + np.exp(-(bruit(h, taille * alea.uniform(0.2, 0.8), 2)(P) - alea.uniform(-0.2, 0.6)) * 6))
        elif e["masque"] == "aretes":
            q = np.clip(2 * arete[ici], 0, 1)
        elif e["masque"] == "creux":
            q = creux[ici]
        elif e["masque"] == "dessus":
            q = np.clip(m.n[coin][ici][:, 2], 0, 1) ** 2
        elif e["masque"] == "contact":
            c = P[h.integers(0, len(P))]
            q = np.exp(-((np.linalg.norm(P - c, axis=1) / (taille * alea.uniform(0.25, 0.8))) ** 2))
        elif e["masque"] == "finition":
            q = zone_relief
        r = r * np.exp(e["derive"] * q)
        r1[ici], r2[ici] = np.clip(r, 0.03, 1), np.clip(r * x["ratio2"], 0.03, 1)
        f0[ici] = np.clip(np.array(x["f0"]) * np.exp(niveau)[:, None], 0.005, 0.98)
        if e["irise"]:  # taches d'oxyde : le reflet d'un même métal tire vers le bleu ici, vers le jaune là
            t = bruit(h, e["echelle"], 3, alea.choice([1, 1, 4]))(P)[:, None] * e["irise"] * (np.array([-0.8, -0.15, 1.0]) if alea.random() < 0.75 else h.normal(size=3) * 0.7)
            f0[ici] = np.clip(f0[ici] * np.exp(np.clip(t, -0.3, 0.3)), 0.005, 0.98)
        mk[ici] = q * e["dose"]
        if lent is not None:  # même matière partout : la variation reste bornée et progressive
            from labo.sim2 import etats as E

            v = E.lent(lent[0], lent[1], P, m.n[coin][ici], None if arete is None else arete[ici], taille)
            halo[ici] = np.clip(v["halo"] * ampleur(x), -0.9, 0.9)
            r1[ici], r2[ici] = (np.clip(x_[ici] * np.exp(v["r"] * ampleur(x)), 0.03, 1) for x_ in (r1, r2))
            f0[ici] = np.clip(f0[ici] * np.exp(v["f0"])[:, None], 0.005, 0.98)
        d = {c: float(x[c]) for c in ("metal", "w2", "sigma", "sheen", "sheen_r", "vernis", "vernis_r", "aniso", "fond")} | ({"halo_n": float(x["halo_n"])} if "halo_n" in x else {}) | {"creux": 0.0, "nom": x["nom"], "sorte": x["sorte"], "substance": x["sur"],
             "f0_ref": list(map(float, x["f0"])), "r_ref": float(x["r"]), "ratio2": x["ratio2"], "A": x["A"], "etat": {c: v for c, v in e.items() if c != "echelle"}, "finitions": x["finitions"]}
        if x.get("verre"):
            d["verre"], rho[ici] = x["verre"], 0.003
        if x["sss_mm"]:
            d["sss_mm"] = x["sss_mm"]
        if x["metal"] and x["fond"]:
            rho[ici] = np.array(x["f0"]) * x["fond"] * 0.8
        for couche, ref in (("A", x["A"]), ("B", e["tuile"])):
            if ref is None:
                continue
            d["tuile" + couche] = list(ref)
            d["cote" + couche] = M.Fiches.lire(ref, "cote") * alea.uniform(0.75, 1.35)  # un même tissu existe en fil plus fin ou plus gros
        fiches.append(d)
    # Tangente : en travers des stries, qui courent le long de u
    U, p = m.uv.reshape(F, 3, 2), m.v[m.f]
    e1, e2, d1, d2 = p[:, 1] - p[:, 0], p[:, 2] - p[:, 0], U[:, 1] - U[:, 0], U[:, 2] - U[:, 0]
    det = d1[:, 0] * d2[:, 1] - d2[:, 0] * d1[:, 1]
    t = (e2 * d1[:, :1] - e1 * d2[:, :1]) * np.sign(det)[:, None]
    t = np.where(np.linalg.norm(t, axis=1, keepdims=True) > 1e-9, t, e1)
    t /= np.linalg.norm(t, axis=1, keepdims=True).clip(1e-12)
    geo |= {"rho": np.clip(rho, 0.003, 0.95).astype(np.float16), "f0": f0.astype(np.float16), "r1": r1.astype(np.float16), "r2": r2.astype(np.float16), "m": mk.astype(np.float16),
            "tan": np.repeat(t, 3, 0).astype(np.float16)}
    if lent is not None:
        geo["halo"] = halo.astype(np.float16)
    return geo, fiches


def developper(desc, geo):
    """Ajoute à une scène les tableaux de ses tuiles, que Blender ne sait pas lire dans la banque."""
    from labo.sim2.banque import RACINE, creuser, nom

    geo = dict(geo)
    for k, m in enumerate(desc["mats"]):
        for couche in "ABC":
            if "tuile" + couche not in m:
                continue
            if couche == "C":
                geo[f"tC{k}_c"] = np.load(RACINE / "banque" / f"{nom(tuple(m['tuileC']))}.npy")[..., 4:7].astype(np.float32)
                continue
            t = M.tuile(tuple(m["tuile" + couche]))
            zoom = m["cote" + couche] / t.cote
            for c in "hrcs":
                y = getattr(t, c)
                if y is not None and np.abs(y).max() > 1e-6:
                    geo[f"t{couche}{k}_{c}"] = y * np.float32(zoom) if c == "h" else y
            if couche == "A" and t.creux and t.h is not None:
                geo[f"tA{k}_c"] = (geo.get(f"tA{k}_c", 0) + creuser(t) * np.ones(3, np.float32)).astype(np.float32)
    return geo


def imprimer(m, geo, fiches, mats, alea, taille, sauf=()):
    """Sur une scène sur quatre, un motif de couleur fin (morceau d'une vraie image) couvre une matière ou une pièce : que de la couleur, jamais une frontière.

    `sauf` : matières que seule leur couleur distingue d'une autre, laissées sans motif."""
    from labo.sim2.banque import imprimes

    motifs = imprimes()
    if not motifs or alea.random() > 0.25:
        return
    for k in alea.sample(range(len(mats)), min(len(mats), alea.choice([1, 1, 2]))):
        if mats[k] is None or mats[k]["metal"] or mats[k].get("verre") or "mesuree" in mats[k] or k in sauf:
            continue
        ref = alea.choice(motifs)
        fiches[k]["tuileC"], fiches[k]["coteC"] = list(ref), alea.uniform(0.8, 3) * taille
        geo["rho"][np.repeat(m.mat == k, 3)] = np.clip(M.Fiches.lire(ref, "moyenne"), 0.003, 0.95)


def ampleur(x):
    """Les états au hasard donnaient un grain trop faible sur le poli et trop fort sur le mat (E085) : on les recentre."""
    return 1.3 if x["metal"] or x["r"] < 0.3 else 0.7 if x["r"] > 0.45 else 1.0


def corriger_metaux(mats, alea, pas, E, regle=None):
    """Loi v2 : un métal gris renvoie ce que renvoie ce métal (il paraît sombre parce qu'il reflète du noir), puis une partie des polis prend un coeur et un halo.

    Seuls l'acier, l'étain et le fer noirci restent parfois sombres : bruni, fonte, oxyde. La teinte ne change pas, donc la règle de séparation non plus."""
    def tient(y, z, x):  # une paire aux reflets proches (loi v3) peut le rester, une paire nette ne doit pas le devenir
        return M.separables(y, z, pas) or regle is not None and not M.separables(x, z, pas) and regle(y, z, pas)

    def garder(k, y):
        if all(tient(y, z, mats[k]) for j, z in enumerate(mats) if z is not None and j != k):
            mats[k] = y

    for k, x in enumerate(mats):
        if x is None or "mesuree" in x or x["metal"] and x["nom"] not in M.METAUX:  # les métaux des chaussures ont leurs propres noms
            continue
        if x["metal"]:
            avant = sum(x["f0"]) / sum(M.METAUX[x["nom"]])
            sombre = x["nom"] in ("acier", "etain", "fer_noirci") and alea.random() < 0.12
            niveau = alea.uniform(0.35, 0.7) if sombre else alea.uniform(0.85, 1.02)
            garder(k, x | {"f0": [min(0.98, f * niveau / avant) for f in x["f0"]]})
        garder(k, E.poli(alea, mats[k]))


def recette(desc, commit=""):
    """Tout ce qu'il faut garder d'une scène pour la refaire."""
    return {"graine": desc["graine_usine"], "famille": desc["famille"], "jumeau": desc["jumeau"], "commit": commit, **({"tour": True} if desc.get("tour") else {}),
            **({k: desc[k] for k in ("loi", "proches") if k in desc})}
