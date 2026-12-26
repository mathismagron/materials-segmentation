"""Relecture d'une proposition d'annotation : doutes, paires et retouches, gardés à part de la proposition.

La proposition n'est jamais modifiée. Chaque geste du relecteur est une ligne de `journal.jsonl`, écrite sur le disque
avant de répondre au navigateur : une coupure ne fait perdre que le geste en cours. L'état affiché est la proposition,
plus les gestes non annulés, rejoués dans l'ordre. Tout va dans `annotation/<proposition>_relu_<relecteur>/` :

    journal.jsonl         un geste par ligne, avec son auteur et sa date. Annuler ajoute une ligne, n'en retire aucune
    coups/000012.npy      cellules repeintes par le geste 12 (`cellules.py`)
    materiaux.json, zone_faces.npy, materiau_faces.npy, paires.json, modifiees_faces.npy    écrits par `valider`

Gestes : `doute`, `paire`, `peindre`, `nouvelle_zone`, `modifier_zone`, `valider`, `annuler`, `retablir`.
"""

import copy
import json
import os
import threading
import time

import numpy as np

from . import annotation, cellules, zones

ZONE_OUBLIEE = "sans_avis"


def nom_dossier(proposition, relecteur):
    return f"{proposition}_relu_{relecteur}"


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
        self.surface = cellules.ouvrir(jeu, objet, tier, avancement)
        self.zone_depart = self._cellules_depart(source / "zone_faces.npy")
        if (self.zone_depart == 0).any():
            numero = max((z["id"] for z in self.legende_depart["zones"]), default=0) + 1
            self.legende_depart["zones"].append({"id": numero, "nom": ZONE_OUBLIEE, "statut": "incertain", "matiere": None,
                                                 "raison": "La proposition ne dit rien de cette partie."})
            self.zone_depart[self.zone_depart == 0] = numero
        self.paires = (zones.lire_paires(source / "paires.json")["paires"] if (source / "paires.json").exists() else [])
        self.dossier = annotation.dossier(jeu, objet, nom_dossier(proposition, relecteur))
        (self.dossier / "coups").mkdir(parents=True, exist_ok=True)
        self.journal = self._lire_journal()
        self._cle = None
        self._coups = {}
        self._rejouer()

    # Lecture

    def _cellules_depart(self, chemin):
        """Zone de chaque cellule dans la proposition. Le calcul prend quelques secondes, il est gardé à côté du cache."""
        marque = f"{chemin.stat().st_mtime_ns}_{chemin.stat().st_size}_{len(self.surface)}"
        cache = self.surface.dossier / f"zones_{self.proposition}.npz"
        if cache.exists():
            with np.load(cache) as z:
                if str(z["marque"]) == marque:
                    return z["zone"].copy()
        faces = np.load(chemin)
        if len(faces) != self.surface.n_faces:
            raise ValueError(f"{chemin} : {len(faces)} faces, le maillage en a {self.surface.n_faces}")
        zone = self.surface.depuis_faces(faces)
        np.savez(cache, zone=zone, marque=marque)
        return zone.copy()

    def _lire_journal(self):
        chemin = self.dossier / "journal.jsonl"
        if not chemin.exists():
            return []
        brut = chemin.read_bytes()
        lignes, valides, longueur = brut.split(b"\n"), [], 0
        for i, ligne in enumerate(lignes):
            if ligne.strip():
                try:
                    valides.append(json.loads(ligne))
                except json.JSONDecodeError as erreur:
                    if i < len(lignes) - 1:
                        raise ValueError(f"{chemin} : ligne {i + 1} illisible") from erreur
                    # Écriture coupée net : le dernier geste n'avait pas été confirmé, on repart juste avant.
                    with open(chemin, "r+b") as f:
                        f.truncate(longueur)
                    break
            longueur += len(ligne) + 1
        return valides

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
            else:
                faits.append(geste)
                annules = []
        return faits, annules

    def _rejouer(self):
        self.legende = copy.deepcopy(self.legende_depart)
        self.zone = self.zone_depart.copy()
        self.doutes, self.reponses, self.valide = {}, {}, None
        for geste in self.gestes()[0]:
            self._appliquer(geste)

    def zone_nommee(self, numero):
        return next(z for z in self.legende["zones"] if z["id"] == numero)

    def _matiere(self, nom):
        if nom and nom not in [m["nom"] for m in self.legende["materiaux"]]:
            self.legende["materiaux"].append({"nom": nom, "description": "ajoutée à la relecture"})
        return nom

    def _appliquer(self, geste):
        action = geste["action"]
        if action != "valider":
            self.valide = None
        if action == "doute":
            z = self.zone_nommee(geste["zone"])
            z.update(statut=geste["statut"], decide_par=geste["auteur"], decide_le=geste["date"])
            if geste["statut"] == "sur":
                z["matiere"] = self._matiere(geste["matiere"])
                if "finition" in geste:
                    z["finition"] = geste["finition"]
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
            z.update(geste["changements"], decide_par=geste["auteur"], decide_le=geste["date"])
            self._matiere(z.get("matiere"))
        elif action == "valider":
            self.valide = geste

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
            if coup is not None:
                chemin = self.dossier / "coups" / f"{geste['n']:06d}.npy"
                with open(chemin, "wb") as f:
                    np.save(f, coup.astype(np.int32))
                    f.flush()
                    os.fsync(f.fileno())
            with open(self.dossier / "journal.jsonl", "ab") as f:
                f.write(json.dumps(geste, ensure_ascii=False).encode("utf-8") + b"\n")
                f.flush()
                os.fsync(f.fileno())
            self.journal.append(geste)
            if action in ("annuler", "retablir"):
                self._rejouer()
            else:
                self._appliquer(geste)
            return geste

    def repondre_doute(self, numero, statut, matiere=None, finition=None, commentaire="", texte=""):
        with self.verrou:
            self.zone_nommee(numero)
            if statut not in zones.STATUTS or (statut == "sur" and not matiere):
                raise ValueError("réponse incomplète")
            details = {"zone": numero, "statut": statut, "texte": texte, "commentaire": commentaire}
            if statut == "sur":
                details |= {"matiere": matiere, "finition": finition}
            return self._ecrire("doute", **details)

    def repondre_paire(self, numero, reponse, confiance="sure", commentaire=""):
        if reponse not in zones.REPONSES_PAIRE or confiance not in zones.CONFIANCES:
            raise ValueError("réponse inconnue")
        if numero not in [p["id"] for p in self.paires]:
            raise ValueError(f"paire inconnue : {numero}")
        return self._ecrire("paire", paire=numero, reponse=reponse, confiance=confiance, commentaire=commentaire)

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
        depart = {z["id"]: z for z in self.legende_depart["zones"]}
        presentes = set(np.unique(self.zone_depart).tolist())
        liste = [z for z in depart.values() if (z["statut"] == "incertain" or z.get("question")) and z["id"] in presentes]
        return sorted(liste, key=lambda z: (z.get("ordre", 1000), z["statut"] != "incertain", z["id"]))

    def carte(self, k):
        """Zone de chaque pixel du cadre : 0 hors de l'objet, 255 sur un trou du maillage."""
        cellule = self.surface.carte(k)
        carte = np.zeros(cellule.shape, np.uint8)
        vues = cellule >= 0
        carte[vues] = self.zone[cellule[vues]]
        carte[~vues & self.surface.obj.masque(k)[self.surface.zone(k)]] = zones.HORS_NOTE
        return carte

    def parts(self):
        """Part de l'aire de chaque zone."""
        aires = np.bincount(self.zone, self.surface.aire, 256)
        return {z["id"]: float(aires[z["id"]] / aires.sum()) for z in self.legende["zones"]}

    def etat(self):
        faits, annules = self.gestes()
        return {"materiaux": self.legende["materiaux"], "zones": self.legende["zones"], "parts": self.parts(),
                "doutes": self.doutes, "reponses": self.reponses, "valide": self.valide,
                "annulable": faits[-1]["action"] if faits else None, "retablissable": bool(annules),
                "gestes": len(faits)}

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
                p["proposition"] = {c: p.get(c) for c in ("reponse", "confiance", "auteur")}
                p.update(reponse=geste["reponse"], confiance=geste["confiance"], auteur=geste["auteur"])
                if geste.get("commentaire"):
                    p["commentaire"] = geste["commentaire"]
            finales.append(p)
        return finales

    def valider(self):
        """Écrit l'annotation relue, au même format que la proposition. La vérité publiée ne change pas ici."""
        with self.verrou:
            legende = copy.deepcopy(self.legende)
            presentes = set(np.unique(self.zone).tolist())
            legende["zones"] = [z for z in legende["zones"] if z["id"] in presentes or z["id"] in self.doutes]
            for z in legende["zones"]:
                z.setdefault("decide_par", legende.get("annotateur", self.proposition))
            for v in legende.get("variantes", []):
                v["zones"] = {n: g for n, g in v.get("zones", {}).items() if n in {z["nom"] for z in legende["zones"]}}
            legende.update(annotateur=self.dossier.name, proposition=self.proposition, relecteur=self.relecteur,
                           date=time.strftime("%Y-%m-%d"))
            zones.verifier(legende)
            # Les faces que personne n'a repeintes gardent la limite de la proposition, plus fine que les cellules.
            depart = np.load(self.source / "zone_faces.npy")
            changees = self.surface.vers_faces(self.zone != self.zone_depart)
            faces = np.where(changees | (depart == 0), self.surface.vers_faces(self.zone), depart).astype(np.uint8)
            np.save(self.dossier / "zone_faces.npy", faces)
            np.save(self.dossier / "materiau_faces.npy", zones.materiau_faces(legende, faces))
            np.save(self.dossier / "modifiees_faces.npy", changees)
            for nom, contenu in (("materiaux.json", legende), ("paires.json", {"format": 1, "paires": self.paires_finales()})):
                (self.dossier / nom).write_text(json.dumps(contenu, indent=1, ensure_ascii=False), encoding="utf-8")
            bilan = {"doutes": len(self.doutes), "doutes_total": len(self.questions()), "paires": len(self.reponses),
                     "paires_total": len(self.paires), "part_repeinte": float(
                         self.surface.aire[self.zone != self.zone_depart].sum() / self.surface.aire.sum())}
            self._ecrire("valider", bilan=bilan)
            return bilan
