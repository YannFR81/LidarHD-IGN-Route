"""Tests unitaires pour les sorties Phase 2 (CSV, KML, rapport HTML) sans dépendance QGIS."""

import csv
import xml.etree.ElementTree as ET

from lidarhd_ign_route.recalage_axe import ResultatProfil, ResultatRecalage
from lidarhd_ign_route.sorties_recalage import (
    document_kml_recale,
    ecrire_csv_decalages,
    ecrire_kml_recale,
    ecrire_rapport_recalage,
    html_rapport_recalage,
)


def _resultat_exemple():
    profils = [
        ResultatProfil(0.0, 635000.0, 6313000.0, 635001.2, 6313000.0, 1.2, "mediane", 0.90, True, ""),
        ResultatProfil(10.0, 635000.0, 6313010.0, 635001.4, 6313010.0, 1.4, "mediane", 0.85, True, ""),
        ResultatProfil(20.0, 635000.0, 6313020.0, None, None, None, "non_recale", 0.0, False, "ombre"),
        ResultatProfil(30.0, 635000.0, 6313030.0, 635001.3, 6313030.0, 1.3, "rives", 0.65, True, "sans ligne médiane"),
        ResultatProfil(40.0, 635000.0, 6313040.0, 635001.1, 6313040.0, 1.1, "mediane", 0.50, True, ""),
    ]
    portions = [
        [(635001.2, 6313000.0), (635001.4, 6313010.0)],
        [(635001.3, 6313030.0), (635001.1, 6313040.0)],
    ]
    return ResultatRecalage(profils=profils, portions=portions)


def test_ecrire_csv_decalages(tmp_path):
    res = _resultat_exemple()
    chemin = tmp_path / "decalages_axe.csv"
    ecrire_csv_decalages(str(chemin), res)
    assert chemin.is_file()

    with open(chemin, "r", encoding="utf-8-sig", newline="") as f:
        lignes = list(csv.DictReader(f, delimiter=";"))
    assert len(lignes) == 5
    assert lignes[0]["methode"] == "mediane"
    assert lignes[0]["decalage"] == "1.200"
    assert lignes[2]["methode"] == "non_recale"
    assert lignes[2]["x_recale"] == ""
    assert lignes[2]["raison"] == "ombre"


def test_kml_recale_valide_et_sans_icone_distante(tmp_path):
    res = _resultat_exemple()
    chemin = tmp_path / "axe_recale.kml"
    ecrire_kml_recale(str(chemin), "D81", res)
    texte = chemin.read_text(encoding="utf-8")

    # Aucune icône distante (compatibilité cartes.gouv.fr)
    assert "http://maps.google.com" not in texte
    assert "IGN" in texte

    racine = ET.fromstring(texte)
    ns = {"k": "http://www.opengis.net/kml/2.2"}
    lignes = racine.findall(".//k:LineString", ns)
    points = racine.findall(".//k:Point", ns)
    assert len(lignes) == 2
    assert len(points) == 1  # uniquement le profil non recalé


def test_html_rapport_recalage(tmp_path):
    res = _resultat_exemple()
    chemin = tmp_path / "rapport_recalage.html"
    ecrire_rapport_recalage(str(chemin), "D81", res, date_ortho="2023-06-15")
    html_txt = chemin.read_text(encoding="utf-8")

    assert "D81" in html_txt
    assert "2023-06-15" in html_txt
    assert "mediane" in html_txt
    assert "non_recale" in html_txt
    assert "ombre" in html_txt
    assert "<svg" in html_txt
    assert "YannFR81" in html_txt
