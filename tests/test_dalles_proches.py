"""dalles.dalles_proches / blocs : dalles à télécharger autour de l'axe, sans QGIS."""

import pytest

from lidarhd_ign_route.dalles import blocs, dalles_proches, distance_segment_rectangle, emprise_dalle


def test_distance_segment_rectangle():
    r = (0, 0, 1000, 1000)
    assert distance_segment_rectangle((500, 500), (600, 600), r) == 0          # dedans
    assert distance_segment_rectangle((-100, 500), (1100, 500), r) == 0        # traverse
    assert distance_segment_rectangle((-300, -300), (-300, 2000), r) == pytest.approx(300)
    assert distance_segment_rectangle((1300, 1400), (1600, 1400), r) == pytest.approx(500)   # coin (1000, 1000)


def test_dalles_proches_ligne_horizontale():
    # ligne y = 6 291 500 (milieu de la rangée 6292), de x = 619 500 à 620 500
    ligne = [(619500.0, 6291500.0), (620500.0, 6291500.0)]
    assert dalles_proches([ligne], 0) == {"0619-6292", "0620-6292"}
    # 300 m : la rangée au-dessus et en dessous restent à 500 m → non ; les colonnes voisines à 500 m → non
    assert dalles_proches([ligne], 300) == {"0619-6292", "0620-6292"}
    # 600 m : rangées 6291 et 6293, colonnes 0618 et 0621 ; les coins (à 707 m) restent exclus
    noms = dalles_proches([ligne], 600)
    assert {"0619-6293", "0619-6291", "0618-6292", "0621-6292"} <= noms
    assert "0618-6291" not in noms and len(noms) == 8


def test_dalles_proches_bord_exact_et_nom():
    # ligne sur la limite x = 620 000 : les deux colonnes la touchent
    noms = dalles_proches([[(620000.0, 6291200.0), (620000.0, 6291800.0)]], 0)
    assert noms == {"0619-6292", "0620-6292"}
    for n in noms:
        x0, y0, x1, y1 = emprise_dalle(n)
        assert x1 - x0 == 1000 and y1 - y0 == 1000


def test_blocs_regroupe_par_5_km():
    noms = {"0621-6292", "0622-6292", "0626-6292"}
    groupes = blocs(noms)
    assert sorted(len(m) for _bb, m in groupes) == [1, 2]
    assert set().union(*(m for _bb, m in groupes)) == noms
    for bb, membres in groupes:
        for n in membres:
            x0, y0, x1, y1 = emprise_dalle(n)
            assert bb[0] <= x1 and bb[2] >= x0 and bb[1] <= y1 and bb[3] >= y0
