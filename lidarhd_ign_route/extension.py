"""Point d'entrée QGIS : menu Extensions et bouton de barre d'outils."""

import os

from qgis.PyQt.QtGui import QIcon
try:
    from qgis.PyQt.QtGui import QAction        # Qt6 (QGIS 4)
except ImportError:
    from qgis.PyQt.QtWidgets import QAction    # Qt5 (QGIS 3)

NOM = "LiDAR HD IGN Route"


class ExtensionLidarRoute:
    def __init__(self, iface):
        self.iface = iface
        self.action = None
        self.fenetre = None

    def initGui(self):
        icone = QIcon(os.path.join(os.path.dirname(__file__), "icone.svg"))
        self.action = QAction(icone, NOM + "…", self.iface.mainWindow())
        self.action.setToolTip("Nuage de sol LiDAR HD, MNT et courbes autour d’une route")
        self.action.triggered.connect(self.ouvrir)
        self.iface.addPluginToMenu(NOM, self.action)
        self.iface.addToolBarIcon(self.action)

    def unload(self):
        if self.action:
            self.iface.removePluginMenu(NOM, self.action)
            self.iface.removeToolBarIcon(self.action)
        if self.fenetre:
            self.fenetre.close()
            self.fenetre.deleteLater()
        self.action = self.fenetre = None

    def ouvrir(self):
        if self.fenetre is None:
            from .fenetre import FenetreLidarRoute
            self.fenetre = FenetreLidarRoute(self.iface)
        self.fenetre.show()
        self.fenetre.raise_()
        self.fenetre.activateWindow()
