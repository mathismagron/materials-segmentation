"""Interface de peinture des matériaux, sur napari. Lancement : `python -m donnees annoter <objet> ...`.

Une pose à la fois, recadrée sur le masque. Calques d'images : chaque LED (curseur), maximum, minimum et écart sur
les 30 LED. Calque `materiaux` : la peinture, 0 = non peint. Calque `masque` : le contour de l'objet.
Touches : Page suivante et Page précédente changent de pose, Maj+S enregistre. Chaque coup de pinceau enregistre
aussi la pose.
"""

import numpy as np

from . import annotation, geometrie, labels

MARGE = 20
AIDE = ("Page suiv. / Page préc. : pose suivante / précédente (enregistre)\n"
        "Maj+S : enregistrer\n"
        "Calque materiaux :\n"
        "  2 ou P : pinceau, 3 : polygone (Entrée ferme), 4 ou F : remplissage\n"
        "  1 ou E : gomme, 6 ou Z : déplacer et zoomer\n"
        "  - et = : matériau précédent / suivant (champ « label » à gauche)\n"
        "  [ et ] : taille du pinceau, Ctrl+Z : annuler")


def recadrage(masque):
    v, u = np.nonzero(masque)
    if not len(v):
        return slice(0, masque.shape[0]), slice(0, masque.shape[1])
    return (slice(max(v.min() - MARGE, 0), v.max() + MARGE + 1), slice(max(u.min() - MARGE, 0), u.max() + MARGE + 1))


def ton(images, masque):
    echelle = np.percentile(images.max(0)[masque], 99.5) if masque.any() else images.max()
    return (np.clip(np.maximum(images, 0) / max(echelle, 1e-9), 0, 1) ** (1 / 2.2)).astype(np.float32)


def charger_pose(obj, k, carte_depart):
    """Tout ce qu'il faut afficher pour la pose `k`, recadré : images, masque, peinture de départ."""
    masque = obj.masque(k)
    zone = recadrage(masque)
    noire = obj.noire(k)[zone]
    leds = np.stack([obj.image(k, led)[zone] - noire for led in range(geometrie.N_LED)])
    leds = ton(leds, masque[zone])
    peinture = carte_depart[zone].copy() if carte_depart is not None else np.zeros(masque[zone].shape, np.uint8)
    return {"zone": zone, "masque": masque[zone], "leds": leds, "maximum": leds.max(0), "minimum": leds.min(0),
            "ecart": np.clip(leds.max(0) - leds.min(0), 0, 1), "peinture": peinture, "forme": masque.shape}


def carte_complete(forme, zone, peinture):
    carte = np.zeros(forme, np.uint8)
    carte[zone] = peinture
    return carte


def reprendre_legende(jeu, objet, annotateur, source):
    """Les identifiants projetés doivent désigner les mêmes matières dans les deux dossiers."""
    origine = annotation.materiaux(jeu, objet, source)
    noms = [m["nom"] for m in origine["materiaux"]]
    if not noms or not (annotation.dossier(jeu, objet, source) / "materiau_faces.npy").is_file():
        raise ValueError(f"annotation 3D absente pour {source}")
    cible = [m["nom"] for m in annotation.materiaux(jeu, objet, annotateur)["materiaux"]]
    if cible and cible[:len(noms)] != noms:
        raise ValueError("légende incompatible avec la source 3D, choisir un autre nom pour la relecture")
    if not cible:
        annotation.materiaux(jeu, objet, annotateur, noms)


class Session:
    def __init__(self, jeu, objet, annotateur, tier, poses, depuis_3d=False):
        self.jeu, self.objet, self.annotateur, self.tier, self.poses = jeu, objet, annotateur, tier, list(poses)
        self.obj = geometrie.charger(jeu, objet, tier)
        self.faces = None
        if depuis_3d:
            source = annotateur if depuis_3d is True else depuis_3d
            self.faces = annotation.faces_annotateur(jeu, objet, source)
            self.ignorer_dos = annotation.materiaux(jeu, objet, source).get("ignorer_dos", False)
        self.indice = 0
        self.pose = None

    def depart(self, k):
        chemin = annotation.chemin_carte(self.jeu, self.objet, self.annotateur, self.tier, k)
        carte = annotation.lire_carte(chemin)
        if carte is None and self.faces is not None:
            if self.ignorer_dos:
                carte = labels.projeter(self.obj, self.faces, k, ignorer_dos=True)
            else:
                carte = labels.projeter(self.obj, self.faces, k)
            carte[carte == labels.NON_COUVERT] = 0
        return carte

    def charger(self):
        k = self.poses[self.indice]
        self.pose = charger_pose(self.obj, k, self.depart(k))
        return k, self.pose

    def enregistrer(self, peinture):
        k = self.poses[self.indice]
        chemin = annotation.chemin_carte(self.jeu, self.objet, self.annotateur, self.tier, k)
        if peinture.any() or chemin.exists():
            annotation.ecrire_carte(chemin, carte_complete(self.pose["forme"], self.pose["zone"], peinture))
        return chemin


def lancer(jeu, objet, annotateur, tier, poses, depuis_3d=False, montrer=True):
    """Ouvre l'interface. Avec `montrer=False`, rend le visualiseur et ses actions sans fenêtre, pour les essais."""
    import napari
    from qtpy.QtWidgets import QLabel

    session = Session(jeu, objet, annotateur, tier, poses, depuis_3d)
    noms = [m["nom"] for m in annotation.materiaux(jeu, objet, annotateur)["materiaux"]]
    viewer = napari.Viewer(title=f"{objet} : annotation des matériaux ({annotateur})", show=montrer)
    legende = QLabel()
    viewer.window.add_dock_widget(legende, area="right", name="matériaux")

    def afficher():
        k, pose = session.charger()
        for nom in ("leds", "maximum", "minimum", "ecart"):
            if nom in viewer.layers:
                viewer.layers[nom].data = pose[nom]
            else:
                viewer.add_image(pose[nom], name=nom, rgb=True, visible=nom == "maximum")
        if "masque" in viewer.layers:
            viewer.layers["masque"].data = pose["masque"].astype(np.uint8)
            viewer.layers["materiaux"].data = pose["peinture"]
        else:
            contour = viewer.add_labels(pose["masque"].astype(np.uint8), name="masque", opacity=0.5)
            contour.contour = 1
            contour.editable = False
            peinture = viewer.add_labels(pose["peinture"], name="materiaux", opacity=0.45)
            peinture.mode = "paint"
            peinture.selected_label = 1
        viewer.layers.selection.active = viewer.layers["materiaux"]
        viewer.dims.set_point(0, 0)
        lignes = [f"Pose {k:02d} ({session.indice + 1} / {len(session.poses)}), {session.tier}", ""]
        lignes += [f"{i} : {nom}" for i, nom in enumerate(noms, start=1)] + ["", AIDE]
        legende.setText("\n".join(lignes))

    def enregistrer(_=None):
        chemin = session.enregistrer(np.asarray(viewer.layers["materiaux"].data))
        viewer.status = f"enregistré : {chemin.name}"

    def aller(pas):
        enregistrer()
        session.indice = (session.indice + pas) % len(session.poses)
        afficher()

    viewer.bind_key("PageDown", lambda _: aller(1), overwrite=True)
    viewer.bind_key("PageUp", lambda _: aller(-1), overwrite=True)
    viewer.bind_key("Shift-S", enregistrer, overwrite=True)
    afficher()
    viewer.layers["materiaux"].events.paint.connect(enregistrer)
    if not montrer:
        return viewer, session, aller, enregistrer
    napari.run()
