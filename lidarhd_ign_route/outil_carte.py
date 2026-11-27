"""Outil de carte : cliquer le début puis la fin du tronçon."""

from qgis.core import QgsPointXY
from qgis.gui import QgsMapToolEmitPoint, QgsRubberBand
from qgis.PyQt.QtCore import Qt, pyqtSignal
from qgis.PyQt.QtGui import QColor

from .compat import enum


def _type_point():
    try:
        from qgis.core import Qgis
        return Qgis.GeometryType.Point
    except AttributeError:
        from qgis.core import QgsWkbTypes
        return QgsWkbTypes.PointGeometry


class OutilDeuxPoints(QgsMapToolEmitPoint):
    """Émet ``termine([QgsPointXY, QgsPointXY])`` après deux clics ; Échap émet ``annule``."""

    termine = pyqtSignal(list)
    annule = pyqtSignal()

    def __init__(self, canvas):
        super().__init__(canvas)
        self._type = _type_point()
        self.points = []
        self.marques = QgsRubberBand(canvas, self._type)
        self.marques.setColor(QColor(220, 30, 30))
        self.marques.setIconSize(12)
        self.canvasClicked.connect(self._clic)

    def activate(self):
        self.points = []
        self.nettoyer()
        super().activate()

    def _clic(self, point, bouton):
        self.points.append(QgsPointXY(point))
        self.marques.addPoint(QgsPointXY(point))
        if len(self.points) == 2:
            pts, self.points = list(self.points), []
            self.termine.emit(pts)

    def keyPressEvent(self, event):
        if event.key() == enum(Qt, "Key", "Key_Escape"):
            self.points = []
            self.annule.emit()

    def nettoyer(self):
        self.marques.reset(self._type)
