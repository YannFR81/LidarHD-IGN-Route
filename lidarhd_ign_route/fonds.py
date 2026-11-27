"""Fonds de carte pour se repérer (cliquer le tronçon, contrôler le résultat).

Couches WMTS de la Géoplateforme IGN et OpenStreetMap, vérifiées le 2026-11-28 (GetCapabilities) :
- service public  https://data.geopf.fr/wmts : PLANIGNV2 (PM_0_19), ORTHOIMAGERY.ORTHOPHOTOS (PM_0_19) ;
- SCAN 25 : https://data.geopf.fr/private/wmts avec la clé publique « ign_scan_ws » publiée par l'IGN pour ses
  cartes scannées (GEOGRAPHICALGRIDSYSTEMS.MAPS.SCAN25TOUR, PM_6_16 ; « Cartes IGN » MAPS, PM_0_18).
"""

from urllib.parse import quote

WMTS_PUBLIC = "https://data.geopf.fr/wmts?SERVICE=WMTS&REQUEST=GetCapabilities"
WMTS_SCAN = "https://data.geopf.fr/private/wmts?apikey=ign_scan_ws&SERVICE=WMTS&REQUEST=GetCapabilities"


def _wmts(couche, format_, matrice, url):
    return ("contextualWMSLegend=0&crs=EPSG:3857&dpiMode=7&format=%s&layers=%s&styles=normal&tileMatrixSet=%s"
            "&url=%s" % (format_, couche, matrice, quote(url, safe=":/")))


# clé → (nom affiché, URI de source, fournisseur QGIS)
FONDS = {
    "plan": ("Plan IGN", _wmts("GEOGRAPHICALGRIDSYSTEMS.PLANIGNV2", "image/png", "PM_0_19", WMTS_PUBLIC), "wms"),
    "scan25": ("Carte TOPO 25 (SCAN 25)", _wmts("GEOGRAPHICALGRIDSYSTEMS.MAPS.SCAN25TOUR", "image/jpeg", "PM_6_16",
                                                 WMTS_SCAN), "wms"),
    "ortho": ("Photographies aériennes IGN", _wmts("ORTHOIMAGERY.ORTHOPHOTOS", "image/jpeg", "PM_0_19", WMTS_PUBLIC),
              "wms"),
    "osm": ("OpenStreetMap", "type=xyz&url=%s&zmax=19&zmin=0"
            % quote("https://tile.openstreetmap.org/{z}/{x}/{y}.png", safe=":/{}"), "wms"),
}


def ajouter_fond(cle, projet=None):
    """Ajoute le fond tout en bas de la liste des couches (sans doublon) ; renvoie la couche ou None."""
    from qgis.core import QgsProject, QgsRasterLayer
    projet = projet or QgsProject.instance()
    nom, uri, fournisseur = FONDS[cle]
    for couche in projet.mapLayers().values():
        if couche.name() == nom:
            return couche
    couche = QgsRasterLayer(uri, nom, fournisseur)
    if not couche.isValid():
        return None
    projet.addMapLayer(couche, False)
    racine = projet.layerTreeRoot()
    racine.insertLayer(len(racine.children()), couche)
    return couche
