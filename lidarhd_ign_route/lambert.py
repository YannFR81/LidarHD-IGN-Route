"""Lambert 93 (EPSG:2154) ↔ longitude / latitude (RGF93, assimilé au WGS84 pour la carte et le KML). Python pur, sans QGIS.

Formules de l'IGN (notes techniques ALG0001 à ALG0004), ellipsoïde GRS80. L'écart RGF93 / WGS84 (quelques cm)
est sans importance pour placer la route et les dalles sur une carte OpenStreetMap ou les photos IGN.
"""

import math

E = 0.0818191910428158          # première excentricité GRS80
N = 0.7256077650532670
C = 11754255.4261
XS, YS = 700000.0, 12655612.0499
LON0 = math.radians(3.0)


def _latitude_isometrique(phi):
    s = math.sin(phi)
    return math.log(math.tan(math.pi / 4 + phi / 2) * ((1 - E * s) / (1 + E * s)) ** (E / 2))


def vers_lambert93(lon, lat):
    """(x, y) en mètres depuis (longitude, latitude) en degrés."""
    r = C * math.exp(-N * _latitude_isometrique(math.radians(lat)))
    g = N * (math.radians(lon) - LON0)
    return XS + r * math.sin(g), YS - r * math.cos(g)


def depuis_lambert93(x, y):
    """(longitude, latitude) en degrés depuis (x, y) Lambert 93."""
    dx, dy = x - XS, y - YS
    r = math.hypot(dx, dy)
    g = math.atan2(dx, -dy)
    lon = LON0 + g / N
    l_iso = -math.log(r / C) / N
    phi = 2 * math.atan(math.exp(l_iso)) - math.pi / 2
    for _ in range(20):
        s = math.sin(phi)
        nouveau = 2 * math.atan(((1 + E * s) / (1 - E * s)) ** (E / 2) * math.exp(l_iso)) - math.pi / 2
        if abs(nouveau - phi) < 1e-12:
            phi = nouveau
            break
        phi = nouveau
    return math.degrees(lon), math.degrees(phi)


def ligne_vers_gps(ligne):
    """[(x, y)] Lambert 93 → [[lat, lon]] (ordre attendu par Leaflet), arrondi au cm près environ."""
    res = []
    for x, y in ligne:
        lon, lat = depuis_lambert93(x, y)
        res.append([round(lat, 7), round(lon, 7)])
    return res
