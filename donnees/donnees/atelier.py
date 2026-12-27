"""Atelier de peinture des matériaux, dans le navigateur. Lancement : `python -m donnees peindre <objet> <annotateur>`.

Un petit serveur local sert les images de chaque pose et enregistre la peinture. Pour chaque pose, il écrit sous
`verite/annotation/<annotateur>/<tier>/` :

- `pose_KK.png` : étiquette de chaque pixel, 0 = sans avis
- `pose_KK_touche.png` : 1 là où l'annotateur a peint ou gommé lui-même, 0 là où l'étiquette vient de la
  pré-annotation qu'il a laissée telle quelle

`fusion.py` donne plus de poids aux pixels touchés qu'aux pixels repris de la pré-annotation.
"""

import io
import json
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib.resources import files

import numpy as np
from PIL import Image

from . import annotation, geometrie, labels, peinture

VUES = ["maximum", "minimum", "ecart"]


def png(tableau, mode=None):
    tampon = io.BytesIO()
    Image.fromarray(tableau, mode=mode).save(tampon, format="PNG", compress_level=1)
    return tampon.getvalue()


def chemin_touche(jeu, objet, annotateur, tier, k):
    return annotation.dossier(jeu, objet, annotateur) / tier / f"pose_{k:02d}_touche.png"


class Atelier:
    def __init__(self, jeu, objet, annotateur, tier, poses, depuis=None):
        self.jeu, self.objet, self.annotateur, self.tier = jeu, objet, annotateur, tier
        self.poses = list(poses)
        self.depuis = depuis
        self.obj = geometrie.charger(jeu, objet, tier)
        self.verrou = threading.Lock()
        self.cache = {}
        self._faces_depuis = None
        self.ignorer_dos = False
        if depuis:
            peinture.reprendre_legende(jeu, objet, annotateur, depuis)
            self.ignorer_dos = annotation.materiaux(jeu, objet, depuis).get("ignorer_dos", False)

    def noms(self):
        return [m["nom"] for m in annotation.materiaux(self.jeu, self.objet, self.annotateur)["materiaux"]]

    def ajouter(self, nom):
        annotation.materiaux(self.jeu, self.objet, self.annotateur, [nom])
        return self.noms()

    def faces_depuis(self):
        if self._faces_depuis is None:
            self._faces_depuis = annotation.faces_annotateur(self.jeu, self.objet, self.depuis)
        return self._faces_depuis

    def pose(self, k):
        with self.verrou:
            if k not in self.cache:
                donnees = peinture.charger_pose(self.obj, k, None)
                self.cache[k] = {
                    "zone": donnees["zone"],
                    "forme": donnees["forme"],
                    "masque": donnees["masque"].astype(np.uint8),
                    "vues": {nom: (donnees[nom] * 255).astype(np.uint8) for nom in VUES},
                    "leds": (donnees["leds"] * 255).astype(np.uint8),
                }
                if len(self.cache) > 6:
                    del self.cache[next(iter(self.cache))]
            return self.cache[k]

    def precharger(self, k):
        threading.Thread(target=self.pose, args=(k,), daemon=True).start()

    def info(self, k):
        p = self.pose(k)
        v, u = p["zone"]
        return {"pose": k, "v0": int(v.start), "u0": int(u.start), "hauteur": int(v.stop - v.start),
                "largeur": int(u.stop - u.start), "pleine": [int(x) for x in p["forme"]]}

    def vue(self, k, nom):
        p = self.pose(k)
        if nom.startswith("led"):
            return png(p["leds"][int(nom[3:])])
        return png(p["vues"][nom])

    def reference(self, k):
        """Projection de la pré-annotation, recadrée, pour le calque de référence. Zéros sans pré-annotation."""
        p = self.pose(k)
        if not self.depuis:
            return np.zeros(p["masque"].shape, np.uint8)
        with self.verrou:
            if "reference" not in p:
                carte = labels.projeter(self.obj, self.faces_depuis(), k, ignorer_dos=self.ignorer_dos)
                carte[carte == labels.NON_COUVERT] = 0
                p["reference"] = carte[p["zone"]].copy()
        return p["reference"]

    def depart(self, k):
        """Étiquettes et pixels touchés de départ, recadrés : l'enregistrement de l'annotateur, sinon la pré-annotation."""
        p = self.pose(k)
        zone = p["zone"]
        chemin = annotation.chemin_carte(self.jeu, self.objet, self.annotateur, self.tier, k)
        carte = annotation.lire_carte(chemin)
        if carte is not None:
            touche = annotation.lire_carte(chemin_touche(self.jeu, self.objet, self.annotateur, self.tier, k))
            touche = touche if touche is not None else (carte > 0).astype(np.uint8)
            return carte[zone].copy(), touche[zone].copy()
        if self.depuis:
            reference = self.reference(k)
            return reference.copy(), np.zeros(reference.shape, np.uint8)
        forme = p["masque"].shape
        return np.zeros(forme, np.uint8), np.zeros(forme, np.uint8)

    def enregistrer(self, k, corps):
        p = self.pose(k)
        zone = p["zone"]
        h, w = p["masque"].shape
        tableau = np.frombuffer(corps, np.uint8)
        if tableau.size != 2 * h * w:
            raise ValueError(f"taille reçue {tableau.size}, attendue {2 * h * w}")
        etiquettes, touche = tableau[: h * w].reshape(h, w), tableau[h * w:].reshape(h, w)
        for chemin, valeurs in ((annotation.chemin_carte(self.jeu, self.objet, self.annotateur, self.tier, k), etiquettes),
                                (chemin_touche(self.jeu, self.objet, self.annotateur, self.tier, k), touche)):
            pleine = np.zeros(p["forme"], np.uint8)
            pleine[zone] = valeurs
            annotation.ecrire_carte(chemin, pleine)
        return {"enregistre": True, "peints": int((etiquettes > 0).sum()), "touches": int((touche > 0).sum())}


def gestionnaire(atelier):
    page = files("donnees").joinpath("atelier.html").read_bytes()

    class Gestionnaire(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def repondre(self, corps, type_contenu="application/json", code=200):
            if isinstance(corps, (dict, list)):
                corps = json.dumps(corps, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", type_contenu)
            self.send_header("Content-Length", str(len(corps)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(corps)

        def do_GET(self):
            try:
                parties = self.path.split("?")[0].strip("/").split("/")
                if parties == [""]:
                    return self.repondre(page, "text/html; charset=utf-8")
                if parties == ["api", "session"]:
                    return self.repondre({"objet": atelier.objet, "annotateur": atelier.annotateur,
                                          "tier": atelier.tier, "poses": atelier.poses, "depuis": atelier.depuis,
                                          "materiaux": atelier.noms(), "n_led": atelier.obj.n_led})
                if parties[:2] == ["api", "pose"]:
                    k, quoi = int(parties[2]), parties[3]
                    if quoi == "info":
                        suivante = atelier.poses[(atelier.poses.index(k) + 1) % len(atelier.poses)]
                        reponse = atelier.info(k)
                        atelier.precharger(suivante)
                        return self.repondre(reponse)
                    if quoi == "vue":
                        return self.repondre(atelier.vue(k, parties[4].removesuffix(".png")), "image/png")
                    if quoi == "masque":
                        return self.repondre(atelier.pose(k)["masque"].tobytes(), "application/octet-stream")
                    if quoi == "reference":
                        return self.repondre(atelier.reference(k).tobytes(), "application/octet-stream")
                    if quoi == "etiquettes":
                        etiquettes, touche = atelier.depart(k)
                        return self.repondre(etiquettes.tobytes() + touche.tobytes(), "application/octet-stream")
                self.repondre({"erreur": "introuvable"}, code=404)
            except Exception as erreur:
                self.repondre({"erreur": repr(erreur)}, code=500)

        def do_POST(self):
            try:
                longueur = int(self.headers.get("Content-Length", 0))
                corps = self.rfile.read(longueur)
                parties = self.path.strip("/").split("/")
                if parties[:2] == ["api", "pose"] and parties[3] == "enregistrer":
                    return self.repondre(atelier.enregistrer(int(parties[2]), corps))
                if parties == ["api", "materiaux"]:
                    return self.repondre({"materiaux": atelier.ajouter(json.loads(corps)["nom"])})
                self.repondre({"erreur": "introuvable"}, code=404)
            except Exception as erreur:
                self.repondre({"erreur": repr(erreur)}, code=500)

    return Gestionnaire


def lancer(jeu, objet, annotateur, tier, poses, depuis=None, port=8765, ouvrir=True):
    atelier = Atelier(jeu, objet, annotateur, tier, poses, depuis)
    serveur = ThreadingHTTPServer(("127.0.0.1", port), gestionnaire(atelier))
    adresse = f"http://127.0.0.1:{serveur.server_address[1]}/"
    print(f"Atelier ouvert sur {adresse} (Ctrl+C pour arrêter)")
    atelier.precharger(atelier.poses[0])
    if ouvrir:
        webbrowser.open(adresse)
    try:
        serveur.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        serveur.server_close()
