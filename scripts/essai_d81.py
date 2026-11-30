"""Essai de référence D81 hors fenêtre QGIS (CAHIER_DES_CHARGES.md §16).

Usage :
    D:\\OSGeo4W\\bin\\python-qgis-ltr.bat scripts\\essai_d81.py
"""

from collections import Counter
import math
import os
import sys

import numpy as np
from qgis.core import (
    QgsApplication,
    QgsCoordinateReferenceSystem,
    QgsCoordinateTransform,
    QgsGeometry,
    QgsProject,
    QgsVectorLayer,
)

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if RACINE not in sys.path:
    sys.path.insert(0, RACINE)

from lidarhd_ign_route.moteur import charger_sol_lidar_local, outils
from lidarhd_ign_route.ortho_wmts import LecteurOrthoWMTS
from lidarhd_ign_route.recalage_axe import recaler_axe
from lidarhd_ign_route.sorties_recalage import exporter_recalage


AXE_DEFAUT = r"D:\LidarHD\sorties\D81_clics_20261130-1914\axe.gpkg"
PTS_DEFAUT = r"D:\LidarHD\troncons\D81_points_reference.gpkg"


def _dist_point_polylignes(px, py, portions):
    """Distance minimale (m) d'un point (px, py) à une liste de polylignes."""
    d_min = float("inf")
    for poly in portions:
        for (ax, ay), (bx, by) in zip(poly, poly[1:]):
            dx, dy = bx - ax, by - ay
            l2 = dx * dx + dy * dy
            t = 0.0 if l2 == 0.0 else max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / l2))
            d = math.hypot(px - (ax + t * dx), py - (ay + t * dy))
            if d < d_min:
                d_min = d
    return d_min


def main():
    args_pos = [a for a in sys.argv[1:] if not a.startswith("--")]
    axe_path = args_pos[0] if len(args_pos) > 0 else AXE_DEFAUT
    pts_path = args_pos[1] if len(args_pos) > 1 else PTS_DEFAUT

    app = QgsApplication([], False)
    app.initQgis()
    l93 = QgsCoordinateReferenceSystem("EPSG:2154")

    def charger(uri):
        couche = QgsVectorLayer(uri, "c", "ogr")
        assert couche.isValid(), f"Couche invalide : {uri}"
        tr = QgsCoordinateTransform(couche.crs(), l93, QgsProject.instance())
        geoms = []
        for f in couche.getFeatures():
            g = QgsGeometry(f.geometry())
            g.transform(tr)
            geoms.append((f.id(), g))
        return geoms

    axes = charger(axe_path)
    geom_axe = axes[0][1]
    for _, g in axes[1:]:
        geom_axe = geom_axe.combine(g)
    geom_axe = geom_axe.mergeLines()
    sommets = [(p.x(), p.y()) for p in geom_axe.asPolyline()]

    pts = [(fid, g.asPoint().x(), g.asPoint().y(), geom_axe.lineLocatePoint(g)) for fid, g in charger(pts_path)]
    pts.sort(key=lambda t: t[3])

    lecteur = LecteurOrthoWMTS(max_tuiles=200)
    sol_lidar = charger_sol_lidar_local(r"D:\LidarHD", [sommets], marge=18.0)
    res = recaler_axe(sommets, lecteur, precision_planimetrique=2.5, pas=10.0, lidar_points_sol=sol_lidar)

    compteur = Counter(r.methode for r in res.profils)
    print(f"Axe BD TOPO : {geom_axe.length():.1f} m | {len(res.profils)} profils | {len(res.portions)} portion(s) fiable(s)")
    print(f"Méthodes : {dict(compteur)} | Tuiles WMTS lues : {lecteur.nb_requetes}")
    raisons = Counter(r.raison for r in res.profils if not r.fiable)
    print(f"Raisons rejet : {dict(raisons)}")
    ecs_lidar = [r.ecart_lidar for r in res.profils if r.methode == "mediane" and r.ecart_lidar is not None]
    devs = [r.devers_mesure for r in res.profils if r.devers_mesure is not None]
    if ecs_lidar:
        print(f"Contrôle ortho médiane / LiDAR ({len(ecs_lidar)} profils) : moy. {np.mean(ecs_lidar):.3f} m | médian {np.median(ecs_lidar):.3f} m | maxi {np.max(ecs_lidar):.3f} m")
    if devs:
        print(f"Dévers réel LiDAR ({len(devs)} profils) : médiane {np.median(devs):.2f} % | min {np.min(devs):.2f} % | max {np.max(devs):.2f} %")
    if "--diag" in sys.argv:
        for r in res.profils[:40]:
            d_str = f"{r.decalage:+.2f}" if r.decalage is not None else "None"
            print(f"  s={r.abscisse:6.1f} {r.methode:10s} d={d_str:>6s} {r.raison}")

    ecarts = []
    hors_seuil = []
    for fid, px, py, s in pts:
        d = _dist_point_polylignes(px, py, res.portions)
        ecarts.append(d)
        if d > 0.20:
            hors_seuil.append((fid, s, d))

    ecarts_arr = np.array(ecarts)
    print(f"\nPoints de référence ({len(pts)}) :")
    print(f"  Écart moyen : {ecarts_arr.mean():.3f} m | médian : {np.median(ecarts_arr):.3f} m | maxi : {ecarts_arr.max():.3f} m")
    print(f"  Points <= 0,20 m : {int(np.sum(ecarts_arr <= 0.20))}/{len(pts)}")
    if hors_seuil:
        print(f"  Points > 0,20 m ({len(hors_seuil)}) :")
        for fid, s, d in hors_seuil[:25]:
            print(f"    pt {fid:3d} (s={s:6.1f} m) : écart {d:.2f} m")

    if "--export" in sys.argv:
        dossier_out = os.path.join(os.path.dirname(axe_path), "recalage_test")
        exe_ogr = outils()["ogr2ogr"]
        sorties = exporter_recalage(dossier_out, "D81", res, scr="EPSG:2154", exe_ogr2ogr=exe_ogr)
        print(f"\nSorties Phase 2 écrites dans {dossier_out} :")
        for k, v in sorties.items():
            print(f"  {k:8s} -> {v} ({os.path.getsize(v)} octets)")

    app.exitQgis()


if __name__ == "__main__":
    main()
