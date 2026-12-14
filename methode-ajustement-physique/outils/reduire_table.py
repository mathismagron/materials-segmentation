# usage : python reduire_table.py <table source> <table cible> <nombre de points>
"""Table réduite aux points tirés par `tirage(t, n)` (graine 0), lue en flux sur le montage, avec contrôle des tailles.

Les tables du banc (`banc_cluster.donnees`) tirent leurs points de la même façon.

Le tirage d'une table réduite à n points redonne tous ses points, dans le même ordre : les méthodes à n points voient
exactement les mêmes mesures que sur la table complète. obs_point est renuméroté de 0 à n-1."""
import json, os, sys, shutil, time
import numpy as np
from numpy.lib import format as fmt

def lire_entete(f):
    v = fmt.read_magic(f)
    lire = {(1, 0): fmt.read_array_header_1_0, (2, 0): fmt.read_array_header_2_0}[v]  # API publique, NumPy 2.5
    forme, fortran, dtype = lire(f)
    return forme, dtype, f.tell()

def lire_lignes(chemin, lignes, bloc=1 << 22):
    with open(chemin, "rb") as f:
        forme, dtype, debut = lire_entete(f)
        taille_ligne = int(np.prod(forme[1:], dtype=np.int64)) * dtype.itemsize
        sortie = np.empty((len(lignes),) + tuple(forme[1:]), dtype)
        par_bloc = max(1, bloc // taille_ligne)
        k = 0
        for b0 in range(0, forme[0], par_bloc):
            b1 = min(forme[0], b0 + par_bloc)
            j0, j1 = np.searchsorted(lignes, [b0, b1])
            if j0 == j1:
                continue
            l0, l1 = lignes[j0], lignes[j1 - 1] + 1
            n = (l1 - l0) * taille_ligne
            f.seek(debut + l0 * taille_ligne)
            morceaux, lu, vides = [], 0, 0
            while lu < n and vides < 200:
                y = f.read(min(n - lu, 1 << 20))
                if not y:
                    vides += 1
                    time.sleep(0.1)
                    f.close()
                    f = open(chemin, "rb")
                    f.seek(debut + l0 * taille_ligne + lu)
                    continue
                morceaux.append(y)
                lu += len(y)
            x = b"".join(morceaux)
            assert len(x) == n, (chemin, len(x), n)
            a = np.frombuffer(x, dtype).reshape((l1 - l0,) + tuple(forme[1:]))
            sortie[j0:j1] = a[lignes[j0:j1] - l0]
            k += j1 - j0
        assert k == len(lignes)
        return sortie

src, dst, n = sys.argv[1], sys.argv[2], int(sys.argv[3])
os.makedirs(dst, exist_ok=True)
debut = lire_lignes(os.path.join(src, "debut.npy"), np.arange(len(np.load(os.path.join(src, "debut.npy"), mmap_mode="r"))))
tires = np.sort(np.random.default_rng(0).choice(len(debut) - 1, min(n, len(debut) - 1), replace=False))
lignes = np.concatenate([np.arange(debut[i], debut[i + 1]) for i in tires])
nouveau_debut = np.concatenate([[0], np.cumsum(debut[tires + 1] - debut[tires])])
np.save(os.path.join(dst, "debut.npy"), nouveau_debut.astype(debut.dtype))
# E042 : toutes les colonnes, classées par leur longueur (une par point ou une par ligne de mesure). Les tables
# du banc (`info.json`, `faces.npy`) et le masque transparent de `lego` passent donc aussi.
for nom in sorted(os.listdir(src)):
    chemin = os.path.join(src, nom)
    if nom.endswith(".json"):
        shutil.copy(chemin, os.path.join(dst, nom))
        continue
    if not nom.endswith(".npy") or nom == "debut.npy":
        continue
    with open(chemin, "rb") as f:
        forme = lire_entete(f)[0]
    if nom == "obs_point.npy":
        op = lire_lignes(chemin, lignes)
        np.save(os.path.join(dst, nom), np.searchsorted(tires, op).astype(op.dtype))
    elif forme[0] == len(debut) - 1:
        np.save(os.path.join(dst, nom), lire_lignes(chemin, tires))
    elif forme[0] == debut[-1]:
        np.save(os.path.join(dst, nom), lire_lignes(chemin, lignes))
    else:
        print("colonne ignorée", nom, forme)
print("table reduite", dst, len(tires), "points", len(lignes), "lignes")
