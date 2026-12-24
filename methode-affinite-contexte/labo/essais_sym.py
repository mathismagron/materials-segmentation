"""E038 : S aux appuis selon le nombre d'essais de symétrie réunis, à partir des trois jeux gardés de t13."""

from labo.commun import *

PAQUETS = {"2": range(0, 2), "4": range(0, 4), "8": range(0, 8), "16": range(0, 16), "24": range(0, 24)}


def un(nom):
    d = [charger(j, nom) for j in JEUX["t13"]]
    assert all((x[2] == d[0][2]).all() for x in d)
    z, b, ia, n = np.concatenate([x[0] for x in d]), np.concatenate([x[1] for x in d]), d[0][2], d[0][3]
    t = verites()[nom][ia]
    return {k: noter(actuelle(cotes(z[list(r)], b[list(r)]), n)[0], t) for k, r in PAQUETS.items()}


if __name__ == "__main__":
    R = dict(zip(TOUS, paralleles(un, [(n,) for n in TOUS])))
    for k in PAQUETS:
        t = termes({n: r[k] for n, r in R.items()})
        print(ligne(f"{k} essais", t), "| lectures", inscrire("E038", f"{k} essais", t))
