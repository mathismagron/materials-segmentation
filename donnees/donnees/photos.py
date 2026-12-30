"""Photos d'un objet prêtes à afficher, une par lumière et par pose, gardées en JPEG dans le cache.

Lire 30 images EXR à chaque changement de pose prend plusieurs secondes. Ici, une pose se prépare une seule fois. Toutes
les poses ont la même échelle : deux points de deux poses différentes se comparent à l'œil.
"""

import json
import os
import threading
from concurrent.futures import ProcessPoolExecutor
from concurrent.futures.process import BrokenProcessPool

import numpy as np
from PIL import Image

from . import cellules, commun, geometrie

VUES = ("maximum", "mediane", "minimum", "ecart")
GAMMA = 2.2
QUALITE = 90
COTE_VIGNETTE = 150
CENTILE = 99.0


def dossier(jeu, objet, tier):
    return commun.interne("cache", "photos", f"{jeu}_{objet}_{tier}", "x").parent


def _lire(obj, k, zone):
    noire = obj.noire(k)[zone]
    return np.stack([np.maximum(obj.image(k, led)[zone] - noire, 0) for led in range(obj.n_led)])


def echelle(obj):
    """Niveau affiché en blanc : médiane, sur six poses, du 99e centile du maximum des lumières dans le masque.

    `gain_mediane` : ce qu'il faut ajouter de clarté à la vue sans reflets pour qu'elle se lise comme la vue de toutes les
    lampes. Sur un objet sombre et brillant, elle serait presque noire.
    """
    chemin = dossier(obj.jeu, obj.nom, obj.tier) / "echelle.json"
    if chemin.exists():
        contenu = json.loads(chemin.read_text())
        if contenu.get("version") == 2:
            return contenu
    niveaux, milieux, sans_reflet, clairs, clairs_median = [], [], [], [], []
    for k in np.unique(np.linspace(0, obj.n_poses - 1, 6).round().astype(int)):
        masque = obj.masque(k)
        zone = cellules.cadre(masque)
        leds = _lire(obj, k, zone)
        maximum = leds[:: max(obj.n_led // 10, 1)].max(0).mean(-1)[masque[zone]]
        mediane = obj.sans_reflets(leds).mean(-1)[masque[zone]]
        sans_reflet.append(np.median(mediane))
        clairs.append(np.percentile(maximum, 85))
        clairs_median.append(np.percentile(mediane, 97))
        niveaux.append(np.percentile(maximum, CENTILE))
        milieux.append(np.median(maximum))
    blanc = max(float(np.median(niveaux)), 1e-9)
    # Réglage de départ de la luminosité : le milieu de l'objet passe à un gris moyen sombre, les reflets saturent.
    # Un objet presque blanc ne doit pas être brûlé pour autant : ses parties claires restent sous le blanc de l'écran.
    def ton(valeurs):
        return max((float(np.median(valeurs)) / blanc) ** (1 / GAMMA), 1e-3)

    luminosite = float(np.clip(min(max(0.34 / ton(milieux), 1), 0.95 / ton(clairs)), 0.5, 4))
    luminosite = round(luminosite * 100 / 5) * 5
    gain = min(ton(milieux) / ton(sans_reflet), 0.92 / (ton(clairs_median) * luminosite / 100))
    contenu = {"version": 2, "blanc": blanc, "luminosite": luminosite, "gain_mediane": round(float(np.clip(gain, 0.5, 3)), 2)}
    chemin.write_text(json.dumps(contenu))
    return contenu


def verifier_cache(obj):
    """Efface les images préparées à partir de photos qui ont changé depuis."""
    base = dossier(obj.jeu, obj.nom, obj.tier)
    actuelles = {str(k): commun.empreinte(p for p in obj.fichiers_images(k) if p.exists()) for k in range(obj.n_poses)}
    chemin = base / "empreintes.json"
    anciennes = json.loads(chemin.read_text()) if chemin.exists() else None
    if anciennes is not None and anciennes != actuelles:
        (base / "echelle.json").unlink(missing_ok=True)
        for motif in ("vignette", "eclairee"):
            for image in base.glob(f"pose_*/{motif}.jpg"):
                image.unlink()
    chemin.write_text(json.dumps(actuelles))


def prete(jeu, objet, tier, k):
    return (dossier(jeu, objet, tier) / f"pose_{k:02d}" / "vignette.jpg").exists()


def preparer_pose(jeu, objet, tier, k):
    """Écrit les images de la pose `k`. La vignette vient en dernier : sa présence dit que la pose est complète."""
    base = dossier(jeu, objet, tier) / f"pose_{k:02d}"
    if prete(jeu, objet, tier, k):
        return base
    obj = geometrie.charger(jeu, objet, tier)
    blanc = echelle(obj)["blanc"]
    masque = obj.masque(k)
    zone = cellules.cadre(masque)
    leds = _lire(obj, k, zone)
    base.mkdir(parents=True, exist_ok=True)

    def ecrire(nom, image):
        ton = (np.clip(image / blanc, 0, 1) ** (1 / GAMMA) * 255 + 0.5).astype(np.uint8)
        provisoire = base / f"{nom}.{os.getpid()}.{threading.get_ident()}.tmp"
        Image.fromarray(ton).save(provisoire, format="JPEG", quality=QUALITE, subsampling=0)
        provisoire.replace(base / f"{nom}.jpg")
        return ton

    for led in range(obj.n_led):
        ecrire(f"led{led}", leds[led])
    maximum, minimum = leds.max(0), leds.min(0)
    ton = ecrire("maximum", maximum)
    ecrire("minimum", minimum)
    ecrire("mediane", obj.sans_reflets(leds))
    ecrire("ecart", maximum - minimum)
    petite = Image.fromarray(np.clip(ton.astype(np.float32) * (echelle(obj)["luminosite"] + 100) / 200, 0, 255).astype(np.uint8))
    petite.thumbnail((COTE_VIGNETTE, COTE_VIGNETTE))
    provisoire = base / f"vignette.{os.getpid()}.{threading.get_ident()}.tmp"
    petite.save(provisoire, format="JPEG", quality=85)
    provisoire.replace(base / "vignette.jpg")
    return base


def eclairee(jeu, objet, tier, k):
    """Chemin d'une vue de plus, faite à la demande : chaque pixel sous les lampes qui l'éclairent le mieux, la plus forte mise à part.

    Dans la vue sans reflets, l'ombre d'un pli grise le bord des deux tissus qui s'y rejoignent, et la limite y paraît décalée. Pas pour un objet
    brillant : ses reflets y restent.
    """
    chemin = preparer_pose(jeu, objet, tier, k) / "eclairee.jpg"
    if not chemin.exists():
        obj = geometrie.charger(jeu, objet, tier)
        leds = _lire(obj, k, cellules.cadre(obj.masque(k)))
        bas, haut = max(len(leds) - 4, 0), max(len(leds) - 1, 1)
        image = np.partition(leds, range(bas, len(leds)), axis=0)[bas:haut].mean(0)
        ton = (np.clip(image / echelle(obj)["blanc"], 0, 1) ** (1 / GAMMA) * 255 + 0.5).astype(np.uint8)
        provisoire = chemin.with_name(f"eclairee.{os.getpid()}.{threading.get_ident()}.tmp")
        Image.fromarray(ton).save(provisoire, format="JPEG", quality=QUALITE, subsampling=0)
        provisoire.replace(chemin)
    return chemin


class Preparation:
    """Prépare toutes les poses en arrière-plan, dans l'ordre demandé. `attendre` fait passer une pose devant."""

    def __init__(self, jeu, objet, tier, ordre, processus=3):
        self.cle = (jeu, objet, tier)
        verifier_cache(geometrie.charger(jeu, objet, tier))
        self.verrous = {k: threading.Lock() for k in ordre}
        self.restantes = [k for k in ordre if not prete(*self.cle, k)]
        self.total = len(ordre)
        self.arret = threading.Event()
        self.processus = processus
        self.erreur = None
        if self.restantes:
            echelle(geometrie.charger(jeu, objet, tier))
            threading.Thread(target=self._boucle, daemon=True).start()

    def _boucle(self):
        try:
            with ProcessPoolExecutor(self.processus) as executeur:
                for debut in range(0, len(self.restantes), self.processus):
                    if self.arret.is_set():
                        return
                    lot = self.restantes[debut:debut + self.processus]
                    taches = {k: executeur.submit(preparer_pose, *self.cle, k) for k in lot}
                    for k, tache in taches.items():
                        # Une photo illisible ne prive que sa pose, pas les suivantes.
                        try:
                            tache.result()
                        except BrokenProcessPool:
                            raise
                        except Exception as erreur:
                            self.erreur = f"pose {k} : {getattr(erreur, 'filename', None) or erreur}"
        except Exception as erreur:
            self.erreur = repr(erreur)

    def attendre(self, k):
        with self.verrous[k]:
            return preparer_pose(*self.cle, k)

    def avancement(self):
        return {"pretes": sum(prete(*self.cle, k) for k in self.verrous), "total": self.total, "erreur": self.erreur}
