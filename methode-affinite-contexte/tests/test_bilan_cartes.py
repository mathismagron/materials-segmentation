import pytest

from labo.reel import bilan_cartes


@pytest.mark.parametrize("objets", ["straw_hat", "obj_16_friends_cup", "obj_18_fabric_hat,obj_13_mushroom", "obj_13_mushroom,sneakers", "s12_montre,moka_pot", "e02_bottine,d01_masque"])
def test_une_preuve_et_un_autre_jeu_ne_se_melent_pas(objets):
    with pytest.raises(AssertionError):
        bilan_cartes.principal(["a=/nulle/part", "--objets", objets])


def test_meme_avec_le_droit_les_preuves_se_notent_seules():
    with pytest.raises(AssertionError):
        bilan_cartes.principal(["a=/nulle/part", "--preuve", "--objets", "obj_16_friends_cup,sneakers"])
