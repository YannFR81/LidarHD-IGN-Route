"""Export KML (Google Earth) de l'axe d'un tronçon. Module sans dépendance à QGIS (Python pur).

Partagé par l'extension QGIS (bouton « Exporter seulement l'axe en KML », axe.kml à chaque extraction) et le
programme de téléchargement (« Exporter le tronçon en KML »). Entrées en Lambert 93 ; le KML est en
longitude / latitude (WGS84), comme l'exige le format.
"""

import os
from xml.sax.saxutils import escape

from .dalles import emprise_dalle
from .lambert import depuis_lambert93

# couleurs KML : aabbggrr
STYLES = {
    "axe": '<LineStyle><color>ff1e1edc</color><width>3</width></LineStyle>',
    "corridor": '<LineStyle><color>ff0078c8</color><width>1.5</width></LineStyle>'
                '<PolyStyle><color>4000c8ff</color></PolyStyle>',
    "point": '<IconStyle><scale>1.1</scale><Icon><href>http://maps.google.com/mapfiles/kml/paddle/ylw-circle.png'
             '</href></Icon></IconStyle><LabelStyle><scale>0.9</scale></LabelStyle>',
    "dalle_presente": '<LineStyle><color>ff2a8a2e</color><width>1</width></LineStyle>'
                      '<PolyStyle><color>3346aa28</color></PolyStyle>',
    "dalle_a_telecharger": '<LineStyle><color>ff1e14be</color><width>1</width></LineStyle>'
                           '<PolyStyle><color>2d2828dc</color></PolyStyle>',
    "dalle_non_publiee": '<LineStyle><color>ff8f948d</color><width>1</width></LineStyle>'
                         '<PolyStyle><color>2d8f948d</color></PolyStyle>',
}
ETATS_DALLE = {"présente": "dalle_presente", "téléchargée": "dalle_presente", "à télécharger": "dalle_a_telecharger",
               "non publiée": "dalle_non_publiee"}


def _coords(points):
    """« lon,lat,0 lon,lat,0 … » depuis des (x, y) Lambert 93."""
    res = []
    for x, y in points:
        lon, lat = depuis_lambert93(x, y)
        res.append("%.7f,%.7f,0" % (lon, lat))
    return " ".join(res)


def _anneau(anneau):
    pts = list(anneau)
    if pts and pts[0] != pts[-1]:
        pts.append(pts[0])
    return "<LinearRing><coordinates>%s</coordinates></LinearRing>" % _coords(pts)


def _polygone(anneaux):
    ext, trous = anneaux[0], anneaux[1:]
    xml = "<Polygon><tessellate>1</tessellate><outerBoundaryIs>%s</outerBoundaryIs>" % _anneau(ext)
    xml += "".join("<innerBoundaryIs>%s</innerBoundaryIs>" % _anneau(t) for t in trous)
    return xml + "</Polygon>"


def document(nom, lignes, points=(), polygones=(), dalles=(), description=""):
    """Texte KML.

    - ``lignes`` : [[(x, y), …], …] axe en Lambert 93 ;
    - ``points`` : [(x, y, texte), …] points DÉBUT / FIN ;
    - ``polygones`` : [[anneau extérieur, trou, …], …] corridor (anneaux [(x, y), …]) ;
    - ``dalles`` : [(nom « 0619-6292 », état), …] carrés de 1 km colorés selon l'état.
    """
    e = escape
    morceaux = ['<?xml version="1.0" encoding="UTF-8"?>',
                '<kml xmlns="http://www.opengis.net/kml/2.2"><Document>',
                "<name>%s</name>" % e(nom)]
    if description:
        morceaux.append("<description>%s</description>" % e(description))
    morceaux += ['<Style id="%s">%s</Style>' % (k, v) for k, v in STYLES.items()]
    if dalles:
        morceaux.append("<Folder><name>Dalles LiDAR HD</name><open>0</open>")
        for nom_dalle, etat in dalles:
            x0, y0, x1, y1 = emprise_dalle(nom_dalle)
            morceaux.append("<Placemark><name>%s</name><description>%s</description><styleUrl>#%s</styleUrl>%s"
                            "</Placemark>" % (e(nom_dalle), e(etat), ETATS_DALLE.get(etat, "dalle_non_publiee"),
                                              _polygone([[(x0, y0), (x1, y0), (x1, y1), (x0, y1)]])))
        morceaux.append("</Folder>")
    for anneaux in polygones:
        if anneaux and len(anneaux[0]) >= 3:
            morceaux.append("<Placemark><name>Corridor</name><styleUrl>#corridor</styleUrl>%s</Placemark>"
                            % _polygone(anneaux))
    for i, ligne in enumerate(lignes):
        if len(ligne) >= 2:
            morceaux.append("<Placemark><name>Axe%s</name><styleUrl>#axe</styleUrl><LineString><tessellate>1"
                            "</tessellate><coordinates>%s</coordinates></LineString></Placemark>"
                            % (" %d" % (i + 1) if len(lignes) > 1 else "", _coords(ligne)))
    for x, y, texte in points:
        morceaux.append("<Placemark><name>%s</name><styleUrl>#point</styleUrl><Point><coordinates>%s</coordinates>"
                        "</Point></Placemark>" % (e(texte), _coords([(x, y)])))
    morceaux.append("</Document></kml>")
    return "\n".join(morceaux) + "\n"


def ecrire(chemin, nom, lignes, points=(), polygones=(), dalles=(), description=""):
    os.makedirs(os.path.dirname(os.path.abspath(chemin)), exist_ok=True)
    with open(chemin, "w", encoding="utf-8") as f:
        f.write(document(nom, lignes, points, polygones, dalles, description))
    return chemin
