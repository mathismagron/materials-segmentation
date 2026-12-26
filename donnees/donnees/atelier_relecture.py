"""Atelier de relecture, dans le navigateur. Lancement : `python -m donnees relire <objet>`.

La page est celle de l'atelier de peinture (`atelier.html`), complétée par `relecture.js` : doutes, paires et retouches
en 3D. L'état et le journal sont dans `relecture.py`, les photos prêtes à afficher dans `photos.py`.
"""

import json
import socket
import threading
import time
import urllib.error
import urllib.request
import webbrowser
import zlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib.resources import files
from urllib.parse import parse_qs, unquote, urlsplit

import numpy as np

from . import annotation, cellules, commun, geometrie, photos, relecture

POSES_CONSEILLEES = 12


class AtelierRelecture:
    def __init__(self, relu, processus=3):
        self.relu = relu
        self.obj, self.surface = relu.surface.obj, relu.surface
        self.jeton = f"{relu.objet}-{int(time.time())}"
        # Une page laissée ouverte sur un autre objet ne doit pas écrire ici : chaque geste dit à quelle relecture il va.
        self.identite = "/".join((relu.jeu, relu.objet, relu.proposition, relu.relecteur))
        self.poses = list(range(self.obj.n_poses))
        self.paires = [self._paire(p) for p in relu.paires]
        self.photos = photos.Preparation(relu.jeu, relu.objet, relu.tier, self._ordre(), processus)
        self.reglages = photos.echelle(self.obj)
        self._cadres, self._verrou_cadres = (None, {}), threading.Lock()
        # Fait d'avance : sur un grand objet, chercher une zone dans toutes les poses prend plusieurs secondes.
        threading.Thread(target=self.poses_zone, args=(0,), daemon=True).start()

    def _ordre(self):
        """Poses utiles aux doutes et aux paires d'abord."""
        premieres = [v["pose"] for z in self.relu.questions() for v in z.get("vues", [])]
        premieres += [c["pose"] for p in self.paires for choix in p["choix"][:1] for c in choix.values()]
        return list(dict.fromkeys([*premieres, *self.poses]))

    def poses_point(self, point, normale):
        """Poses qui voient un point de la surface, de la plus de face à la plus rasante, avec le pixel touché."""
        point, normale = np.asarray(point, float), np.asarray(normale, float)
        trouvees = []
        for k in self.poses:
            v, u, z = (x[0] for x in self.obj.projeter(k, point[None]))
            zone = self.surface.zone(k)
            i, j = round(v) - zone[0].start, round(u) - zone[1].start
            carte = self.surface.carte(k)
            if not (0 <= i < carte.shape[0] and 0 <= j < carte.shape[1]) or carte[i, j] < 0:
                continue
            _, _, z_vu = self.obj.projeter(k, self.surface.position[carte[i, j]][None])
            vers = self.obj.C[k] - point
            face = float(vers @ normale / np.linalg.norm(vers))
            if z - z_vu[0] < 3 * self.surface.pixel and face > 0.1:
                trouvees.append({"pose": k, "v": float(v - zone[0].start), "u": float(u - zone[1].start), "face": face})
        return sorted(trouvees, key=lambda t: -t["face"])

    def _paire(self, p):
        """Choix de vues d'une paire : les poses qui montrent les deux points, sinon la meilleure pose de chacun."""
        a, b = (self.poses_point(p[c]["point"], p[c]["normale"]) for c in "ab")
        voit_b = {t["pose"]: t for t in b}
        choix = [{"a": t, "b": voit_b[t["pose"]]} for t in a if t["pose"] in voit_b]
        choix.sort(key=lambda c: -min(c["a"]["face"], c["b"]["face"]))
        if not choix:
            choix = [{"a": x, "b": y} for x, y in zip(a, b, strict=False)]
        voulue = p.get("pose")
        choix.sort(key=lambda c: c["a"]["pose"] != voulue)
        return {"id": p["id"], "choix": choix[:POSES_CONSEILLEES], "led": p.get("led"),
                "proposition": {c: p.get(c) for c in ("reponse", "confiance", "raison", "auteur")}}

    def session(self):
        r = self.relu
        annotateur = r.legende_depart.get("annotateur", r.proposition)
        return {"relecture": True, "jeton": self.jeton, "identite": self.identite, "objet": r.objet, "annotateur": r.relecteur, "tier": r.tier,
                "poses": self.poses, "depuis": r.proposition, "materiaux": [], "n_led": self.obj.n_led,
                "auteur_proposition": annotateur, "questions": r.questions(), "paires": self.paires,
                "reglages": self.reglages, "etat": r.etat(), "resume": r.legende_depart.get("resume", "")}

    def info(self, k):
        self.photos.attendre(k)
        zone = self.surface.zone(k)
        return {"pose": k, "v0": zone[0].start, "u0": zone[1].start, "hauteur": zone[0].stop - zone[0].start,
                "largeur": zone[1].stop - zone[1].start, "pleine": [self.obj.hauteur, self.obj.largeur]}

    def poses_zone(self, numero):
        """Poses qui voient le mieux une zone, avec son cadre dans chacune. Calculé pour toutes les zones à la fois, puis gardé."""
        with self._verrou_cadres:
            zone = self.relu.zone.copy()
            cle = zlib.crc32(zone.tobytes())
            if self._cadres[0] != cle:
                trouvees = {}
                for k in self.poses:
                    carte = self.surface.carte(k)
                    pas = 2 if carte.size > 400_000 else 1
                    carte = carte[::pas, ::pas]
                    lignes, colonnes = np.nonzero(carte >= 0)
                    numeros = zone[carte[lignes, colonnes]]
                    ordre = np.argsort(numeros, kind="stable")
                    presents, debuts = np.unique(numeros[ordre], return_index=True)
                    for n, ici in zip(presents, np.split(ordre, debuts[1:]), strict=True):
                        v, u = pas * lignes[ici], pas * colonnes[ici]
                        cadre = [int(np.percentile(x, q)) for q in (1, 99) for x in (u, v)]
                        trouvees.setdefault(int(n), []).append({"pose": k, "pixels": pas**2 * len(ici), "cadre": cadre})
                self._cadres = cle, {n: sorted(t, key=lambda x: -x["pixels"]) for n, t in trouvees.items()}
            return self._cadres[1].get(numero, [])

    def suivre(self, k, v, u, vers):
        """Pixel de la pose `vers` qui montre le même point que le pixel (v, u) de la pose `k`."""
        carte = self.surface.carte(k)
        i, j = int(np.clip(v, 0, carte.shape[0] - 1)), int(np.clip(u, 0, carte.shape[1] - 1))
        if carte[i, j] < 0:
            lignes, colonnes = np.nonzero(carte >= 0)
            proche = np.argmin((lignes - i) ** 2 + (colonnes - j) ** 2)
            i, j = lignes[proche], colonnes[proche]
        v2, u2, _ = self.obj.projeter(vers, self.surface.position[carte[i, j]][None])
        zone = self.surface.zone(vers)
        return {"v": float(v2[0] - zone[0].start), "u": float(u2[0] - zone[1].start)}

    def geste(self, nom, d):
        r = self.relu
        if nom == "doute":
            r.repondre_doute(d["zone"], d["statut"], d.get("matiere"), d.get("finition"), d.get("commentaire", ""),
                             d.get("texte", ""))
        elif nom == "paire":
            r.repondre_paire(d["paire"], d["reponse"], d.get("confiance", "sure"), d.get("commentaire", ""))
        elif nom == "nouvelle_zone":
            r.nouvelle_zone(d["nom"], d["statut"], d.get("matiere"), d.get("raison", ""), d.get("finition"))
        elif nom == "modifier_zone":
            r.modifier_zone(d["zone"], **d["changements"])
        elif nom == "annuler":
            return {"geste": r.annuler(), "etat": r.etat()}
        elif nom == "retablir":
            return {"geste": r.retablir(), "etat": r.etat()}
        elif nom == "valider":
            return {"bilan": r.valider(), "etat": r.etat(), "dossier": str(r.dossier)}
        else:
            raise ValueError(f"geste inconnu : {nom}")
        return {"etat": r.etat()}

    def une_fois(self, cle, action):
        """Comme `Relecture.une_fois`, avec la même réponse pour un geste renvoyé que pour un geste neuf."""
        reponse, deja = self.relu.une_fois(cle, action)
        if deja is None:
            return reponse
        cible = next((g for g in self.relu.journal if g["n"] == deja.get("cible")), None)
        return {"etat": self.relu.etat(), "geste": cible, "peintes": deja.get("peintes", 0), "bilan": deja.get("bilan"),
                "dossier": str(self.relu.dossier)}

    def peindre(self, k, numero, boite, corps):
        v0, u0, h, w = boite
        masque = np.zeros(self.surface.carte(k).shape, bool)
        masque[v0:v0 + h, u0:u0 + w] = np.frombuffer(corps, np.uint8).reshape(h, w) > 0
        geste = self.relu.peindre(k, numero, masque)
        return {"peintes": geste["peintes"] if geste else 0, "etat": self.relu.etat()}


def gestionnaire(atelier):
    ressources = files("donnees")
    page = ressources.joinpath("atelier.html").read_bytes()
    statiques = {"relecture.js": "text/javascript; charset=utf-8", "relecture.css": "text/css; charset=utf-8"}

    class Gestionnaire(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *args):
            pass

        def repondre(self, corps, type_contenu="application/json", code=200, garder=False):
            if isinstance(corps, (dict, list)):
                corps = json.dumps(corps, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", type_contenu)
            self.send_header("Content-Length", str(len(corps)))
            self.send_header("Cache-Control", "max-age=86400" if garder else "no-store")
            self.end_headers()
            self.wfile.write(corps)

        def essayer(self, action):
            try:
                action()
            except (BrokenPipeError, ConnectionError):
                pass
            except (ValueError, KeyError, StopIteration) as erreur:
                self.repondre({"erreur": str(erreur) or repr(erreur)}, code=400)
            except Exception as erreur:
                self.repondre({"erreur": repr(erreur)}, code=500)

        def do_GET(self):
            self.essayer(self._get)

        def _get(self):
            adresse = urlsplit(self.path)
            parties, d = adresse.path.strip("/").split("/"), parse_qs(adresse.query)
            if parties == [""]:
                return self.repondre(page, "text/html; charset=utf-8")
            if parties[0] in statiques:
                return self.repondre(ressources.joinpath(parties[0]).read_bytes(), statiques[parties[0]])
            if parties == ["api", "session"]:
                return self.repondre(atelier.session())
            if parties == ["api", "avancement"]:
                return self.repondre(atelier.photos.avancement())
            if parties[:2] == ["api", "zone"]:
                return self.repondre(atelier.poses_zone(int(parties[2])))
            if parties == ["api", "suivre"]:
                return self.repondre(atelier.suivre(int(d["pose"][0]), float(d["v"][0]), float(d["u"][0]),
                                                    int(d["vers"][0])))
            if parties[:2] == ["api", "pose"]:
                k, quoi = int(parties[2]), parties[3]
                if k not in atelier.poses:
                    raise ValueError(f"pose inconnue : {k}")
                if quoi == "info":
                    return self.repondre(atelier.info(k))
                if quoi == "vue":
                    nom = parties[4].rsplit(".", 1)[0]
                    if nom not in {*photos.VUES, "vignette", *(f"led{i}" for i in range(atelier.obj.n_led))}:
                        raise ValueError(f"image inconnue : {nom}")
                    if nom == "vignette" and not photos.prete(*atelier.photos.cle, k):
                        return self.repondre({"erreur": "en préparation"}, code=404)
                    chemin = atelier.photos.attendre(k) / f"{nom}.jpg"
                    return self.repondre(chemin.read_bytes(), "image/jpeg", garder=True)
                if quoi == "fines":
                    fine = atelier.relu.carte_fine(k)
                    return self.repondre(b"" if fine is None else fine.tobytes(), "application/octet-stream")
                if quoi == "zones":
                    return self.repondre(atelier.relu.carte(k).tobytes(), "application/octet-stream")
            self.repondre({"erreur": "introuvable"}, code=404)

        def do_POST(self):
            corps = self.rfile.read(int(self.headers.get("Content-Length", 0)))
            self.essayer(lambda: self._post(corps))

        def _post(self, corps):
            # Une page d'un autre site ouverte dans le même navigateur ne doit pas pouvoir écrire ici.
            origine = self.headers.get("Origin")
            if origine and urlsplit(origine).netloc != self.headers.get("Host"):
                return self.repondre({"erreur": "origine refusée"}, code=403)
            if unquote(self.headers.get("X-Relecture", "")) != atelier.identite:
                return self.repondre({"erreur": f"l'atelier ouvert ici est celui de {atelier.relu.objet}, relu par "
                                                f"{atelier.relu.relecteur}"}, code=409)
            adresse = urlsplit(self.path)
            parties, d = adresse.path.strip("/").split("/"), parse_qs(adresse.query)
            cle = self.headers.get("X-Geste")
            if parties[:2] == ["api", "geste"]:
                return self.repondre(atelier.une_fois(cle, lambda: atelier.geste(parties[2], json.loads(corps or b"{}"))))
            if parties[:2] == ["api", "pose"] and parties[3] == "peindre":
                boite = [int(x) for x in d["boite"][0].split(",")]
                return self.repondre(atelier.une_fois(cle, lambda: atelier.peindre(int(parties[2]), int(d["zone"][0]), boite,
                                                                                  corps)))
            self.repondre({"erreur": "introuvable"}, code=404)

    return Gestionnaire


def _deja_ouverte(ouvert):
    """Adresse d'un atelier déjà lancé sur cette relecture, s'il répond encore."""
    try:
        contenu = json.loads(ouvert.read_text())
        with urllib.request.urlopen(contenu["adresse"] + "api/session", timeout=2) as reponse:
            return contenu["adresse"] if json.load(reponse)["jeton"] == contenu["jeton"] else None
    except (OSError, ValueError, KeyError, urllib.error.URLError):
        return None


def _serveur(port, atelier):
    """Premier port libre à partir de `port`. Sous Windows, deux serveurs peuvent partager un port sans erreur."""
    for essai in range(port, port + 20) if port else [0]:
        if essai:
            with socket.socket() as s:
                s.settimeout(0.3)
                if s.connect_ex(("127.0.0.1", essai)) == 0:
                    continue
        try:
            return ThreadingHTTPServer(("127.0.0.1", essai), gestionnaire(atelier))
        except OSError:
            continue
    raise OSError(f"aucun port libre entre {port} et {port + 19}")


def creer(jeu, objet, proposition, relecteur, tier="d8", port=8765, avancement=lambda part, texte: None):
    atelier = AtelierRelecture(relecture.Relecture(jeu, objet, tier, proposition, relecteur, avancement))
    return atelier, _serveur(port, atelier)


def tier_proposition(jeu, objet, proposition):
    chemin = annotation.dossier(jeu, objet, proposition) / "materiaux.json"
    if not chemin.exists():
        raise SystemExit(f"Pas de proposition « {proposition} » pour {objet} : {chemin} n'existe pas.")
    return json.loads(chemin.read_text(encoding="utf-8")).get("tier", "d8")


def lancer(jeu, objet, proposition, relecteur, tier=None, port=8765, ouvrir=True):
    tier = tier or tier_proposition(jeu, objet, proposition)
    dossier = annotation.dossier(jeu, objet, relecture.nom_dossier(proposition, relecteur))
    ouvert = dossier / "atelier_ouvert.json"
    # Deux ateliers sur le même journal s'écraseraient : le second s'arrête, même pendant la préparation du premier.
    verrou = commun.Verrou(dossier / "verrou")
    if not verrou.prendre():
        adresse = _deja_ouverte(ouvert)
        if not adresse:
            print("Cette relecture se prépare déjà dans une autre fenêtre : la page s'y ouvrira toute seule.")
            return
        print(f"La relecture est déjà ouverte : {adresse}")
        if ouvrir:
            webbrowser.open(adresse)
        return
    try:
        _servir(jeu, objet, proposition, relecteur, tier, port, ouvrir, ouvert)
    except FileNotFoundError as erreur:
        conseil = f" Pour la télécharger : python -m donnees assurer martine {objet} --tiers {tier}" if jeu == "martine" else ""
        raise SystemExit(f"\nDonnée manquante : {erreur.filename or erreur}.{conseil}") from erreur
    except ValueError as erreur:
        raise SystemExit(f"\nImpossible d'ouvrir la relecture : {erreur}") from erreur
    finally:
        verrou.rendre()


def _servir(jeu, objet, proposition, relecteur, tier, port, ouvrir, ouvert):
    if not cellules.pret(geometrie.charger(jeu, objet, tier)):
        print("Première ouverture de cet objet : préparation du maillage, une à deux minutes, une seule fois.")

    def avancement(part, texte):
        print(f"\r  {part:4.0%}  {texte:<40}", end="", flush=True)

    atelier, serveur = creer(jeu, objet, proposition, relecteur, tier, port, avancement)
    adresse = f"http://127.0.0.1:{serveur.server_address[1]}/"
    ouvert.write_text(json.dumps({"adresse": adresse, "jeton": atelier.jeton}))
    faits = len(atelier.relu.gestes()[0])
    print(f"\n{objet}, proposition « {proposition} », relecteur {relecteur}. "
          + (f"Reprise : {faits} gestes déjà enregistrés." if faits else "Nouvelle relecture."))
    print(f"Atelier ouvert sur {adresse}\nTout s'enregistre au fur et à mesure. Fermer : Ctrl+C dans cette fenêtre.")
    if ouvrir:
        threading.Timer(0.3, webbrowser.open, [adresse]).start()
    try:
        serveur.serve_forever()
    except KeyboardInterrupt:
        print("\nFermé. La même commande reprend où vous en étiez.")
    finally:
        atelier.photos.arret.set()
        serveur.server_close()
        ouvert.unlink(missing_ok=True)


def proposition_par_defaut(jeu, objet):
    """Dernière proposition à zones de l'objet, hors relectures. Erreur claire s'il n'y en a pas."""
    base = annotation.dossier_verite(jeu, objet) / "annotation"
    candidates = [p.parent for p in base.glob("*/zone_faces.npy") if "_relu_" not in p.parent.name]
    if not candidates:
        raise SystemExit(f"Pas de proposition à relire pour {objet} dans {base}")
    return max(candidates, key=lambda p: (p / "zone_faces.npy").stat().st_mtime).name
