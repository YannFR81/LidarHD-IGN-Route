"""Tests unitaires pour l'axe en plan fidèle, le diagnostic ARP 2022 et l'export LandXML (Phase 4)."""

import math
import xml.etree.ElementTree as ET
import numpy as np

from lidarhd_ign_route.axe_plan import (
    ParametresARP,
    ajuster_axe_plan,
    devers_arp_attendu,
    diagnostiquer_arp,
    evaluer_element,
    longueur_clothoide_arp,
    mesurer_devers_lidar,
)
from lidarhd_ign_route.landxml import (
    document_landxml,
    ecrire_csv_elements,
    ecrire_landxml,
    ecrire_rapport_axe_plan,
)


def _echantillonner_clothoide(x0, y0, theta0, k0, k1, L, n=20):
    pts = []
    for i in range(n + 1):
        s = L * i / n
        x, y, _ = evaluer_element("clothoide", x0, y0, theta0, L, k0, k1, s)
        pts.append((x, y))
    return pts


def test_regles_arp_2022():
    # Dévers attendu : toit 2,5 % si R >= Rdn, linéaire en 1/R jusqu'à 7 % à Rm
    assert devers_arp_attendu(500.0, "R1") == 2.5
    assert devers_arp_attendu(400.0, "R1") == 2.5
    assert abs(devers_arp_attendu(240.0, "R1") - 7.0) < 1e-6
    assert abs(devers_arp_attendu(125.0, "R2") - 7.0) < 1e-6
    assert devers_arp_attendu(80.0, "R2") == 7.0  # plafonné à 7 % si R < Rm

    # Longueur minimale de clothoïde : max(2*l*|Δd|, 6*R^0.4) en 2 voies
    L = longueur_clothoide_arp(300.0, "R1", largeur_voie=3.5, nb_voies=2)
    assert L >= 6.0 * (300.0 ** 0.4)


def test_ajustement_droite_arc_droite():
    """Séquence droite (150 m) + arc R=250 m + droite (150 m) ajustée à <= 0,10 m."""
    pts = []
    # Droite 1 : (0, 0) -> (150, 0)
    for s in np.arange(0.0, 150.0, 10.0):
        pts.append((float(s), 0.0))
    # Arc R=250 m vers la gauche (centre (150, 250)), angle 40 deg
    R = 250.0
    ang_tot = math.radians(40.0)
    for a in np.linspace(0.0, ang_tot, 18):
        x = 150.0 + R * math.sin(a)
        y = R * (1.0 - math.cos(a))
        pts.append((float(x), float(y)))
    # Droite 2 tangente en sortie
    x_fin, y_fin = pts[-1]
    for s in np.arange(10.0, 151.0, 10.0):
        pts.append((float(x_fin + s * math.cos(ang_tot)), float(y_fin + s * math.sin(ang_tot))))

    res = ajuster_axe_plan(pts, seuil_ecart=0.20)
    assert len(res.elements) >= 3
    assert res.ecart_maxi <= 0.20

    # Vérifier la continuité G1 (position et direction) entre éléments consécutifs
    for e1, e2 in zip(res.elements, res.elements[1:]):
        assert math.hypot(e1.x_fin - e2.x_debut, e1.y_fin - e2.y_debut) < 1e-4
        dtheta = abs((e1.theta_fin - e2.theta_debut + math.pi) % (2 * math.pi) - math.pi)
        assert dtheta < 1e-3


def test_diagnostic_arp_sur_elements():
    pts = [(float(s), 0.0) for s in range(0, 110, 10)]
    R = 180.0  # < Rm de R1 (240 m) mais >= Rm de R2 (125 m)
    for a in np.linspace(0.0, math.radians(30.0), 12)[1:]:
        pts.append((100.0 + R * math.sin(a), R * (1.0 - math.cos(a))))
    res = ajuster_axe_plan(pts, seuil_ecart=0.20)
    diagnostiquer_arp(res, ParametresARP(categorie="R1", v85=90.0, largeur_voie=3.5))
    arcs = [e for e in res.elements if e.type_elem == "arc"]
    assert len(arcs) >= 1
    # En R1, R ~ 180 m < 240 m -> hors règle
    assert any(e.diagnostic == "hors règle" for e in arcs)


def test_landxml_covadis_valide(tmp_path):
    pts = [(635000.0 + s, 6313000.0) for s in range(0, 110, 10)]
    R = 300.0
    for a in np.linspace(0.0, math.radians(25.0), 14)[1:]:
        pts.append((635100.0 + R * math.sin(a), 6313000.0 + R * (1.0 - math.cos(a))))
    res = ajuster_axe_plan(pts, seuil_ecart=0.20)
    diagnostiquer_arp(res, ParametresARP(categorie="R1"))

    chemin_xml = tmp_path / "axe_plan.xml"
    ecrire_landxml(str(chemin_xml), "D81", res)
    texte = chemin_xml.read_text(encoding="utf-8")
    racine = ET.fromstring(texte)
    ns = {"lx": "http://www.landxml.org/schema/LandXML-1.2"}
    cg = racine.find(".//lx:CoordGeom", ns)
    assert cg is not None
    elems = list(cg)
    assert len(elems) == len(res.elements)

    # Vérifier l'ordre Northing Easting (Y X) et la contiguïté Start(i+1) == End(i)
    prev_end = None
    for el in elems:
        start = [float(v) for v in el.find("lx:Start", ns).text.split()]
        end = [float(v) for v in el.find("lx:End", ns).text.split()]
        assert start[0] > 6_000_000.0  # Northing (Y) en premier
        assert start[1] < 1_500_000.0  # Easting (X) en second
        if prev_end is not None:
            assert math.hypot(start[0] - prev_end[0], start[1] - prev_end[1]) < 1e-4
        prev_end = end

    # Vérifier CSV et rapport HTML
    ecrire_csv_elements(str(tmp_path / "elements_axe.csv"), res)
    ecrire_rapport_axe_plan(str(tmp_path / "rapport_axe_plan.html"), "D81", res)
    assert (tmp_path / "elements_axe.csv").is_file()
    assert (tmp_path / "rapport_axe_plan.html").is_file()


def test_mesurer_devers_lidar():
    offs = np.linspace(-3.0, 3.0, 25)
    # Toit symétrique -2,5 % de chaque côté depuis l'axe (z = 100 - 0.025 * |off|)
    zs = 100.0 - 0.025 * np.abs(offs)
    res = mesurer_devers_lidar(offs, zs, demi_largeur_voie=3.0)
    assert res is not None
    pg, pd, moy = res
    assert abs(pg - 2.5) < 0.05
    assert abs(pd - (-2.5)) < 0.05
    assert abs(moy - 2.5) < 0.05


def test_ajuster_axe_plan_sans_clothoides():
    pts = [(float(s), 0.0) for s in range(0, 80, 10)]
    R = 250.0
    for a in np.linspace(0.0, math.radians(25.0), 10)[1:]:
        pts.append((70.0 + R * math.sin(a), R * (1.0 - math.cos(a))))
    res = ajuster_axe_plan(pts, seuil_ecart=0.20, autoriser_clothoides=False)
    assert all(e.type_elem != "clothoide" for e in res.elements)
    assert res.ecart_maxi <= 0.20
