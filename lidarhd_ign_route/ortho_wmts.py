"""Lecture à la demande des tuiles WMTS d'orthophoto IGN en mémoire (sans écriture disque).

Couche nominale : ``HR.ORTHOIMAGERY.ORTHOPHOTOS.L93`` (Lambert 93, grille ``2154_10cm_6_20``,
niveau 20 = 0,20 m/px, tuiles 256 × 256 px = 51,2 m, origine haut-gauche ``(0 ; 12 000 000)``).
"""

from collections import OrderedDict
import io
import math
import numpy as np

from .geoplateforme import fetch_urllib

WMTS_URL = "https://data.geopf.fr/wmts"
COUCHE_L93 = "HR.ORTHOIMAGERY.ORTHOPHOTOS.L93"
GRILLE_L93 = "2154_10cm_6_20"
NIVEAU_L93 = 20
RES_L93 = 0.2
TAILLE_PX = 256
TAILLE_TUILE_L93 = RES_L93 * TAILLE_PX  # 51,2 m
X0_L93 = 0.0
Y0_L93 = 12_000_000.0


class ErreurWMTS(Exception):
    """Erreur réseau ou décodage lors de la lecture d'une tuile WMTS."""


def coord_vers_tuile(x, y):
    """Retourne ``(col, row)`` de la tuile Lambert 93 niveau 20 contenant ``(x, y)``."""
    col = int(math.floor((x - X0_L93) / TAILLE_TUILE_L93))
    row = int(math.floor((Y0_L93 - y) / TAILLE_TUILE_L93))
    return col, row


def coord_vers_pixel(x, y, col, row):
    """Retourne ``(i, j)`` (ligne, colonne dans ``0..255``) dans la tuile ``(col, row)``."""
    i = int(math.floor((Y0_L93 - y - row * TAILLE_TUILE_L93) / RES_L93))
    j = int(math.floor((x - X0_L93 - col * TAILLE_TUILE_L93) / RES_L93))
    return max(0, min(TAILLE_PX - 1, i)), max(0, min(TAILLE_PX - 1, j))


def url_tuile_l93(col, row):
    """Construit l'URL WMTS GetTile pour la couche ortho HR 20 cm en Lambert 93."""
    return (
        f"{WMTS_URL}?SERVICE=WMTS&REQUEST=GetTile&VERSION=1.0.0"
        f"&LAYER={COUCHE_L93}&STYLE=normal&FORMAT=image/jpeg"
        f"&TILEMATRIXSET={GRILLE_L93}&TILEMATRIX={NIVEAU_L93}"
        f"&TILECOL={col}&TILEROW={row}"
    )


def _decode_jpeg_defaut(data):
    """Décode des octets JPEG en tableau ``(H, W, 3)`` float32 via Qt (QGIS) ou Pillow."""
    try:
        from qgis.PyQt.QtGui import QImage  # type: ignore
    except ImportError:
        QImage = None

    if QImage is not None:
        im = QImage.fromData(data)
        if im.isNull():
            raise ErreurWMTS("image JPEG invalide ou vide")
        fmt_rgb = QImage.Format.Format_RGB888 if hasattr(QImage, "Format") else QImage.Format_RGB888
        im = im.convertToFormat(fmt_rgb)
        ptr = im.constBits()
        ptr.setsize(im.sizeInBytes())
        arr = np.frombuffer(ptr, np.uint8).reshape(im.height(), im.bytesPerLine())
        rgb = arr[:, : im.width() * 3].reshape(im.height(), im.width(), 3)
        return rgb.astype(np.float32, copy=True)

    try:
        from PIL import Image  # type: ignore

        with Image.open(io.BytesIO(data)) as im:
            return np.asarray(im.convert("RGB"), dtype=np.float32)
    except ImportError as exc:
        raise RuntimeError("Aucun décodeur JPEG disponible (ni Qt/QGIS ni Pillow)") from exc


class LecteurOrthoWMTS:
    """Lecteur de tuiles WMTS en mémoire avec cache LRU borné (zéro écriture disque)."""

    def __init__(self, fetch=fetch_urllib, decode=None, max_tuiles=200):
        self.fetch = fetch
        self.decode = decode or _decode_jpeg_defaut
        self.max_tuiles = max(1, int(max_tuiles))
        self._cache = OrderedDict()
        self.nb_requetes = 0

    def tuile(self, col, row):
        """Retourne le tableau RGB ``(256, 256, 3)`` float32 de la tuile ``(col, row)``."""
        cle = (int(col), int(row))
        if cle in self._cache:
            self._cache.move_to_end(cle)
            return self._cache[cle]

        url = url_tuile_l93(*cle)
        try:
            brut = self.fetch(url)
            rgb = self.decode(brut)
        except ErreurWMTS:
            raise
        except Exception as exc:
            raise ErreurWMTS(f"Échec lecture tuile {cle} : {exc}") from exc

        self.nb_requetes += 1
        self._cache[cle] = rgb
        if len(self._cache) > self.max_tuiles:
            self._cache.popitem(last=False)
        return rgb

    def echantillonner_grille(self, xs, ys):
        """Échantillonne le RGB aux coordonnées Lambert 93 ``xs, ys`` (tableaux de même forme).

        Retourne un tableau ``(*xs.shape, 3)`` float32 (NaN si une tuile est inaccessible).
        """
        xs = np.asarray(xs, dtype=np.float64)
        ys = np.asarray(ys, dtype=np.float64)
        cols = np.floor((xs - X0_L93) / TAILLE_TUILE_L93).astype(np.int64)
        rows = np.floor((Y0_L93 - ys) / TAILLE_TUILE_L93).astype(np.int64)
        ii = np.clip(np.floor((Y0_L93 - ys - rows * TAILLE_TUILE_L93) / RES_L93).astype(np.int64), 0, TAILLE_PX - 1)
        jj = np.clip(np.floor((xs - X0_L93 - cols * TAILLE_TUILE_L93) / RES_L93).astype(np.int64), 0, TAILLE_PX - 1)

        out = np.full(xs.shape + (3,), np.nan, dtype=np.float32)
        paires = np.unique(np.stack([cols.ravel(), rows.ravel()], axis=1), axis=0)
        for col, row in paires:
            masque = (cols == col) & (rows == row)
            try:
                t = self.tuile(int(col), int(row))
                out[masque] = t[ii[masque], jj[masque]]
            except ErreurWMTS:
                pass
        return out
