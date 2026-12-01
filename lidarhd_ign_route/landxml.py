"""Export LandXML 1.2 (COVADIS), CSV, DXF et rapport HTML pour l'axe en plan (Phase 4, §17).

Module Python pur pour LandXML, CSV et HTML ; ``ecrire_dxf_axe_plan`` utilise ``qgis.core`` + ``ogr2ogr``.
Attention : dans LandXML, toutes les coordonnées sont écrites dans l'ordre ``Northing Easting`` (``Y X``).
"""

import csv
import html
import math
import os
import subprocess
import tempfile
from collections import Counter

from .axe_plan import evaluer_element
from .sorties_recalage import ATTRIBUTION_IGN, GENERATEUR


def _pt_yx(x, y):
    """Formate un point Lambert 93 dans l'ordre LandXML ``Northing Easting`` (``Y X``)."""
    return f"{y:.6f} {x:.6f}"


def _intersection_tangentes(x0, y0, th0, x1, y1, th1):
    """Point d'intersection (x, y) des deux tangentes ; repli sur le milieu si quasi parallèles."""
    dx0, dy0 = math.cos(th0), math.sin(th0)
    dx1, dy1 = math.cos(th1), math.sin(th1)
    det = dx0 * (-dy1) - dy0 * (-dx1)
    if abs(det) < 1e-6:
        return 0.5 * (x0 + x1), 0.5 * (y0 + y1)
    rx, ry = x1 - x0, y1 - y0
    t = (rx * (-dy1) - ry * (-dx1)) / det
    return x0 + t * dx0, y0 + t * dy0


def document_landxml(nom, resultat):
    """Génère le document LandXML 1.2 (``<Alignment>`` / ``<CoordGeom>``) pour COVADIS."""
    e = html.escape
    elems = resultat.elements
    longueur_totale = sum(el.longueur for el in elems)
    lignes = [
        '<?xml version="1.0" encoding="utf-8"?>',
        '<LandXML xmlns="http://www.landxml.org/schema/LandXML-1.2" version="1.2">',
        "  <Projects>",
        f'    <Project name="{e(nom)}" desc="Axe en plan fidèle — {e(ATTRIBUTE_SAFE if False else ATTRIBUTION_IGN)}"/>',
        "  </Projects>",
        "  <Units>",
        '    <Metric linearUnit="meter" areaUnit="squareMeter" volumeUnit="cubicMeter" '
        'temperatureUnit="celsius" angleUnit="decimal degrees"/>',
        "  </Units>",
        "  <Alignments>",
        f'    <Alignment name="{e(nom)}" length="{longueur_totale:.6f}" staStart="0.000000">',
        "      <CoordGeom>",
    ]

    for el in elems:
        s0 = el.abscisse_debut
        lg = el.longueur
        if el.type_elem == "droite":
            lignes.append(f'        <Line staStart="{s0:.6f}" length="{lg:.6f}">')
            lignes.append(f"          <Start>{_pt_yx(el.x_debut, el.y_debut)}</Start>")
            lignes.append(f"          <End>{_pt_yx(el.x_fin, el.y_fin)}</End>")
            lignes.append("        </Line>")
        elif el.type_elem == "arc" and el.rayon is not None:
            rot = "ccw" if el.k_debut > 0 else "cw"
            corde = math.hypot(el.x_fin - el.x_debut, el.y_fin - el.y_debut)
            delta_deg = math.degrees(lg / el.rayon)
            xpi, ypi = _intersection_tangentes(el.x_debut, el.y_debut, el.theta_debut, el.x_fin, el.y_fin, el.theta_fin)
            lignes.append(
                f'        <Curve rot="{rot}" chord="{corde:.6f}" delta="{delta_deg:.6f}" '
                f'length="{lg:.6f}" radius="{el.rayon:.6f}" staStart="{s0:.6f}" crvType="arc">'
            )
            lignes.append(f"          <Start>{_pt_yx(el.x_debut, el.y_debut)}</Start>")
            lignes.append(f"          <Center>{_pt_yx(el.x_centre, el.y_centre)}</Center>")
            lignes.append(f"          <End>{_pt_yx(el.x_fin, el.y_fin)}</End>")
            lignes.append(f"          <PI>{_pt_yx(xpi, ypi)}</PI>")
            lignes.append("        </Curve>")
        else:
            r_deb = "INF" if abs(el.k_debut) < 1e-6 else f"{1.0 / abs(el.k_debut):.6f}"
            r_fin = "INF" if abs(el.k_fin) < 1e-6 else f"{1.0 / abs(el.k_fin):.6f}"
            k_dom = el.k_fin if abs(el.k_fin) >= abs(el.k_debut) else el.k_debut
            rot = "ccw" if k_dom > 0 else "cw"
            xpi, ypi = _intersection_tangentes(el.x_debut, el.y_debut, el.theta_debut, el.x_fin, el.y_fin, el.theta_fin)
            lignes.append(
                f'        <Spiral staStart="{s0:.6f}" length="{lg:.6f}" '
                f'radiusStart="{r_deb}" radiusEnd="{r_fin}" rot="{rot}" spiType="clothoid">'
            )
            lignes.append(f"          <Start>{_pt_yx(el.x_debut, el.y_debut)}</Start>")
            lignes.append(f"          <End>{_pt_yx(el.x_fin, el.y_fin)}</End>")
            lignes.append(f"          <PI>{_pt_yx(xpi, ypi)}</PI>")
            lignes.append("        </Spiral>")

    lignes += [
        "      </CoordGeom>",
        "    </Alignment>",
        "  </Alignments>",
        "</LandXML>",
    ]
    return "\n".join(lignes) + "\n"


def ecrire_landxml(chemin, nom, resultat):
    """Écrit ``axe_plan.xml`` (LandXML 1.2)."""
    os.makedirs(os.path.dirname(os.path.abspath(chemin)), exist_ok=True)
    with open(chemin, "w", encoding="utf-8") as f:
        f.write(document_landxml(nom, resultat))
    return chemin


def ecrire_csv_elements(chemin, resultat):
    """Écrit ``elements_axe.csv`` (un élément par ligne, diagnostic ARP inclus)."""
    os.makedirs(os.path.dirname(os.path.abspath(chemin)), exist_ok=True)
    colonnes = [
        "num", "type", "abscisse_debut", "abscisse_fin", "longueur",
        "rayon", "param_A", "ecart_maxi", "nb_douteux", "devers_arp", "devers_mesure", "diagnostic", "details_arp",
    ]
    with open(chemin, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(colonnes)
        for i, el in enumerate(resultat.elements, start=1):
            w.writerow([
                i,
                el.type_elem,
                f"{el.abscisse_debut:.2f}",
                f"{el.abscisse_fin:.2f}",
                f"{el.longueur:.2f}",
                f"{el.rayon:.2f}" if el.rayon is not None else "",
                f"{el.param_a:.2f}" if el.param_a is not None else "",
                f"{el.ecart_maxi:.3f}",
                el.nb_douteux,
                f"{el.devers_arp:.2f}" if el.devers_arp is not None else "",
                f"{el.devers_mesure:.2f}" if el.devers_mesure is not None else "",
                el.diagnostic,
                el.details_arp,
            ])
    return chemin


def html_rapport_axe_plan(nom_route, resultat, params_arp=None):
    """Génère le rapport HTML de l'axe en plan et du diagnostic ARP."""
    e = html.escape
    elems = resultat.elements
    compteur = Counter(el.diagnostic for el in elems)
    cat_txt = f"{params_arp.categorie} (V85={params_arp.v85:.0f} km/h)" if params_arp else "R1"
    lignes = [
        "<!doctype html><html lang='fr'><head><meta charset='utf-8'>",
        f"<title>Axe en plan &amp; diagnostic ARP — {e(nom_route)}</title>",
        "<style>body{font-family:Segoe UI,Arial,sans-serif;margin:24px;max-width:1050px;color:#222}"
        "table{border-collapse:collapse;margin:8px 0 18px}td,th{border:1px solid #ccc;padding:4px 8px;text-align:left}"
        "th{background:#eef3ee}.alerte{color:#9a3c00}.ok{color:#2a8a2e}.note{color:#555;font-size:90%}</style></head><body>",
        f"<h1>Axe en plan fidèle &amp; diagnostic ARP — {e(nom_route)}</h1>",
        "<h2>Synthèse</h2><table>",
        f"<tr><th>Catégorie ARP contrôlée</th><td>{e(cat_txt)}</td></tr>",
        f"<tr><th>Nombre d’éléments</th><td>{len(elems)}</td></tr>",
        f"<tr><th>Écart maximal aux points fiables</th><td>{resultat.ecart_maxi:.3f} m</td></tr>",
        f"<tr><th>Écart moyen</th><td>{resultat.ecart_moyen:.3f} m</td></tr>",
        f"<tr><th>Points douteux (exclus du contrôle)</th><td>{len(resultat.points_douteux)}</td></tr>",
        f"<tr><th>Bilan ARP</th><td>Conformes : {compteur.get('conforme', 0)} | "
        f"Hors règle : {compteur.get('hors règle', 0)} | "
        f"Non contrôlés : {compteur.get('non contrôlé', 0)}</td></tr>",
        "</table>",
        "<h2>Éléments de l’axe</h2><table>",
        "<tr><th>#</th><th>Type</th><th>Abscisses (m)</th><th>Longueur (m)</th>"
        "<th>Rayon (m)</th><th>A (m)</th><th>Écart maxi (m)</th><th>Dévers ARP (%)</th><th>Dévers mesuré (%)</th><th>Diagnostic</th><th>Détails</th></tr>",
    ]
    for i, el in enumerate(elems, start=1):
        cls = "ok" if el.diagnostic == "conforme" else "alerte"
        r_txt = f"{el.rayon:.1f}" if el.rayon else "—"
        a_txt = f"{el.param_a:.1f}" if el.param_a else "—"
        d_txt = f"{el.devers_arp:.2f}" if el.devers_arp is not None else "—"
        dm_txt = f"{el.devers_mesure:.2f}" if el.devers_mesure is not None else "—"
        lignes.append(
            f"<tr><td>{i}</td><td>{e(el.type_elem)}</td>"
            f"<td>{el.abscisse_debut:.1f} – {el.abscisse_fin:.1f}</td>"
            f"<td>{el.longueur:.1f}</td>"
            f"<td>{r_txt}</td>"
            f"<td>{a_txt}</td>"
            f"<td>{el.ecart_maxi:.3f}</td>"
            f"<td>{d_txt}</td>"
            f"<td>{dm_txt}</td>"
            f"<td class='{cls}'>{e(el.diagnostic)}</td><td>{e(el.details_arp)}</td></tr>"
        )
    lignes.append("</table>")
    if resultat.points_douteux:
        lignes.append("<h2>Points douteux exclus du contrôle de tolérance</h2><table>")
        lignes.append("<tr><th>Point n°</th><th>Abscisse (m)</th><th>Écart local aux voisins (m)</th><th>Écart à l’axe (m)</th></tr>")
        for pt in resultat.points_douteux:
            lignes.append(
                f"<tr><td>{pt['index']}</td><td>{pt['abscisse']:.1f}</td>"
                f"<td class='alerte'>{pt['ecart_local']:.3f}</td><td>{pt['ecart_axe']:.3f}</td></tr>"
            )
        lignes.append("</table>")
    lignes.append(f"<p class='note'>{e(ATTRIBUTION_IGN)} — {e(GENERATEUR)}</p></body></html>")
    return "\n".join(lignes)


def ecrire_rapport_axe_plan(chemin, nom_route, resultat, params_arp=None):
    """Écrit ``rapport_axe_plan.html``."""
    os.makedirs(os.path.dirname(os.path.abspath(chemin)), exist_ok=True)
    with open(chemin, "w", encoding="utf-8") as f:
        f.write(html_rapport_axe_plan(nom_route, resultat, params_arp=params_arp))
    return chemin


def _echantillonner_elements_polyligne(resultat, pas_courbe=2.0):
    """Discrétise chaque élément (droite, arc, clothoïde) en polyligne fine pour DXF."""
    lignes = []
    for el in resultat.elements:
        if el.type_elem == "droite":
            lignes.append((el.type_elem, [(el.x_debut, el.y_debut), (el.x_fin, el.y_fin)]))
        else:
            n = max(4, int(math.ceil(el.longueur / pas_courbe)))
            pts = [
                evaluer_element(el.type_elem, el.x_debut, el.y_debut, el.theta_debut,
                                el.longueur, el.k_debut, el.k_fin, el.longueur * k / n)[:2]
                for k in range(n + 1)
            ]
            lignes.append((el.type_elem, pts))
    return lignes


def ecrire_dxf_axe_plan(exe_ogr2ogr, chemin_dxf, resultat, scr="EPSG:2154"):
    """Écrit ``axe_plan.dxf`` (calque ``AXE_PLAN``)."""
    from qgis.core import (
        QgsCoordinateReferenceSystem, QgsCoordinateTransform, QgsCoordinateTransformContext,
        QgsFeature, QgsGeometry, QgsPointXY, QgsProject, QgsVectorFileWriter, QgsVectorLayer,
    )
    from .compat import champ_texte

    os.makedirs(os.path.dirname(os.path.abspath(chemin_dxf)), exist_ok=True)
    l93 = QgsCoordinateReferenceSystem("EPSG:2154")
    cible = QgsCoordinateReferenceSystem(scr)
    tr = QgsCoordinateTransform(l93, cible, QgsProject.instance()) if l93 != cible else None

    with tempfile.TemporaryDirectory() as tmp:
        gpkg = os.path.join(tmp, "axe_plan_dxf.gpkg")
        couche = QgsVectorLayer(f"LineString?crs={scr}", "axe_plan", "memory")
        couche.dataProvider().addAttributes([champ_texte("type_elem")])
        couche.updateFields()
        feats = []
        for te, pts in _echantillonner_elements_polyligne(resultat):
            g = QgsGeometry.fromPolylineXY([QgsPointXY(x, y) for x, y in pts])
            if tr is not None:
                g.transform(tr)
            f = QgsFeature(couche.fields())
            f.setGeometry(g)
            f["type_elem"] = te
            feats.append(f)
        couche.dataProvider().addFeatures(feats)
        opts = QgsVectorFileWriter.SaveVectorOptions()
        opts.driverName, opts.layerName = "GPKG", "axe_plan"
        QgsVectorFileWriter.writeAsVectorFormatV3(couche, gpkg, QgsCoordinateTransformContext(), opts)

        sql = "SELECT geom, 'AXE_PLAN' AS Layer FROM axe_plan"
        if os.path.exists(chemin_dxf):
            os.remove(chemin_dxf)
        flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
        rep = subprocess.run(
            [exe_ogr2ogr, "-f", "DXF", chemin_dxf, gpkg, "-dialect", "SQLite", "-sql", sql],
            capture_output=True, text=True, creationflags=flags,
        )
        if rep.returncode != 0:
            raise RuntimeError(f"Échec ogr2ogr DXF axe_plan : {rep.stderr or rep.stdout}")
    return chemin_dxf
