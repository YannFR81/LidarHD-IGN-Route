"""Essai Phase 4 sur les 110 points de référence D81 -> LandXML + CSV + DXF + rapport HTML."""
import os
import sys
from collections import Counter
import numpy as np

sys.path.insert(0, r"C:\Users\steff\Documents\Projets\lidar-routes")

from qgis.core import (
    QgsApplication, QgsCoordinateReferenceSystem, QgsCoordinateTransform,
    QgsGeometry, QgsProject, QgsVectorLayer,
)
from lidarhd_ign_route.axe_plan import ParametresARP, ajuster_axe_plan, diagnostiquer_arp
from lidarhd_ign_route.landxml import (
    ecrire_csv_elements, ecrire_dxf_axe_plan, ecrire_landxml, ecrire_rapport_axe_plan,
)
from lidarhd_ign_route.moteur import outils

AXE = r"D:\LidarHD\sorties\D81_clics_20261130-1914\axe.gpkg"
PTS = r"D:\LidarHD\troncons\D81_points_reference.gpkg"
OUT = r"D:\LidarHD\sorties\D81_clics_20261130-1914\axe_plan_test"

app = QgsApplication([], False)
app.initQgis()
l93 = QgsCoordinateReferenceSystem("EPSG:2154")

ca = QgsVectorLayer(AXE, "a", "ogr")
tra = QgsCoordinateTransform(ca.crs(), l93, QgsProject.instance())
ga = list(ca.getFeatures())[0].geometry()
ga.transform(tra)
ga = ga.mergeLines()

cp = QgsVectorLayer(PTS, "p", "ogr")
trp = QgsCoordinateTransform(cp.crs(), l93, QgsProject.instance())
pts_s = []
for f in cp.getFeatures():
    g = QgsGeometry(f.geometry())
    g.transform(trp)
    p = g.asPoint()
    pts_s.append((ga.lineLocatePoint(g), (p.x(), p.y())))
pts_s.sort(key=lambda t: t[0])
pts = [p for _, p in pts_s]

res = ajuster_axe_plan(pts, seuil_ecart=0.20)
params = ParametresARP(categorie="R1", v85=90.0, largeur_voie=3.5, nb_voies=2)
diagnostiquer_arp(res, params)

types = Counter(e.type_elem for e in res.elements)
diags = Counter(e.diagnostic for e in res.elements)
print(f"Points D81 : {len(pts)} | Éléments : {len(res.elements)} {dict(types)}")
print(f"Écart maxi aux points fiables : {res.ecart_maxi:.3f} m | moyen : {res.ecart_moyen:.3f} m | douteux : {len(res.points_douteux)}")
if res.points_douteux:
    print("Points douteux :", [(d["index"], d["abscisse"], d["ecart_local"], d["ecart_axe"]) for d in res.points_douteux])
print(f"Diagnostic ARP (R1, V85=90) : {dict(diags)}")

ecrire_landxml(os.path.join(OUT, "axe_plan.xml"), "D81", res)
ecrire_csv_elements(os.path.join(OUT, "elements_axe.csv"), res)
ecrire_rapport_axe_plan(os.path.join(OUT, "rapport_axe_plan.html"), "D81", res, params_arp=params)
ecrire_dxf_axe_plan(outils()["ogr2ogr"], os.path.join(OUT, "axe_plan.dxf"), res, scr="EPSG:2154")
print(f"Sorties Phase 4 écrites dans {OUT}")
app.exitQgis()
