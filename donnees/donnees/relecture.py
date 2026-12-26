"""Relecture d'une proposition d'annotation : doutes, paires et retouches, gardés à part de la proposition.

La proposition n'est jamais modifiée. Chaque geste du relecteur est une ligne de `journal.jsonl`, écrite sur le disque
avant de répondre au navigateur : une coupure ne fait perdre que le geste en cours. L'état affiché est la proposition,
plus les gestes non annulés, rejoués dans l'ordre. Tout va dans `annotation/<proposition>_relu_<relecteur>/` :

    journal.jsonl         un geste par ligne, avec son auteur et sa date. Annuler ajoute une ligne, n'en retire aucune
    coups/000012.npy      cellules repeintes par le geste 12 (`cellules.py`)
    proposition.json      empreinte de la proposition relue : une proposition refaite demande une nouvelle relecture
    materiaux.json, zone_faces.npy, materiau_faces.npy, paires.json, modifiees_faces.npy, fiche.md    écrits par `valider`

Gestes : `doute`, `paire`, `peindre`, `nouvelle_zone`, `modifier_zone`, `valider`, `annuler`, `retablir`.
"""

import copy
import hashlib
import json
import os
import threading
import time
import zipfile

import numpy as np

from . import annotation, cellules, commun, frontieres, zones

ZONE_OUBLIEE = "sans_avis"
RAISON_PAR_DEFAUT = "Doute du relecteur, raison à préciser."


def nom_dossier(proposition, relecteur):
    return f"{proposition}_relu_{relecteur}"


def lire_journal(chemin, reparer=False):
    """Gestes du journal. Une dernière ligne coupée est ignorée : son geste n'avait pas été confirmé.

    Avec `reparer`, remet aussi le fichier en état pour y écrire à la suite.
    """
    if not chemin.exists():
        return []
    lignes = chemin.read_bytes().split(b"\n")
    gestes, propre = [], b""
    for i, ligne in enumerate(lignes):
        if not ligne.strip(b" \r\0"):
            continue
        try:
            gestes.append(json.loads(ligne.decode("utf-8")))
        except ValueError as erreur:  # JSON coupé, ou accent coupé en deux
            if i < len(lignes) - 1:
                raise ValueError(f"{chemin} : ligne {i + 1} illisible") from erreur
            break
        propre += ligne + b"\n"
    if reparer and propre != b"\n".join(lignes):
        commun.remplacer(chemin, lambda f: f.write(propre))
    return gestes


def validation_en_vigueur(dossier):
    """Numéro de la dernière validation si aucun geste ne la suit, sinon `None`."""
    gestes = lire_journal(dossier / "journal.jsonl")
    return gestes[-1]["n"] if gestes and gestes[-1]["action"] == "valider" else None


class Relecture:
    def __init__(self, jeu, objet, tier, proposition, relecteur, avancement=lambda part, texte: None):
        self.jeu, self.objet, self.tier = jeu, objet, tier
        self.proposition, self.relecteur = proposition, relecteur
        self.verrou = threading.RLock()
        source = annotation.dossier(jeu, objet, proposition)
        self.source = source
        if not (source / "zone_faces.npy").exists():
            raise FileNotFoundError(f"pas de proposition « {proposition} » pour {objet} ({source})")
        self.legende_depart = zones.verifier(json.loads((source / "materiaux.json").read_text(encoding="utf-8")))
        self.dossier = annotation.dossier(jeu, objet, nom_dossier(proposition, relecteur))
        (self.dossier / "coups").mkdir(parents=True, exist_ok=True)
        self.journal = lire_journal(self.dossier / "journal.jsonl", reparer=True)
        self._verifier_proposition()
        self.surface = cellules.ouvrir(jeu, objet, tier, avancement)
        self.zone_depart, self.presentes_depart = self._cellules_depart(source / "zone_faces.npy")
        fines = source / "limites.npz"
        self.fines = frontieres.Fines(self.surface, fines) if fines.exists() else None
        if 0 in self.presentes_depart:
            numero = max((z["id"] for z in self.legende_depart["zones"]), default=0) + 1
            self.legende_depart["zones"].append({"id": numero, "nom": ZONE_OUBLIEE, "statut": "incertain", "matiere": None,
                                                 "raison": "La proposition ne dit rien de cette partie."})
            self.zone_depart[self.zone_depart == 0] = numero
            self.presentes_depart = (self.presentes_depart - {0}) | {numero}
        self.paires = (zones.lire_paires(source / "paires.json")["paires"] if (source / "paires.json").exists() else [])
        for chemin in (self.dossier / "coups").glob("*.npy"):
            # Trait écrit juste avant une coupure, sans sa ligne au journal : jamais confirmé, il ne sert à rien.
            if int(chemin.stem) > len(self.journal):
                chemin.unlink()
        self._cle = None
        self._coups = {}
        self._rejouer()

    # Lecture

    def _cellules_depart(self, chemin):
        """Zone de chaque cellule dans la proposition. Le calcul prend quelques secondes, il est gardé à côté du cache."""
        marque = f"{commun.empreinte([chemin])}_{len(self.surface)}"
        cache = self.surface.dossier / f"zones_{self.proposition}.npz"
        try:
            with np.load(cache) as z:
                if str(z["marque"]) == marque:
                    return z["zone"].copy(), set(z["presentes"].tolist())
        except (OSError, KeyError, ValueError, zipfile.BadZipFile):
            pass  # absent, ancien ou coupé pendant l'écriture : on le refait
        faces = np.load(chemin)
        if len(faces) != self.surface.n_faces:
            raise ValueError(f"{chemin} : {len(faces)} faces, le maillage en a {self.surface.n_faces}")
        zone, presentes = self.surface.depuis_faces(faces), np.unique(faces)
        commun.remplacer(cache, lambda f: np.savez(f, zone=zone, marque=marque, presentes=presentes))
        return zone.copy(), set(presentes.tolist())

    def _verifier_proposition(self):
        """Les gestes désignent des zones et des paires par leur numéro : ils ne valent que pour la même proposition."""
        resume = hashlib.sha256()
        for nom in ("materiaux.json", "zone_faces.npy", "paires.json"):
            if (self.source / nom).exists():
                resume.update((self.source / nom).read_bytes())
        chemin = self.dossier / "proposition.json"
        connue = json.loads(chemin.read_text())["empreinte"] if chemin.exists() else None
        if self.journal and connue not in (None, resume.hexdigest()):
            raise ValueError(f"la proposition « {self.proposition} » a changé depuis le début de cette relecture, qui compte "
                             f"{len(self.journal)} gestes. Donner un autre nom à la nouvelle proposition, ou relire sous un "
                             f"autre nom avec --relecteur. L'ancienne relecture reste dans {self.dossier}")
        chemin.write_text(json.dumps({"empreinte": resume.hexdigest()}))

    # État

    def gestes(self):
        """Gestes en vigueur, et gestes annulés qu'on peut rétablir."""
        faits, annules = [], []
        for geste in self.journal:
            if geste["action"] == "annuler":
                if faits:
                    annules.append(faits.pop())
            elif geste["action"] == "retablir":
                if annules:
                    faits.append(annules.pop())
            elif geste["action"] != "valider":  # une validation ne s'annule pas : tout geste qui la suit la lève
                faits.append(geste)
                annules = []
        return faits, annules

    def _rejouer(self):
        self.legende = copy.deepcopy(self.legende_depart)
        self.zone = self.zone_depart.copy()
        self.doutes, self.reponses = {}, {}
        for geste in self.gestes()[0]:
            self._appliquer(geste)

    @property
    def valide(self):
        """Dernière validation, si rien n'a changé depuis."""
        return self.journal[-1] if self.journal and self.journal[-1]["action"] == "valider" else None

    def zone_nommee(self, numero):
        return next(z for z in self.legende["zones"] if z["id"] == numero)

    def _matiere(self, nom):
        if nom and nom not in [m["nom"] for m in self.legende["materiaux"]]:
            self.legende["materiaux"].append({"nom": nom, "description": "ajoutée à la relecture"})
        return nom

    def _appliquer(self, geste):
        action = geste["action"]
        if action == "doute":
            # Chaque réponse repart de la zone proposée : changer d'avis n'y laisse pas de trace de la réponse d'avant.
            z = self.zone_nommee(geste["zone"])
            origine = next(o for o in self.legende_depart["zones"] if o["id"] == geste["zone"])
            z.clear()
            z.update(copy.deepcopy(origine), statut=geste["statut"], decide_par=geste["auteur"], decide_le=geste["date"])
            if geste["statut"] == "sur":
                # « La même matière » garde la finition proposée : la perdre effacerait la zone de la variante des finitions.
                gardee = origine.get("finition") if geste["matiere"] == origine.get("matiere") else None
                z["matiere"], z["finition"] = self._matiere(geste["matiere"]), geste.get("finition") or gardee
            elif origine["statut"] == "sur" or not origine.get("raison"):
                self._douter(z, geste.get("commentaire"))
            if geste.get("commentaire"):
                z["commentaire"] = geste["commentaire"]
            self.doutes[geste["zone"]] = geste
        elif action == "paire":
            self.reponses[geste["paire"]] = geste
        elif action == "peindre":
            ids = self._coup(geste)
            self.zone[ids] = geste["zone"] or self.zone_depart[ids]
        elif action == "nouvelle_zone":
            z = dict(geste["zone"], decide_par=geste["auteur"], decide_le=geste["date"])
            self._matiere(z.get("matiere"))
            self.legende["zones"].append(z)
        elif action == "modifier_zone":
            z = self.zone_nommee(geste["zone"])
            devient_incertaine = z["statut"] == "sur" and geste["changements"].get("statut") == "incertain"
            z.update(geste["changements"], decide_par=geste["auteur"], decide_le=geste["date"])
            if devient_incertaine:
                z["raison"] = self.legende_raison(geste["zone"])
                self._douter(z, geste["changements"].get("raison"))
            self._matiere(z.get("matiere"))

    def legende_raison(self, numero):
        return next((o.get("raison", "") for o in self.legende_depart["zones"] if o["id"] == numero), "")

    @staticmethod
    def _douter(z, raison):
        """La raison donnée par l'auteur disait pourquoi la zone était sûre : elle ne peut pas servir de raison du doute."""
        if z.get("raison"):
            z["raison_proposition"] = z["raison"]
        z["raison"] = raison or RAISON_PAR_DEFAUT

    def _coup(self, geste):
        numero = geste["n"]
        if numero not in self._coups:
            if geste["cellules"] != len(self.surface):
                raise ValueError("la découpe de la surface a changé depuis la relecture : rouvrir avec la même version")
            self._coups[numero] = np.load(self.dossier / "coups" / f"{numero:06d}.npy")
        return self._coups[numero]

    # Gestes

    def une_fois(self, cle, action):
        """Exécute `action`, sauf si le geste de clé `cle` est déjà au journal.

        Quand la connexion coupe après l'écriture et avant la réponse, la page renvoie le même geste : il ne doit pas
        compter deux fois. Rend le résultat de `action`, ou le geste déjà écrit.
        """
        with self.verrou:
            deja = next((g for g in reversed(self.journal) if cle and g.get("cle") == cle), None)
            if deja is not None:
                return None, deja
            self._cle = cle
            try:
                return action(), None
            finally:
                self._cle = None

    def _ecrire(self, action, coup=None, **details):
        with self.verrou:
            geste = {"n": len(self.journal) + 1, "date": time.strftime("%Y-%m-%d %H:%M:%S"), "auteur": self.relecteur,
                     "action": action, **details}
            if self._cle:
                geste["cle"] = self._cle
            trait, journal = self.dossier / "coups" / f"{geste['n']:06d}.npy", self.dossier / "journal.jsonl"
            if coup is not None and trait.exists():
                raise OSError(f"{trait} existe déjà : un autre programme écrit dans cette relecture")
            avant = journal.stat().st_size if journal.exists() else 0
            try:
                if coup is not None:
                    self._sur_disque(trait, "xb", lambda f: np.save(f, coup.astype(np.int32)))
                ligne = json.dumps(geste, ensure_ascii=False).encode("utf-8") + b"\n"
                self._sur_disque(journal, "ab", lambda f: f.write(ligne))
            except OSError:
                # Disque plein, par exemple : le geste est refusé, et rien n'en reste sur le disque.
                if journal.exists():
                    os.truncate(journal, avant)
                if coup is not None:
                    trait.unlink(missing_ok=True)
                raise
            self.journal.append(geste)
            if action in ("annuler", "retablir"):
                self._rejouer()
            else:
                self._appliquer(geste)
            return geste

    @staticmethod
    def _sur_disque(chemin, mode, ecrire):
        """Ne rend la main qu'une fois les octets vraiment écrits sur le disque."""
        with open(chemin, mode) as f:
            ecrire(f)
            f.flush()
            os.fsync(f.fileno())

    def repondre_doute(self, numero, statut, matiere=None, finition=None, commentaire="", texte=""):
        with self.verrou:
            if numero not in [z["id"] for z in self.legende_depart["zones"]]:
                raise ValueError(f"zone inconnue dans la proposition : {numero}")
            if statut not in zones.STATUTS or (statut == "sur" and not matiere):
                raise ValueError("réponse incomplète")
            details = {"zone": numero, "statut": statut, "texte": texte, "commentaire": commentaire}
            if statut == "sur":
                details |= {"matiere": matiere, "finition": finition}
            return self._si_nouveau(self.doutes.get(numero), "doute", details)

    def _si_nouveau(self, actuel, action, details):
        """Un double clic ou une touche tenue ne doit pas écrire deux fois la même réponse."""
        if actuel is not None and all(actuel.get(c) == v for c, v in details.items()):
            return None
        return self._ecrire(action, **details)

    def repondre_paire(self, numero, reponse, confiance="sure", commentaire=""):
        if reponse not in zones.REPONSES_PAIRE or confiance not in zones.CONFIANCES:
            raise ValueError("réponse inconnue")
        if numero not in [p["id"] for p in self.paires]:
            raise ValueError(f"paire inconnue : {numero}")
        with self.verrou:
            details = {"paire": numero, "reponse": reponse, "confiance": confiance, "commentaire": commentaire}
            return self._si_nouveau(self.reponses.get(numero), "paire", details)

    def peindre(self, k, numero, masque):
        """Donne la zone `numero` aux cellules vues sous `masque` dans la pose `k`. 0 remet la proposition.

        Rend le geste, ou `None` s'il ne change rien.
        """
        with self.verrou:
            if numero:
                self.zone_nommee(numero)
            ids = self.surface.sous(k, masque)
            ids = ids[self.zone[ids] != (numero or self.zone_depart[ids])]
            if not len(ids):
                return None
            return self._ecrire("peindre", coup=ids, pose=int(k), zone=int(numero), cellules=len(self.surface),
                                peintes=len(ids))

    def nouvelle_zone(self, nom, statut, matiere=None, raison="", finition=None):
        with self.verrou:
            if any(z["nom"] == nom for z in self.legende["zones"]):
                raise ValueError(f"la zone « {nom} » existe déjà")
            zone = {"id": max(z["id"] for z in self.legende["zones"]) + 1, "nom": nom, "statut": statut,
                    "matiere": matiere, "raison": raison}
            if finition:
                zone["finition"] = finition
            if zone["id"] >= zones.HORS_NOTE:
                raise ValueError("trop de zones")
            if statut not in zones.STATUTS:
                raise ValueError(f"statut inconnu : {statut}")
            if statut == "incertain" and not raison:
                zone["raison"] = RAISON_PAR_DEFAUT
            if statut == "sur" and not matiere:
                raise ValueError("une zone sûre a une matière")
            self._ecrire("nouvelle_zone", zone=zone)
            return zone

    def modifier_zone(self, numero, **changements):
        permis = {"raison", "statut", "matiere", "finition"}
        if set(changements) - permis:
            raise ValueError("changement non prévu")
        with self.verrou:
            z = {**self.zone_nommee(numero), **changements}
            if z["statut"] == "sur" and not z.get("matiere"):
                raise ValueError("une zone sûre a une matière")
            return self._ecrire("modifier_zone", zone=numero, changements=changements)

    def annuler(self):
        with self.verrou:
            faits, _ = self.gestes()
            if not faits:
                return None
            self._ecrire("annuler", cible=faits[-1]["n"])
            return faits[-1]

    def retablir(self):
        with self.verrou:
            _, annules = self.gestes()
            if not annules:
                return None
            self._ecrire("retablir", cible=annules[-1]["n"])
            return annules[-1]

    # Affichage

    def questions(self):
        """Zones sur lesquelles le relecteur doit se prononcer : les doutes d'abord, puis les points à confirmer."""
        liste = [z for z in self.legende_depart["zones"]
                 if (z["statut"] == "incertain" or z.get("question")) and z["id"] in self.presentes_depart]
        return sorted(liste, key=lambda z: (z.get("ordre", 1000), z["statut"] != "incertain", z["id"]))

    def carte(self, k):
        """Zone de chaque pixel du cadre : 0 hors de l'objet, 255 sur un trou du maillage."""
        cellule = self.surface.carte(k)
        carte = np.zeros(cellule.shape, np.uint8)
        vues = cellule >= 0
        with self.verrou:
            carte[vues] = self.zone[cellule[vues]]
        carte[~vues & self.surface.obj.masque(k)[self.surface.zone(k)]] = zones.HORS_NOTE
        return carte

    def carte_fine(self, k):
        """Comme `carte`, deux fois plus fine, avec les limites de la proposition là où personne n'a repeint. `None` si elle n'en a pas."""
        if self.fines is None:
            return None
        with self.verrou:
            zone = self.zone.copy()
        return self.fines.carte(k, zone, zone != self.zone_depart)

    def parts(self):
        """Part de l'aire de chaque zone."""
        aires = np.bincount(self.zone, self.surface.aire, 256)
        return {z["id"]: float(aires[z["id"]] / aires.sum()) for z in self.legende["zones"]}

    def etat(self):
        with self.verrou:
            faits, annules = self.gestes()
            return copy.deepcopy({
                "materiaux": self.legende["materiaux"], "zones": self.legende["zones"], "parts": self.parts(),
                "doutes": self.doutes, "reponses": self.reponses, "valide": self.valide,
                "annulable": faits[-1]["action"] if faits else None, "retablissable": bool(annules),
                "gestes": len(faits)})

    # Sortie

    def paires_finales(self):
        """Paires de la proposition, où la réponse du relecteur remplace celle de l'auteur sans l'effacer."""
        finales = []
        for p in self.paires:
            p = copy.deepcopy(p)
            for c in "ab":
                p[c]["zone"] = int(self.zone[np.argmin(((self.surface.position - p[c]["point"]) ** 2).sum(1))])
            geste = self.reponses.get(p["id"])
            if geste:
                p["proposition"] = {c: p.get(c) for c in ("reponse", "confiance", "auteur", "raison")}
                if geste["reponse"] != p.get("reponse"):
                    p["raison"] = ""  # celle de l'auteur défendait l'autre réponse
                p.update(reponse=geste["reponse"], confiance=geste["confiance"], auteur=geste["auteur"])
                if geste.get("commentaire"):
                    p["commentaire"] = geste["commentaire"]
            finales.append(p)
        return finales

    def valider(self):
        """Écrit l'annotation relue, au même format que la proposition. La vérité publiée ne change pas ici."""
        with self.verrou:
            legende = copy.deepcopy(self.legende)
            # Les faces que personne n'a repeintes gardent la limite de la proposition, plus fine que les cellules.
            depart = np.load(self.source / "zone_faces.npy")
            changees = self.surface.vers_faces(self.zone != self.zone_depart)
            faces = np.where(changees | (depart == 0), self.surface.vers_faces(self.zone), depart).astype(np.uint8)
            presentes = set(np.unique(faces).tolist())
            legende["zones"] = [z for z in legende["zones"] if z["id"] in presentes or z["id"] in self.doutes]
            utiles = {z.get("matiere") for z in legende["zones"]} | {m["nom"] for m in self.legende_depart["materiaux"]}
            legende["materiaux"] = [m for m in legende["materiaux"] if m["nom"] in utiles]
            for z in legende["zones"]:
                z.setdefault("decide_par", legende.get("annotateur", self.proposition))
            for v in legende.get("variantes", []):
                v["zones"] = {n: g for n, g in v.get("zones", {}).items() if n in {z["nom"] for z in legende["zones"]}}
            legende.update(annotateur=self.dossier.name, proposition=self.proposition, relecteur=self.relecteur,
                           date=time.strftime("%Y-%m-%d"), validation=len(self.journal) + 1)
            zones.verifier(legende)

            def texte(contenu):
                return lambda f: f.write(json.dumps(contenu, indent=1, ensure_ascii=False).encode("utf-8"))

            commun.remplacer(self.dossier / "zone_faces.npy", lambda f: np.save(f, faces))
            commun.remplacer(self.dossier / "materiau_faces.npy", lambda f: np.save(f, zones.materiau_faces(legende, faces)))
            commun.remplacer(self.dossier / "modifiees_faces.npy", lambda f: np.save(f, changees))
            commun.remplacer(self.dossier / "paires.json", texte({"format": 1, "paires": self.paires_finales()}))
            if (self.source / "fiche.md").exists():
                commun.remplacer(self.dossier / "fiche.md", lambda f: f.write((self.source / "fiche.md").read_bytes()))
            # La légende en dernier, avec le numéro de cette validation : `finaliser` vérifie qu'elle est toujours en vigueur.
            commun.remplacer(self.dossier / "materiaux.json", texte(legende))
            bilan = {"doutes": len(self.doutes), "doutes_total": len(self.questions()), "paires": len(self.reponses),
                     "paires_total": len(self.paires), "part_repeinte": float(
                         self.surface.aire[self.zone != self.zone_depart].sum() / self.surface.aire.sum())}
            self._ecrire("valider", bilan=bilan)
            return bilan
