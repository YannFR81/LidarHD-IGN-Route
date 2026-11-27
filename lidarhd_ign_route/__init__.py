"""LiDAR HD IGN Route — extension QGIS (YannFR81)."""


def classFactory(iface):
    from .extension import ExtensionLidarRoute
    return ExtensionLidarRoute(iface)
