"""Garde-fous des profils d'E021. Scène jouet, sans données."""

import numpy as np

from matseg import pics, profil
from tests.test_pics import scene


def test_les_profils_recomptent_les_pics_sans_en_changer_le_total():
    d, m = scene()
    s = pics.mesurer(d, m)
    brillant = np.arange(40) >= 20
    mesures, p = profil.par_angle(s)
    assert mesures.sum() == s["reflet"].sum() and p.sum() == (s["reflet"] & s["pic"]).sum()
    assert p[3:].sum() == 0 and p[:3].sum() > 0
    assert profil.par_angle(s, ~brillant)[1].sum() == 0
    bande, pres, pb, pp = profil.par_morceau(s, brillant.astype(int), 2)
    assert bande.sum() == mesures.sum() and pb.tolist() == [0, p.sum()] and pp.tolist() == [0, p.sum()]
    assert (pres < bande).all()


def test_les_classes_de_diffus_sont_egales_et_rangees():
    d, m = scene()
    m = m * (1 + np.arange(40)[d["i"]] / 40)[:, None, None].astype(np.float32)
    lignes = profil.par_diffus(pics.mesurer(d, m), classes=4)
    assert [l["points"] for l in lignes] == [10, 10, 10, 10]
    albedos = [l["albedo_gris_median"] for l in lignes]
    assert albedos == sorted(albedos) and 0.4 < albedos[0] < 0.75 and 0.8 < albedos[-1] < 1.1
    assert sum(l["mesures"] for l in lignes) > 0 and all(l["pics_pres"] <= l["pics"] for l in lignes)
