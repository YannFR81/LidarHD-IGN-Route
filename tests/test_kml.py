"""lidarhd_ign_route.kml : export KML (Google Earth), sans QGIS."""

import xml.etree.ElementTree as ET

import pytest

from lidarhd_ign_route.kml import document, ecrire

NS = {"k": "http://www.opengis.net/kml/2.2"}


def test_document_axe_points_corridor_dalles(tmp_path):
    axe = [[(700000.0, 6600000.0), (701000.0, 6600500.0)]]
    points = [(700000.0, 6600000.0, "DEBUT 81-D84-U-4 PR 23+0"), (701000.0, 6600500.0, "FIN <test> & co")]
    corridor = [[[(699900, 6599900), (701100, 6599900), (701100, 6600600), (699900, 6600600)]]]
    dalles = [("0700-6601", "présente"), ("0701-6601", "à télécharger"), ("0702-6601", "non publiée")]
    chemin = ecrire(str(tmp_path / "sous" / "axe.kml"), "D84 PR 23 → 25", axe, points, corridor, dalles, "essai")
    racine = ET.parse(chemin).getroot()                  # XML bien formé (caractères spéciaux échappés)
    doc = racine.find("k:Document", NS)
    assert doc.find("k:name", NS).text == "D84 PR 23 → 25"
    noms = [p.find("k:name", NS).text for p in doc.iter("{%s}Placemark" % NS["k"])]
    assert noms == ["0700-6601", "0701-6601", "0702-6601", "Corridor", "Axe",
                    "DEBUT 81-D84-U-4 PR 23+0", "FIN <test> & co"]
    # ordre KML : longitude, latitude ; origine Lambert 93 = 3° E, 46,5° N
    coords = doc.find(".//k:LineString/k:coordinates", NS).text.split()
    lon, lat, z = map(float, coords[0].split(","))
    assert lon == pytest.approx(3.0, abs=1e-6) and lat == pytest.approx(46.5, abs=1e-6) and z == 0
    # anneaux fermés
    anneau = doc.find(".//k:Polygon//k:coordinates", NS).text.split()
    assert anneau[0] == anneau[-1] and len(anneau) == 5
    styles = [p.find("k:styleUrl", NS).text for p in doc.iter("{%s}Placemark" % NS["k"])][:3]
    assert styles == ["#dalle_presente", "#dalle_a_telecharger", "#dalle_non_publiee"]


def test_document_plusieurs_morceaux_et_vide():
    k = document("route entière", [[(0, 0), (1, 1)], [(2, 2), (3, 3)], [(4, 4)]])
    assert "<name>Axe 1</name>" in k and "<name>Axe 2</name>" in k and "Axe 3" not in k
    ET.fromstring(k.split("\n", 1)[1])
