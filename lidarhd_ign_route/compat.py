"""Petits utilitaires de compatibilité QGIS 3 (Qt5) / QGIS 4 (Qt6)."""


def enum(cls, scope, name):
    """Valeur d'énumération, en notation à portée (Qt6, QGIS 4) ou à plat (anciennes liaisons)."""
    portee = getattr(cls, scope, None)
    if portee is not None and hasattr(portee, name):
        return getattr(portee, name)
    return getattr(cls, name)


def filtre_couches_lignes():
    """Filtre « couches lignes » pour QgsMapLayerComboBox."""
    try:
        from qgis.core import Qgis
        return Qgis.LayerFilter.LineLayer  # QGIS ≥ 3.34
    except AttributeError:
        from qgis.core import QgsMapLayerProxyModel
        return enum(QgsMapLayerProxyModel, "Filter", "LineLayer")


def champ_texte(nom):
    """QgsField texte : QMetaType (QGIS ≥ 3.38 / Qt6) sinon QVariant (QGIS 3.34, Qt5)."""
    from qgis.core import QgsField
    try:
        from qgis.PyQt.QtCore import QMetaType
        return QgsField(nom, QMetaType.Type.QString)
    except (TypeError, AttributeError):
        from qgis.PyQt.QtCore import QVariant
        return QgsField(nom, QVariant.String)


def champ_reel(nom):
    """QgsField réel : QMetaType (QGIS ≥ 3.38 / Qt6) sinon QVariant (QGIS 3.34, Qt5)."""
    from qgis.core import QgsField
    try:
        from qgis.PyQt.QtCore import QMetaType
        return QgsField(nom, QMetaType.Type.Double)
    except (TypeError, AttributeError):
        from qgis.PyQt.QtCore import QVariant
        return QgsField(nom, QVariant.Double)


def fetch_qgis(url):
    """Téléchargement par le réseau de QGIS (proxy et authentification de l'utilisateur)."""
    from qgis.core import QgsBlockingNetworkRequest
    from qgis.PyQt.QtCore import QUrl
    from qgis.PyQt.QtNetwork import QNetworkRequest

    req = QgsBlockingNetworkRequest()
    err = req.get(QNetworkRequest(QUrl(url)))
    if err != enum(QgsBlockingNetworkRequest, "ErrorCode", "NoError"):
        raise RuntimeError(req.errorMessage())
    return bytes(req.reply().content())
