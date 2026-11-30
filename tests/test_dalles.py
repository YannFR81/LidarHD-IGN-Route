import os

import pytest

from lidarhd_ign_route.dalles import (
    ecrire_liens, emprise_dalle, expression_classes, fichier_local, pipeline_dalle, pipeline_fusion, repartir,
)


def test_emprise_dalle_coin_nord_ouest():
    assert emprise_dalle("0619-6292") == (619000.0, 6291000.0, 620000.0, 6292000.0)
    with pytest.raises(ValueError):
        emprise_dalle("n'importe quoi")


def test_fichier_local_repartition_et_liens(tmp_path):
    sous = tmp_path / "bloc"
    sous.mkdir()
    f = sous / "LHD_FXX_0619_6292_PTS_LAMB93_IGN69.copc.laz"
    f.write_bytes(b"LASF")
    assert fichier_local(str(tmp_path), "0619-6292") == str(f)
    assert fichier_local(str(tmp_path), "0620-6292") is None
    assert fichier_local("", "0619-6292") is None
    d1 = {"coordonnees_nw": "0619-6292", "url_npl": "https://exemple/a.copc.laz"}
    d2 = {"coordonnees_nw": "0620-6292", "url_npl": "https://exemple/b.copc.laz"}
    presentes, manquantes = repartir([d1, d2], str(tmp_path))
    assert presentes == [(d1, str(f))] and manquantes == [d2]
    liens = tmp_path / "liens.txt"
    assert ecrire_liens(manquantes, str(liens)) == ["https://exemple/b.copc.laz"]
    assert liens.read_text(encoding="utf-8") == "https://exemple/b.copc.laz\n"


def test_expression_classes():
    assert expression_classes((66, 2)) == "Classification == 2 || Classification == 66"


def test_pipeline_dalle_lambert93_sans_reprojection():
    p = pipeline_dalle("d.laz", "POLYGON((0 0,1 0,1 1,0 0))", (2, 66), "s.laz")["pipeline"]
    assert [e["type"] for e in p] == ["readers.copc", "filters.expression", "writers.las"]
    assert p[0]["polygon"].startswith("POLYGON")
    assert p[-1]["a_srs"] == "EPSG:2154"


def test_pipeline_dalle_cc44_reprojette():
    p = pipeline_dalle("d.laz", "POLYGON((0 0,1 0,1 1,0 0))", (2,), "s.laz", "EPSG:3944")["pipeline"]
    # reprojection avant le tri par classe
    assert p[1] == {"type": "filters.reprojection", "in_srs": "EPSG:2154", "out_srs": "EPSG:3944"}
    assert p[2]["type"] == "filters.expression" and p[-1]["a_srs"] == "EPSG:3944"


def test_pipeline_dalle_deux_sorties_une_lecture():
    p = pipeline_dalle("d.laz", "POLYGON((0 0,1 0,1 1,0 0))", (2, 66), "sol.laz", "EPSG:3944",
                       classes_complet=(2, 3, 4, 5, 66), sortie_complet="complet.laz")["pipeline"]
    # une seule lecture, une seule feuille (PDAL n'en exécute qu'une) : écrivains enchaînés filtrés par « where »
    assert [e["type"] for e in p] == ["readers.copc", "filters.reprojection", "writers.las", "writers.las"]
    complet, sol = p[2], p[3]
    assert complet["filename"] == "complet.laz" and "Classification == 5" in complet["where"]
    assert sol["filename"] == "sol.laz" and sol["where"] == "Classification == 2 || Classification == 66"
    assert all("inputs" not in e and "tag" not in e for e in p)


def test_lire_comptes_classes():
    from lidarhd_ign_route.dalles import lire_comptes_classes
    info = {"stats": {"statistic": [{"name": "Classification",
                                      "counts": ["1.000000/80717", "2.000000/17592997", "66.000000/98"]}]}}
    assert lire_comptes_classes(info) == {1: 80717, 2: 17592997, 66: 98}
    assert lire_comptes_classes({"stats": {}}) == {}


def test_pipeline_fusion():
    p = pipeline_fusion(["a.laz", "b.laz"], "s.laz", "EPSG:2154")["pipeline"]
    assert [e["type"] for e in p] == ["readers.las", "readers.las", "filters.merge", "writers.las"]


def test_pipeline_decoupe_sans_eclaircir():
    from lidarhd_ign_route.dalles import pipeline_decoupe
    p = pipeline_decoupe("n.laz", "d/nuage_sol_#.laz", 500000, "EPSG:3944")["pipeline"]
    assert [e["type"] for e in p] == ["readers.las", "filters.chipper", "writers.las"]
    assert p[1]["capacity"] == 500000
    assert p[2]["filename"].endswith("_#.laz") and p[2]["a_srs"] == "EPSG:3944"


def test_eclaircir_plus_bas():
    np = pytest.importorskip("numpy")
    from lidarhd_ign_route.dalles import eclaircir_plus_bas
    x = np.array([0.1, 0.2, 0.9, 1.5, 1.6])
    y = np.array([0.1, 0.5, 0.9, 0.2, 0.3])
    z = np.array([10.0, 9.0, 11.0, 5.0, 4.0])
    garde = eclaircir_plus_bas(x, y, z, 1.0)
    assert list(garde) == [1, 4]   # maille (0,0) : z=9 ; maille (1,0) : z=4
