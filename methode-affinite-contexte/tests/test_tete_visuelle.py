"""La tête apprise sur les photos étiquetées. Photos fabriquées, faux modèle visuel, ni réseau ni téléchargement."""

import gzip
import io
import json
import zipfile
from types import SimpleNamespace

import numpy as np
import pytest
import torch
import torch.nn.functional as F
from PIL import Image

import labo.tete_visuelle as tv
from labo import visuel

BOIS, METAL, CIEL = 52, 26, 38


class Faux:
    """Trois « couches » de 3 canaux : la couleur moyenne de chaque jeton, par trois matrices fixes."""

    pas, noms = 16, ["a", "b", "c"]

    def __init__(self, *_):
        g = torch.Generator().manual_seed(0)
        self.m = [torch.eye(3) + 0.3 * torch.randn(3, 3, generator=g) for _ in range(3)]

    def lot(self, x):
        v = F.avg_pool2d(x, self.pas)
        return [torch.einsum("ij,bjhw->bihw", m, v) for m in self.m]

    def __call__(self, x):
        return [c[0] for c in self.lot(x)]


def test_perte_ignore_les_paires_voulues():
    e = torch.tensor([1, 1, 2, 2, 3, 3])          # morceaux
    c = torch.tensor([BOIS, BOIS, BOIS, BOIS, METAL, METAL])
    w = tv.paires_voulues(e, c)
    assert w[0, 1] and w[0, 4] and not w[0, 2] and not w.diagonal().any()
    z = torch.randn(6, 4, generator=torch.Generator().manual_seed(0), requires_grad=True)
    perte = tv.perte_image(z, e, c, torch.tensor(0.0))
    # rapprocher ou éloigner les deux morceaux de bois seuls ne change rien
    seuls, ec, cc = z[:4].detach(), e[:4], c[:4]
    avant = tv.perte_image(seuls, ec, cc, torch.tensor(0.0))
    decale = seuls + torch.tensor([[0.0]] * 2 + [[5.0]] * 2)
    assert float(tv.perte_image(decale, ec, cc, torch.tensor(0.0))) == pytest.approx(float(avant), abs=1e-5)
    assert torch.isfinite(perte)
    s = tv.log_cotes(z, z, torch.tensor(0.0))
    assert float(perte.detach()) == pytest.approx(float(tv._entropie(s, e, w.float()).detach()))


def test_morceaux_et_classes_ignorees():
    et = np.zeros((20, 40), np.uint8)
    et[:, :10], et[:, 10:20], et[:, 20:30], et[:, 30:] = BOIS, METAL, BOIS, CIEL
    carte, classes = tv.morceaux(et)
    assert classes == [0, METAL, BOIS, BOIS]
    assert carte[0, 0] != carte[0, 25] and (carte[:, 30:] == 0).all()
    assert tv.assez_gros(carte, classes)
    assert not tv.assez_gros(*tv.morceaux(np.where(et == METAL, 0, et).astype(np.uint8)))


def _bandes(h=200, w=300):
    """Trois bandes verticales de couleurs franches, une couleur par morceau."""
    carte = np.zeros((h, w), np.uint16)
    carte[:, :100], carte[:, 100:200], carte[:, 200:] = 1, 2, 3
    couleurs = np.array([(0, 0, 0), (200, 40, 40), (40, 200, 40), (40, 40, 200)], np.uint8)
    return couleurs[carte], carte, couleurs


@pytest.mark.parametrize("detourage", [0, 1])
def test_photo_et_etiquettes_transformees_pareil(detourage):
    rgb, carte, couleurs = _bandes()
    for graine in range(12):
        toile, numeros = tv.varier(rgb, carte, 128, np.random.default_rng(graine), detourage=detourage, couleur=0)
        assert toile.shape == (128, 128, 3) and numeros.shape == (128, 128)
        e = tv.jetons(numeros, 16)
        for i in np.flatnonzero(e):
            y, x = divmod(int(i), 8)
            bloc = toile[16 * y:16 * y + 16, 16 * x:16 * x + 16].reshape(-1, 3)
            np.testing.assert_allclose(np.median(bloc, 0), couleurs[e[i]], atol=2)
        if detourage:
            loin = (numeros == 0) & (np.abs(toile.astype(int) - 128).max(-1) > 0)
            assert loin.mean() < 0.02  # hors des morceaux gardés, tout est gris (au lissage du bord près)


def test_recoloration_coupe_les_couleurs_pas_les_morceaux():
    rgb, carte, _ = _bandes()
    sans = tv.varier(rgb, carte, 256, np.random.default_rng(3), detourage=0, couleur=0, echelle=(1, 1))
    for graine in range(3, 20):
        a = tv.varier(rgb, carte, 256, np.random.default_rng(graine), detourage=0, couleur=0, echelle=(1, 1))
        b = tv.varier(rgb, carte, 256, np.random.default_rng(graine), detourage=0, couleur=1, echelle=(1, 1))
        np.testing.assert_array_equal(a[1], b[1])
        assert set(np.unique(b[1])) <= {0, 1, 2, 3}
        if any(len(np.unique(b[0][b[1] == m], axis=0)) > 1 for m in (1, 2, 3)):
            break
    else:
        raise AssertionError("aucun morceau coupé par une recoloration")
    assert sans[0].shape == b[0].shape
    z = tv.zones(100, 100, np.random.default_rng(0))
    assert 1 <= z.max() <= 5


def test_jetons_et_echantillon():
    n = np.zeros((32, 48), np.int32)
    n[:16, :16] = 1
    n[:16, 16:32], n[:2, 16:32] = 2, 3         # 87,5 % : ignoré
    n[16:, :16], n[16, :16] = 4, 0             # 93,75 % : gardé
    assert tv.jetons(n, 16).tolist() == [1, 0, 0, 4, 0, 0]
    e = np.array([1] * 1000 + [2] * 30 + [3] * 500 + [0] * 100)
    pris = tv.echantillon(e, np.random.default_rng(0), 300)
    assert len(pris) == 300 == len(set(pris.tolist()))
    assert np.bincount(e[pris]).tolist() == [0, 135, 30, 135]


def _jeu(dossier, n=8):
    """Photos fabriquées : une matière rouge et une matière bleue, avec du grain."""
    (dossier / "photos").mkdir(parents=True)
    (dossier / "morceaux").mkdir()
    rng = np.random.default_rng(0)
    entrees = []
    for i in range(n):
        carte = np.ones((96, 96), np.uint16)
        carte[:, int(rng.integers(32, 64)):] = 2
        rgb = np.where((carte == 1)[..., None], (180, 60, 60), (60, 60, 180)) + rng.integers(-20, 20, (96, 96, 3))
        Image.fromarray(rgb.astype(np.uint8)).save(dossier / "photos" / f"{i}.jpg", quality=95)
        Image.fromarray(carte).save(dossier / "morceaux" / f"{i}.png")
        entrees.append({"id": i, "classes": [0, BOIS, METAL]})
    (dossier / "liste.json").write_text(json.dumps({"train": entrees, "validation": entrees[:3]}))


def test_apprendre_puis_decrire(tmp_path, monkeypatch):
    _jeu(tmp_path / "jeu")
    sortie = tmp_path / "tete.pt"
    journal = tv.entrainer(tmp_path / "jeu", sortie, Faux(), "dinov2s", passes=30, lot=4, cote=96, dev="cpu", ouvriers=0,
                           taux=3e-3, tous_les=10)
    assert journal[-1]["perte"] < 0.6 * journal[0]["perte"]
    assert journal[-1]["validation_brute"]["aire"] > 0.95 and journal[-1]["validation_brute"]["exactitude"] > 0.9
    assert set(journal[-1]["validation_variee"]) == {"perte", "exactitude", "aire"}
    assert json.loads(sortie.with_suffix(".json").read_text()) == journal

    # decrire : cellules de gauche rouges, de droite bleues, rendues dans l'ordre du raster
    i, j = np.mgrid[0:12, 0:16]
    cellules = (i * 16 + j).ravel()
    rgb = np.where((np.arange(128) < 64)[None, :, None], (180, 60, 60), (60, 60, 180)) * np.ones((96, 1, 1))
    photos = tmp_path / "photos"
    photos.mkdir()
    nom = "minotaur_d8_p00_v8__0"
    Image.fromarray(rgb.astype(np.uint8)).save(photos / f"{nom}_moyenne.png")
    np.savez(photos / f"{nom}.npz", masque=np.ones((96, 128), bool), forme=[12, 16, 8], cellules=cellules)
    monkeypatch.setattr(tv, "charger_modele", Faux)
    tv.principal(["decrire", str(photos), str(tmp_path / "d"), "--tete", str(sortie), "--image", "moyenne", "--cote", "128",
                  "--dev", "cpu"])
    with np.load(tmp_path / "d" / f"{nom}.npz") as f:
        assert set(f.files) == {"tete", "biais"} and f["tete"].shape == (192, 32)
        z, biais = f["tete"].astype(np.float32), float(f["biais"])
    s = biais - ((z[:, None] - z[None]) ** 2).sum(-1)
    dedans = (i.ravel() > 1) & (i.ravel() < 10)  # loin du cadre, où le faux modèle mêle le fond gris à la couleur
    a, b = np.flatnonzero((j.ravel() > 1) & (j.ravel() < 6) & dedans), np.flatnonzero((j.ravel() > 9) & (j.ravel() < 14) & dedans)
    assert (s[np.ix_(a, a)] > 0).mean() > 0.95 and (s[np.ix_(b, b)] > 0).mean() > 0.95 and (s[np.ix_(a, b)] < 0).mean() > 0.95

    # la commande `auc` lit ce fichier, avec la distance euclidienne pour `tete`
    rasters = tmp_path / "r"
    rasters.mkdir()
    x = torch.zeros(5, 192, dtype=torch.float16)
    torch.save({"x": x, "masque": torch.ones(12, 16, dtype=torch.bool), "place": {"forme": [12, 16, 8], "cellules": cellules}},
               rasters / f"{nom}.pt")
    (_, _, distances), = visuel.scores_objet([nom], rasters, tmp_path / "d")
    assert set(distances) == {"tete", "couleur", "canaux"}
    paire = np.array([[0, 15]])
    assert distances["tete"](paire)[0] == pytest.approx(np.linalg.norm(z[0] - z[15]), rel=1e-5)


def _archive(chemin):
    """Une fausse archive DMS de trois images, et les octets des photos."""
    rng = np.random.default_rng(0)
    infos, photos = [], {}
    with zipfile.ZipFile(chemin, "w") as z:
        for i in range(4):
            et = np.full((120, 160), BOIS, np.uint8)
            et[:, 80:] = METAL
            rgb = np.asarray(Image.fromarray(rng.integers(0, 255, (6, 8, 3), np.uint8)).resize((160, 120), Image.BICUBIC))
            tampon = io.BytesIO()
            Image.fromarray(et).save(tampon, "PNG")
            z.writestr(f"DMS_v1/labels/train/{i}.png", tampon.getvalue())
            tampon = io.BytesIO()
            Image.fromarray(np.rot90(rgb) if i == 1 else rgb).save(tampon, "JPEG", quality=95)  # la photo 1 est tournée
            photos[f"id{i}"] = tampon.getvalue()
            histo = np.bincount(et.ravel(), minlength=57).tolist()
            infos.append({"id": i, "split": "train" if i < 3 else "validation", "width": 160, "height": 120,
                          "label_path": f"labels/train/{i}.png", "label_histogram": histo,
                          "rotation_descriptor": tv.descripteur_rotation(rgb).tolist(),
                          "openimages_metadata": {"Subset": "train", "ImageID": f"id{i}", "OriginalURL": f"https://ailleurs/id{i}"}})
        z.writestr("DMS_v1/info.json.gz", gzip.compress(json.dumps(infos).encode()))
    return photos


def test_telechargement_reprenable(tmp_path, monkeypatch):
    photos = _archive(tmp_path / "etiquettes.zip")
    demandes, panne = [], {"id2"}

    def lire(url):
        nom = url.rsplit("/", 1)[1].removesuffix(".jpg")
        demandes.append(url)
        if nom in panne:
            raise OSError("coupure")
        if nom == "id0" and "amazonaws" in url:
            return None  # disparue de la copie, encore sur Flickr
        return None if nom == "id3" else photos[nom]

    monkeypatch.setattr(tv, "lire_url", lire)
    a = SimpleNamespace(dossier=tmp_path, images=3, validation=1, fils=2, graine=1)
    tv.donnees(a)
    liste = json.loads((tmp_path / "liste.json").read_text())
    assert sorted(x["id"] for x in liste["train"]) == [0, 1] and liste["validation"] == []
    assert json.loads((tmp_path / "refus.json").read_text()) == {"3": "photo disparue ou différente"}  # une panne n'est pas un refus
    assert Image.open(tmp_path / "photos" / "1.jpg").size == (160, 120)  # remise droite
    demandes.clear()
    panne.clear()
    tv.donnees(a)
    assert all("id2" in u for u in demandes) and demandes
    assert sorted(x["id"] for x in json.loads((tmp_path / "liste.json").read_text())["train"]) == [0, 1, 2]


def test_photos_simulees(tmp_path):
    """Une lecture simulée devient une photo étiquetée, où deux matières d'une même famille forment une paire « autre matière »."""
    from labo import photos_simulees as ps

    m = torch.zeros(80, 100, dtype=torch.bool)
    m[5:75, 10:90] = True
    n = int(m.sum())
    e = torch.where(m.nonzero()[:, 1] < 50, 1, 2).to(torch.int8)
    x = torch.zeros(122, n)
    x[-3:] = torch.where(e == 1, 0.0, -1.0)
    x[-3:, 0] = -4  # pixel sans mesure
    lot = tmp_path / "lot" / "rasters"
    lot.mkdir(parents=True)
    torch.save({"x": x.half(), "masque": m, "e": e}, lot / "00001_0.pt")
    for d in ("photos", "morceaux"):
        (tmp_path / "s" / d).mkdir(parents=True)
    entree = ps.convertir(tmp_path / "s", lot / "00001_0.pt")
    assert entree["matieres"] == 2 and entree["classes"] == [0, 1001, 1002]
    photo = np.asarray(Image.open(tmp_path / "s/photos/lot_00001_0.jpg"))
    assert photo.shape == (70, 80, 3) and photo[0, 0].min() > 150  # recadrée, pixel vide comblé
    jeu = tv.Photos(tmp_path / "ailleurs", [(entree, i) for i in range(8)], 128, 16, 60)
    for toile, ou, e_, c in (jeu[i] for i in range(8)):
        k = int((ou >= 0).sum())
        assert k and set(c[:k].tolist()) <= {1001, 1002}
        assert tv.paires_voulues(e_[:k], c[:k]).sum() == k * (k - 1)


def test_tissus_proches_seulement():
    """E107 : deux points éloignés d'un même morceau de tissu ne disent plus « même matière ». Les autres classes ne changent pas."""
    lieu = torch.tensor([[0, 0], [0, 3], [0, 20], [5, 0], [5, 20]])
    e, c = torch.tensor([1, 1, 1, 2, 2]), torch.tensor([tv.TISSU] * 3 + [BOIS] * 2)
    w = tv.paires_voulues(e, c, lieu, 6)
    assert w[0, 1] and not w[0, 2] and not w[1, 2]  # tissu
    assert w[3, 4] and w[0, 3] and w[2, 4]  # bois éloigné, et deux classes
    assert torch.equal(tv.paires_voulues(e, c), tv.paires_voulues(e, c, lieu, 99))


def test_paires_entre_pieces():
    """E110 : deux morceaux de bois séparés comptent pour la moitié des paires « même », même s'ils sont rares."""
    lieu = torch.tensor([[y, x] for y in range(6) for x in range(6)] + [[20, 20], [20, 21]])
    e = torch.tensor([1] * 36 + [1, 1])
    q = tv.pieces(e, lieu)
    assert len(set(q[:36])) == 1 and q[36] == q[37] != q[0]
    e2 = torch.cat([e, torch.full((10,), 2)])
    lieu2 = torch.cat([lieu, torch.tensor([[30, x] for x in range(10)])])
    c = torch.where(e2 == 1, 1001, 1002)
    z = torch.zeros(48, 4)
    z[36:38, 0] = 3.0  # la seconde pièce de la même matière est placée trop loin
    z[38:, 1] = 3.0
    b = torch.tensor(4.0)
    assert float(tv.perte_image(z, e2, c, b, lieu2, 0, 0.5)) > 1.5 * float(tv.perte_image(z, e2, c, b, lieu2))


def test_semis_de_petites_formes():
    from scipy import ndimage

    parts, nombres = [], []
    for g in range(30):
        m = tv.semis(200, 260, np.random.default_rng(g))
        parts.append(m.mean()), nombres.append(ndimage.label(m)[1])
    assert m.shape == (200, 260) and np.median(nombres) >= 5 and 0.01 < np.median(parts) < 0.5
