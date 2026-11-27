"""Couche « grille des dalles » : un carré de 1 km par dalle LiDAR HD, vert si présente dans le dossier local,
rouge si à télécharger (lien dans la table attributaire). Fil principal uniquement."""

import glob
import os
import re

from qgis.core import (
    QgsCategorizedSymbolRenderer, QgsFeature, QgsField, QgsFillSymbol, QgsGeometry, QgsPalLayerSettings,
    QgsProject, QgsRectangle, QgsRendererCategory, QgsTextFormat, QgsVectorLayer, QgsVectorLayerSimpleLabeling,
)
from qgis.PyQt.QtCore import QVariant
from qgis.PyQt.QtGui import QColor

from .dalles import emprise_dalle, fichier_local

PROPRIETE = "lidarhd_ign_route/dalles"
LOCALE, A_TELECHARGER = "disponible", "à télécharger"


def dalles_locales(dossier):
    """{'0619-6291': chemin} des nuages LHD_FXX_XXXX_YYYY_PTS_*.laz présents dans le dossier (sous-dossiers compris)."""
    res = {}
    if dossier and os.path.isdir(dossier):
        for chemin in glob.glob(os.path.join(dossier, "**", "LHD_FXX_*_*_PTS_*.laz"), recursive=True):
            m = re.match(r"LHD_FXX_(\d{4})_(\d{4})_PTS_", os.path.basename(chemin))
            if m:
                res.setdefault("%s-%s" % m.groups(), chemin)
    return res


def construire(dalles_wfs, dossier, nom="Dalles LiDAR HD"):
    """Couche mémoire (Lambert 93) : dalles du WFS (avec URL) + dalles locales hors WFS."""
    locales = dalles_locales(dossier)
    lignes = {}
    for d in dalles_wfs:
        c = d["coordonnees_nw"]
        lignes[c] = {"dalle": c, "url": d.get("url_npl") or "", "vol": (d.get("date_debut_acquisition") or "").rstrip("Z"),
                     "classement": d.get("procede_classement") or ""}
    for c in locales:
        lignes.setdefault(c, {"dalle": c, "url": "", "vol": "", "classement": ""})

    couche = QgsVectorLayer("Polygon?crs=EPSG:2154", nom, "memory")
    couche.setCustomProperty(PROPRIETE, True)
    fournisseur = couche.dataProvider()
    fournisseur.addAttributes([QgsField(n, QVariant.String) for n in ("dalle", "statut", "fichier", "url", "vol", "classement")])
    couche.updateFields()
    entites = []
    for c, l in sorted(lignes.items()):
        f = QgsFeature(couche.fields())
        f.setGeometry(QgsGeometry.fromRect(QgsRectangle(*emprise_dalle(c))))
        chemin = locales.get(c) or fichier_local(dossier, c)
        f.setAttributes([c, LOCALE if chemin else A_TELECHARGER, chemin or "", l["url"], l["vol"], l["classement"]])
        entites.append(f)
    fournisseur.addFeatures(entites)

    def symbole(remplissage, contour):
        return QgsFillSymbol.createSimple({"color": remplissage, "outline_color": contour, "outline_width": "0.5"})
    couche.setRenderer(QgsCategorizedSymbolRenderer("statut", [
        QgsRendererCategory(LOCALE, symbole("40,170,70,70", "20,120,40,255"), "Disponible dans le dossier"),
        QgsRendererCategory(A_TELECHARGER, symbole("220,40,40,45", "190,20,20,255"), "À télécharger"),
    ]))
    etiquette = QgsPalLayerSettings()
    etiquette.fieldName = "dalle"
    fmt = QgsTextFormat()
    fmt.setSize(8)
    fmt.setColor(QColor(40, 40, 40))
    etiquette.setFormat(fmt)
    etiquette.scaleVisibility = True      # étiquettes seulement quand on est assez près (lisibles)
    etiquette.minimumScale = 60000
    couche.setLabeling(QgsVectorLayerSimpleLabeling(etiquette))
    couche.setLabelsEnabled(True)
    return couche, sum(1 for f in entites if f["statut"] == LOCALE), sum(1 for f in entites if f["statut"] == A_TELECHARGER)


def afficher(couche):
    """Remplace l'éventuelle grille précédente ; la nouvelle est placée en haut des couches."""
    projet = QgsProject.instance()
    for c in list(projet.mapLayers().values()):
        if c.customProperty(PROPRIETE):
            projet.removeMapLayer(c)
    projet.addMapLayer(couche, False)
    projet.layerTreeRoot().insertLayer(0, couche)
    return couche
