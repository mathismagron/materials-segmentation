"""E061. Vérifier la couverture des modes après leur découverte, sans K fourni."""
import numpy as np

from matseg.partition_ouverte import appuis, modes, voisinage, votes


def verifier(centres, groupes, premiere, seuil=.50):
    """Proportion d'appuis avec au moins une mesure dans la première bande de chaque mode."""
    taille = np.bincount(groupes, minlength=len(centres))
    presents = np.bincount(groupes[premiere], minlength=len(centres))
    taux = presents / np.maximum(taille, 1)
    suffisant = (taille > 0) & (taux >= .25*premiere.mean())
    proche = (centres @ centres[suffisant].T >= seuil).any(1)
    return suffisant | ~proche, taux


def predire(points, normales, z, nb, *, strategie="interpolation", seuil=.50):
    """Ne lire que les quatre entrées de la partition E056."""
    if strategie not in ("retrait", "interpolation", "confiance"):
        raise ValueError(strategie)
    vu, _, appui = appuis(nb)
    if not appui.any():
        return np.zeros(len(points), int)
    contexte, prop = voisinage(points, normales, z, appui)
    c = modes(prop)
    g = (prop @ c.T).argmax(1)
    garder, _ = verifier(c, g, nb[appui, 0] > 0, seuil)
    retenus = garder[g]
    c = c[garder]
    if len(c) == 1:
        return np.zeros(len(points), int)
    if strategie == "confiance":
        # Exiger un vote net, en tenant compte de la séparation des centres concurrents.
        s = prop @ c.T
        premier, second = np.argsort(s, axis=1)[:, -2:].T[::-1]
        lignes = np.arange(len(s))
        marge = s[lignes, premier] - s[lignes, second]
        ecart = 1 - (c[premier]*c[second]).sum(1)
        fiable = retenus & (s.max(1) >= .90) & (marge >= .5*ecart)
        # Une matière sans appui sûr conserve ses appuis initiaux.
        absents = np.bincount(premier[fiable], minlength=len(c)) == 0
        retenus &= fiable | absents[premier]
    if strategie != "retrait" and not retenus.all():
        anciens = appui
        appui = anciens.copy()
        appui[appui] = retenus
        contexte, prop = voisinage(points, normales, z, appui)
        # Les points retirés ne votent plus, même faiblement.
        vu = (vu & ~anciens) | appui
    scores = votes(z, vu, appui, contexte, prop, c)
    return np.unique(scores.argmax(1), return_inverse=True)[1].ravel()
