"""Essai réel hors écran du mode « Mon axe (couche ligne) » avec un arc (CompoundCurve / CircularString).

Lancement :
    D:\\OSGeo4W\\bin\\python-qgis-ltr.bat essais\\essai_mode_axe.py
"""

import os
import shutil
import sys
import tempfile

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if RACINE not in sys.path:
    sys.path.insert(0, RACINE)

from qgis.core import QgsApplication, QgsFeature, QgsGeometry, QgsProject, QgsVectorLayer

from lidarhd_ign_route.moteur import executer, preparer_entrees
from lidarhd_ign_route.parametres import Parametres


def main():
    app = QgsApplication([], False)
    app.initQgis()
    sortie = tempfile.mkdtemp(prefix="lidarhd_essai_axe_")
    try:
        couche = QgsVectorLayer("CompoundCurve?crs=EPSG:3944", "axe_covadis", "memory")
        wkt = (
            "COMPOUNDCURVE ("
            "(1618095.67 3162701.86, 1618685.31 3163398.55), "
            "CIRCULARSTRING (1618685.31 3163398.55, 1618780.0 3163740.0, 1618728.72 3164086.15), "
            "(1618728.72 3164086.15, 1618952.48 3164506.90)"
            ")"
        )
        feat = QgsFeature(couche.fields())
        feat.setGeometry(QgsGeometry.fromWkt(wkt))
        assert not feat.geometry().isEmpty(), "Géométrie CompoundCurve vide"
        couche.dataProvider().addFeatures([feat])
        QgsProject.instance().addMapLayer(couche)

        p = Parametres(
            mode="axe",
            couche_axe=couche.id(),
            largeur_gauche=80.0,
            largeur_droite=120.0,
            dossier_dalles=r"D:\LidarHD",
            dossier_sortie=sortie,
            scr_sortie="EPSG:3944",
        )
        assert p.erreurs() == [], f"Paramètres invalides : {p.erreurs()}"

        entrees = preparer_entrees(p)
        nb_sommets = len(entrees["axe"][0])
        print(f"Sommets après convertToStraightSegment : {nb_sommets}")
        assert nb_sommets > 10, f"L'arc CircularString n'a pas été discrétisé ({nb_sommets} sommets)"

        res = executer(p, entrees)
        print("Statut :", res["statut"])
        print("Stats :", res["stats"])
        print("Alertes :", res["alertes"])
        print("Fichiers :", sorted(res["fichiers"]))

        assert res["statut"] == "ok", f"Statut inattendu : {res}"
        assert res["stats"]["points"] > 0
        for cle in ("axe", "corridor", "axe_dxf", "nuage", "mnt", "courbes", "courbes_dxf", "rapport"):
            chemin = res["fichiers"].get(cle)
            assert chemin and os.path.isfile(chemin), f"Sortie manquante : {cle} -> {chemin}"
        print("ESSAI MODE AXE OK")
    finally:
        QgsProject.instance().removeAllMapLayers()
        shutil.rmtree(sortie, ignore_errors=True)
        app.exitQgis()


if __name__ == "__main__":
    main()
