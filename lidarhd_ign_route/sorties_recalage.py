"""Sorties du recalage d'axe (Phase 2) : CSV, KML, rapport HTML, GPKG (3 couches) et DXF (3 calques).

Les fonctions CSV, KML et rapport HTML sont en Python pur (sans dépendance à QGIS).
Les fonctions GPKG et DXF utilisent ``qgis.core`` et ``ogr2ogr`` comme ``moteur.py``.
"""

import csv
import html
import os
import subprocess
import tempfile
from collections import Counter

import numpy as np

from .lambert import depuis_lambert93

GENERATEUR = "LiDAR HD IGN Route (YannFR81)"
ATTRIBUTION_IGN = "IGN – BD ORTHO 20 cm, BD TOPO (Licence Ouverte Etalab 2.0)"


def ecrire_csv_decalages(chemin, resultat):
    """Écrit ``decalages_axe.csv`` (un profil par ligne, séparateur ``;``)."""
    os.makedirs(os.path.dirname(os.path.abspath(chemin)), exist_ok=True)
    colonnes = [
        "abscisse", "x_bd", "y_bd", "x_recale", "y_recale",
        "decalage", "methode", "confiance", "ecart_lidar", "devers_mesure", "raison",
    ]
    with open(chemin, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(colonnes)
        for r in resultat.profils:
            w.writerow([
                f"{r.abscisse:.1f}",
                f"{r.x_bd:.3f}",
                f"{r.y_bd:.3f}",
                f"{r.x_recale:.3f}" if r.x_recale is not None else "",
                f"{r.y_recale:.3f}" if r.y_recale is not None else "",
                f"{r.decalage:.3f}" if r.decalage is not None else "",
                r.methode,
                f"{r.confiance:.2f}",
                f"{r.ecart_lidar:.3f}" if r.ecart_lidar is not None else "",
                f"{r.devers_mesure:.2f}" if r.devers_mesure is not None else "",
                r.raison,
            ])
    return chemin


def _coords_kml(points):
    res = []
    for x, y in points:
        lon, lat = depuis_lambert93(x, y)
        res.append(f"{lon:.7f},{lat:.7f},0")
    return " ".join(res)


def document_kml_recale(nom, resultat, description=""):
    """Génère le KML de l'axe recalé (portions fiables + points non recalés), styles simples."""
    e = html.escape
    desc = description or ATTRIBUTION_IGN
    morceaux = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<kml xmlns="http://www.opengis.net/kml/2.2"><Document>',
        f"<name>{e(nom)} — Axe recalé</name>",
        f"<description>{e(desc)}</description>",
        '<Style id="axe_recale"><LineStyle><color>ff2e8a2a</color><width>3</width></LineStyle></Style>',
        '<Style id="point_non_recale"><LabelStyle><scale>0.8</scale></LabelStyle></Style>',
    ]
    for i, portion in enumerate(resultat.portions, start=1):
        if len(portion) >= 2:
            morceaux.append(
                f"<Placemark><name>Axe recalé {i}</name><styleUrl>#axe_recale</styleUrl>"
                f"<LineString><tessellate>1</tessellate><coordinates>{_coords_kml(portion)}</coordinates>"
                f"</LineString></Placemark>"
            )
    for r in resultat.profils:
        if not r.fiable:
            lib = f"s={r.abscisse:.0f} m ({r.raison or 'non recalé'})"
            morceaux.append(
                f"<Placemark><name>{e(lib)}</name><styleUrl>#point_non_recale</styleUrl>"
                f"<Point><coordinates>{_coords_kml([(r.x_bd, r.y_bd)])}</coordinates></Point></Placemark>"
            )
    morceaux.append("</Document></kml>")
    return "\n".join(morceaux) + "\n"


def ecrire_kml_recale(chemin, nom, resultat, description=""):
    """Écrit ``axe_recale.kml`` (WGS84, compatible cartes.gouv.fr)."""
    os.makedirs(os.path.dirname(os.path.abspath(chemin)), exist_ok=True)
    with open(chemin, "w", encoding="utf-8") as f:
        f.write(document_kml_recale(nom, resultat, description=description))
    return chemin


def _svg_ecarts(profils):
    """Graphique SVG du décalage latéral d(s) le long de l'axe."""
    if not profils:
        return ""
    w, h, pad = 760, 200, 36
    s_max = max(p.abscisse for p in profils) or 1.0
    decs = [p.decalage for p in profils if p.fiable and p.decalage is not None]
    d_lim = max(1.0, max((abs(d) for d in decs), default=1.0) * 1.15)

    def px(s):
        return pad + (w - 2 * pad) * (s / s_max)

    def py(d):
        return h / 2.0 - (h / 2.0 - pad) * (d / d_lim)

    morceaux = [
        f"<svg width='{w}' height='{h}' viewBox='0 0 {w} {h}' style='border:1px solid #ddd;background:#fafafa'>",
        f"<line x1='{pad}' y1='{h/2:.1f}' x2='{w-pad}' y2='{h/2:.1f}' stroke='#c33' stroke-dasharray='4,4'/>",
        f"<text x='6' y='{py(d_lim)+4:.1f}' font-size='10' fill='#555'>+{d_lim:.1f} m</text>",
        f"<text x='6' y='{h/2+4:.1f}' font-size='10' fill='#c33'>0</text>",
        f"<text x='6' y='{py(-d_lim)+4:.1f}' font-size='10' fill='#555'>-{d_lim:.1f} m</text>",
    ]
    pts_courants = []
    for p in profils:
        if p.fiable and p.decalage is not None:
            pts_courants.append(f"{px(p.abscisse):.1f},{py(p.decalage):.1f}")
        else:
            if len(pts_courants) >= 2:
                morceaux.append(f"<polyline fill='none' stroke='#2a8a2e' stroke-width='2' points='{' '.join(pts_courants)}'/>")
            pts_courants = []
            morceaux.append(f"<circle cx='{px(p.abscisse):.1f}' cy='{h/2:.1f}' r='3' fill='#e67e22'/>")
    if len(pts_courants) >= 2:
        morceaux.append(f"<polyline fill='none' stroke='#2a8a2e' stroke-width='2' points='{' '.join(pts_courants)}'/>")
    morceaux.append("</svg>")
    return "".join(morceaux)


def html_rapport_recalage(nom_route, resultat, date_ortho=""):
    """Génère le rapport HTML du recalage d'axe."""
    e = html.escape
    profils = resultat.profils
    n = len(profils) or 1
    compteur = Counter(p.methode for p in profils)
    decs = np.array([p.decalage for p in profils if p.fiable and p.decalage is not None], dtype=float)
    moy = float(np.mean(decs)) if len(decs) else 0.0
    abs_max = float(np.max(np.abs(decs))) if len(decs) else 0.0
    a_verifier = [p for p in profils if not p.fiable or p.confiance < 0.6]

    lignes = [
        "<!doctype html><html lang='fr'><head><meta charset='utf-8'>",
        f"<title>Recalage de l’axe — {e(nom_route)}</title>",
        "<style>body{font-family:Segoe UI,Arial,sans-serif;margin:24px;max-width:960px;color:#222}"
        "table{border-collapse:collapse;margin:8px 0 18px}td,th{border:1px solid #ccc;padding:4px 8px;text-align:left}"
        "th{background:#eef3ee}.alerte{color:#9a3c00}.note{color:#555;font-size:90%}</style></head><body>",
        f"<h1>Recalage de l’axe — {e(nom_route)}</h1>",
        "<h2>Synthèse</h2><table>",
        f"<tr><th>Profils analysés</th><td>{len(profils)}</td></tr>",
        f"<tr><th>Portions continues fiables</th><td>{len(resultat.portions)}</td></tr>",
        f"<tr><th>Décalage moyen (+ à droite)</th><td>{moy:+.2f} m</td></tr>",
        f"<tr><th>Décalage maximal (valeur absolue)</th><td>{abs_max:.2f} m</td></tr>",
    ]
    if date_ortho:
        lignes.append(f"<tr><th>Date de prise de vue ortho</th><td>{e(date_ortho)}</td></tr>")
    ecs_lidar = [p.ecart_lidar for p in profils if p.ecart_lidar is not None]
    devs = [p.devers_mesure for p in profils if p.devers_mesure is not None]
    if ecs_lidar:
        lignes.append(f"<tr><th>Contrôle ortho / LiDAR (moy. / max)</th><td>{float(np.mean(ecs_lidar)):.2f} m / {float(np.max(ecs_lidar)):.2f} m ({len(ecs_lidar)} profils)</td></tr>")
    if devs:
        lignes.append(f"<tr><th>Dévers réel LiDAR (médiane)</th><td>{float(np.median(devs)):.2f} % ({len(devs)} profils)</td></tr>")
    lignes.append("</table>")

    lignes.append("<h2>Répartition par méthode</h2><table><tr><th>Méthode</th><th>Profils</th><th>Part</th></tr>")
    for meth, nb in sorted(compteur.items()):
        lignes.append(f"<tr><td>{e(meth)}</td><td>{nb}</td><td>{100.0 * nb / n:.1f} %</td></tr>")
    lignes.append("</table>")

    lignes.append("<h2>Profil des décalages latéraux (BD TOPO → axe recalé)</h2>")
    lignes.append(_svg_ecarts(profils))

    if a_verifier:
        lignes.append("<h2>Points à vérifier à l’œil</h2><table>"
                      "<tr><th>Abscisse</th><th>Méthode</th><th>Confiance</th><th>Raison</th></tr>")
        for p in a_verifier:
            lignes.append(
                f"<tr><td>{p.abscisse:.0f} m</td><td>{e(p.methode)}</td>"
                f"<td>{p.confiance:.2f}</td><td>{e(p.raison)}</td></tr>"
            )
        lignes.append("</table>")

    lignes.append(f"<p class='note'>{e(ATTRIBUTION_IGN)} — {e(GENERATEUR)}</p></body></html>")
    return "\n".join(lignes)


def ecrire_rapport_recalage(chemin, nom_route, resultat, date_ortho=""):
    """Écrit le rapport HTML du recalage."""
    os.makedirs(os.path.dirname(os.path.abspath(chemin)), exist_ok=True)
    with open(chemin, "w", encoding="utf-8") as f:
        f.write(html_rapport_recalage(nom_route, resultat, date_ortho=date_ortho))
    return chemin


def _ecrire_couche_gpkg(couche, chemin_gpkg, nom_couche):
    from qgis.core import QgsCoordinateTransformContext, QgsVectorFileWriter
    from .compat import enum

    opts = QgsVectorFileWriter.SaveVectorOptions()
    opts.driverName = "GPKG"
    opts.layerName = nom_couche
    if os.path.exists(chemin_gpkg):
        opts.actionOnExistingFile = enum(QgsVectorFileWriter, "ActionOnExistingFile", "CreateOrOverwriteLayer")
    err, msg, _, _ = QgsVectorFileWriter.writeAsVectorFormatV3(couche, chemin_gpkg, QgsCoordinateTransformContext(), opts)
    if err != enum(QgsVectorFileWriter, "WriterError", "NoError"):
        raise RuntimeError(f"Erreur écriture GPKG ({nom_couche}) : {msg}")


def ecrire_gpkg_recale(chemin_gpkg, resultat, scr="EPSG:2154"):
    """Écrit ``axe_recale.gpkg`` à 3 couches : ``axe_recale``, ``points_recales``, ``points_non_recales``."""
    from qgis.core import (
        QgsCoordinateReferenceSystem, QgsCoordinateTransform, QgsFeature, QgsGeometry,
        QgsPointXY, QgsProject, QgsVectorLayer,
    )
    from .compat import champ_reel, champ_texte

    os.makedirs(os.path.dirname(os.path.abspath(chemin_gpkg)), exist_ok=True)
    if os.path.exists(chemin_gpkg):
        os.remove(chemin_gpkg)

    l93 = QgsCoordinateReferenceSystem("EPSG:2154")
    cible = QgsCoordinateReferenceSystem(scr)
    tr = QgsCoordinateTransform(l93, cible, QgsProject.instance()) if l93 != cible else None

    def _tr(g):
        if tr is not None:
            g.transform(tr)
        return g

    # 1) axe_recale (LineString)
    c_axe = QgsVectorLayer(f"LineString?crs={scr}", "axe_recale", "memory")
    c_axe.dataProvider().addAttributes([champ_texte("portion"), champ_reel("longueur")])
    c_axe.updateFields()
    feats_axe = []
    for i, portion in enumerate(resultat.portions, start=1):
        if len(portion) < 2:
            continue
        g = _tr(QgsGeometry.fromPolylineXY([QgsPointXY(x, y) for x, y in portion]))
        f = QgsFeature(c_axe.fields())
        f.setGeometry(g)
        f["portion"] = f"Portion {i}"
        f["longueur"] = round(g.length(), 2)
        feats_axe.append(f)
    c_axe.dataProvider().addFeatures(feats_axe)
    _ecrire_couche_gpkg(c_axe, chemin_gpkg, "axe_recale")

    # 2) points_recales (Point)
    c_ok = QgsVectorLayer(f"Point?crs={scr}", "points_recales", "memory")
    c_ok.dataProvider().addAttributes([
        champ_reel("abscisse"), champ_reel("decalage"), champ_texte("methode"), champ_reel("confiance"),
    ])
    c_ok.updateFields()
    feats_ok = []
    for r in resultat.profils:
        if r.fiable and r.x_recale is not None:
            f = QgsFeature(c_ok.fields())
            f.setGeometry(_tr(QgsGeometry.fromPointXY(QgsPointXY(r.x_recale, r.y_recale))))
            f["abscisse"] = round(r.abscisse, 1)
            f["decalage"] = round(r.decalage, 3)
            f["methode"] = r.methode
            f["confiance"] = round(r.confiance, 2)
            feats_ok.append(f)
    c_ok.dataProvider().addFeatures(feats_ok)
    _ecrire_couche_gpkg(c_ok, chemin_gpkg, "points_recales")

    # 3) points_non_recales (Point sur l'axe BD TOPO)
    c_ko = QgsVectorLayer(f"Point?crs={scr}", "points_non_recales", "memory")
    c_ko.dataProvider().addAttributes([champ_reel("abscisse"), champ_texte("raison")])
    c_ko.updateFields()
    feats_ko = []
    for r in resultat.profils:
        if not r.fiable:
            f = QgsFeature(c_ko.fields())
            f.setGeometry(_tr(QgsGeometry.fromPointXY(QgsPointXY(r.x_bd, r.y_bd))))
            f["abscisse"] = round(r.abscisse, 1)
            f["raison"] = r.raison
            feats_ko.append(f)
    c_ko.dataProvider().addFeatures(feats_ko)
    _ecrire_couche_gpkg(c_ko, chemin_gpkg, "points_non_recales")
    return chemin_gpkg


def ecrire_dxf_recale(exe_ogr2ogr, chemin_dxf, resultat, scr="EPSG:2154", temp=None,
                      lignes_bdtopo=None, inclure_douteux=True):
    """Écrit ``axe_recale.dxf`` (calques ``AXE_RECALE``, ``POINTS_RECALES``, optionnellement ``POINTS_NON_RECALES`` et ``AXE_BDTOPO``)."""
    os.makedirs(os.path.dirname(os.path.abspath(chemin_dxf)), exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp_auto:
        tmp = temp or tmp_auto
        gpkg_tmp = os.path.join(tmp, "recale_dxf.gpkg")
        ecrire_gpkg_recale(gpkg_tmp, resultat, scr=scr)
        parties = [
            "SELECT geom, 'AXE_RECALE' AS Layer FROM axe_recale",
            "SELECT geom, 'POINTS_RECALES' AS Layer FROM points_recales",
        ]
        if inclure_douteux:
            parties.append("SELECT geom, 'POINTS_NON_RECALES' AS Layer FROM points_non_recales")
        if lignes_bdtopo:
            from qgis.core import (
                QgsCoordinateReferenceSystem, QgsCoordinateTransform,
                QgsFeature, QgsGeometry, QgsPointXY, QgsProject, QgsVectorLayer,
            )
            l93 = QgsCoordinateReferenceSystem("EPSG:2154")
            cible = QgsCoordinateReferenceSystem(scr)
            tr = QgsCoordinateTransform(l93, cible, QgsProject.instance()) if l93 != cible else None
            c_bd = QgsVectorLayer(f"LineString?crs={scr}", "axe_bdtopo", "memory")
            feats_bd = []
            for pts_l in lignes_bdtopo:
                if len(pts_l) < 2:
                    continue
                g = QgsGeometry.fromPolylineXY([QgsPointXY(x, y) for x, y in pts_l])
                if tr is not None:
                    g.transform(tr)
                f = QgsFeature()
                f.setGeometry(g)
                feats_bd.append(f)
            c_bd.dataProvider().addFeatures(feats_bd)
            _ecrire_couche_gpkg(c_bd, gpkg_tmp, "axe_bdtopo")
            parties.append("SELECT geom, 'AXE_BDTOPO' AS Layer FROM axe_bdtopo")
        sql = " UNION ALL ".join(parties)
        if os.path.exists(chemin_dxf):
            os.remove(chemin_dxf)
        flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
        rep = subprocess.run(
            [exe_ogr2ogr, "-f", "DXF", chemin_dxf, gpkg_tmp, "-dialect", "SQLite", "-sql", sql],
            capture_output=True, text=True, creationflags=flags,
        )
        if rep.returncode != 0:
            raise RuntimeError(f"Échec ogr2ogr DXF : {rep.stderr or rep.stdout}")
    return chemin_dxf


def exporter_recalage(dossier, nom_route, resultat, scr="EPSG:2154", exe_ogr2ogr=None, date_ortho=""):
    """Écrit toutes les sorties du recalage (§16) dans ``dossier`` et retourne leurs chemins."""
    os.makedirs(dossier, exist_ok=True)
    sorties = {
        "csv": ecrire_csv_decalages(os.path.join(dossier, "decalages_axe.csv"), resultat),
        "kml": ecrire_kml_recale(os.path.join(dossier, "axe_recale.kml"), nom_route, resultat),
        "rapport": ecrire_rapport_recalage(
            os.path.join(dossier, "rapport_recalage.html"), nom_route, resultat, date_ortho=date_ortho
        ),
        "gpkg": ecrire_gpkg_recale(os.path.join(dossier, "axe_recale.gpkg"), resultat, scr=scr),
    }
    if exe_ogr2ogr:
        sorties["dxf"] = ecrire_dxf_recale(
            exe_ogr2ogr, os.path.join(dossier, "axe_recale.dxf"), resultat, scr=scr
        )
    return sorties
