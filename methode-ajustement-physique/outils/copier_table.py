# usage : python copier_table.py <dossier source> <dossier cible>
"""Copie fiable d'un dossier du montage vers le disque local : relit jusqu'à avoir la taille annoncée."""
import os, sys, shutil
src, dst = sys.argv[1], sys.argv[2]
os.makedirs(dst, exist_ok=True)
for nom in sorted(os.listdir(src)):
    a, b = os.path.join(src, nom), os.path.join(dst, nom)
    taille = os.stat(a).st_size
    for essai in range(5):
        if os.path.exists(b) and os.stat(b).st_size == taille:
            break
        with open(a, 'rb') as f, open(b, 'wb') as g:
            while True:
                x = f.read(1 << 24)
                if not x: break
                g.write(x)
    assert os.stat(b).st_size == taille, (nom, os.stat(b).st_size, taille)
print("copie", dst)
