"""Fonds de carte pour se repérer (cliquer le tronçon, contrôler le résultat).

Choix YannFR81 (2026-11-28) : OpenStreetMap et photographies aériennes IGN seulement.
- OpenStreetMap : tuiles XYZ https://tile.openstreetmap.org ;
- photographies aériennes : WMTS public Géoplateforme, ORTHOIMAGERY.ORTHOPHOTOS (PM_0_19), vérifié le 2026-11-28.
(Le SCAN 25 a été écarté : le GetCapabilities privé de l'IGN annonce une adresse GetTile sans la clé, et la
source XYZ de remplacement ne s'affichait pas dans QGIS.)
"""

from urllib.parse import quote

WMTS_PUBLIC = "https://data.geopf.fr/wmts?SERVICE=WMTS&REQUEST=GetCapabilities"

# clé → (nom affiché, URI de source, fournisseur QGIS)
FONDS = {
    "osm": ("OpenStreetMap", "type=xyz&url=%s&zmax=19&zmin=0"
            % quote("https://tile.openstreetmap.org/{z}/{x}/{y}.png", safe=":/{}"), "wms"),
    "ortho": ("Photographies aériennes IGN",
              "contextualWMSLegend=0&crs=EPSG:3857&dpiMode=7&format=image/jpeg&layers=ORTHOIMAGERY.ORTHOPHOTOS"
              "&styles=normal&tileMatrixSet=PM_0_19&url=%s" % quote(WMTS_PUBLIC, safe=":/"), "wms"),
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
