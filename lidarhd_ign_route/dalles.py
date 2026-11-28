"""Dalles LiDAR HD et pipelines PDAL. Module sans dépendance à QGIS.

Une dalle couvre 1 km × 1 km ; ``coordonnees_nw`` = « XXXX-YYYY » en km = coin nord-ouest (Lambert 93).
"""

import glob
import json
import os
import re

TAILLE = 1000.0


def emprise_dalle(coordonnees_nw):
    """(xmin, ymin, xmax, ymax) en mètres depuis « 0619-6292 »."""
    m = re.match(r"^\s*(\d+)\s*-\s*(\d+)\s*$", coordonnees_nw or "")
    if not m:
        raise ValueError("coordonnées de dalle illisibles : %r" % coordonnees_nw)
    x0, y1 = int(m.group(1)) * TAILLE, int(m.group(2)) * TAILLE
    return (x0, y1 - TAILLE, x0 + TAILLE, y1)


MOTIFS = {"nuage": "LHD_FXX_%s_%s_PTS_*.laz", "mnt": "LHD_FXX_%s_%s_MNT_*.tif"}
URLS = {"nuage": "url_npl", "mnt": "url_mnt"}


def fichier_local(dossier, coordonnees_nw, sorte="nuage"):
    """Chemin d'une dalle déjà téléchargée dans le dossier (ou ses sous-dossiers), sinon None."""
    if not dossier or not os.path.isdir(dossier):
        return None
    x, y = coordonnees_nw.split("-")
    motif = MOTIFS[sorte] % (x.strip(), y.strip())
    trouves = sorted(glob.glob(os.path.join(dossier, "**", motif), recursive=True))
    return trouves[0] if trouves else None


def dalles_locales(dossier):
    """{'0619-6291': chemin} des nuages LHD_FXX_XXXX_YYYY_PTS_*.laz présents dans le dossier (sous-dossiers compris)."""
    res = {}
    if dossier and os.path.isdir(dossier):
        for chemin in sorted(glob.glob(os.path.join(dossier, "**", "LHD_FXX_*_*_PTS_*.laz"), recursive=True)):
            m = re.match(r"LHD_FXX_(\d{4})_(\d{4})_PTS_", os.path.basename(chemin))
            if m:
                res.setdefault("%s-%s" % m.groups(), chemin)
    return res


def repartir(dalles, dossier, sorte="nuage"):
    """(présentes [(dalle, chemin)], manquantes [dalle]) — l'extension ne télécharge rien."""
    presentes, manquantes = [], []
    for d in dalles:
        chemin = fichier_local(dossier, d["coordonnees_nw"], sorte)
        if chemin:
            presentes.append((d, chemin))
        else:
            manquantes.append(d)
    return presentes, manquantes


def ecrire_liens(manquantes, chemin, sorte="nuage"):
    """Fichier texte des liens de téléchargement (une URL par ligne, comme celui de cartes.gouv.fr)."""
    urls = [d[URLS[sorte]] for d in manquantes if d.get(URLS[sorte])]
    with open(chemin, "w", encoding="utf-8") as f:
        f.write("\n".join(urls) + ("\n" if urls else ""))
    return urls


def expression_classes(classes):
    return " || ".join("Classification == %d" % int(c) for c in sorted(classes))


def pipeline_dalle(source, polygone_wkt, classes, sortie, scr_sortie="EPSG:2154", threads=4):
    """Pipeline PDAL : lecture COPC limitée au polygone (seuls les blocs utiles sont lus), tri par classe,
    reprojection éventuelle, écriture LAZ 1.4."""
    etapes = [
        {"type": "readers.copc", "filename": source, "polygon": polygone_wkt, "threads": threads},
        {"type": "filters.expression", "expression": expression_classes(classes)},
    ]
    if scr_sortie != "EPSG:2154":
        etapes.append({"type": "filters.reprojection", "in_srs": "EPSG:2154", "out_srs": scr_sortie})
    etapes.append({"type": "writers.las", "filename": sortie, "compression": True, "minor_version": 4,
                   "dataformat_id": 6, "a_srs": scr_sortie, "forward": "all"})
    return {"pipeline": etapes}


def pipeline_fusion(fichiers, sortie, scr_sortie):
    """Fusion des morceaux par dalle en un seul LAZ (en flux, sans tout charger en mémoire)."""
    etapes = [{"type": "readers.las", "filename": f} for f in fichiers]
    etapes.append({"type": "filters.merge"})
    etapes.append({"type": "writers.las", "filename": sortie, "compression": True, "minor_version": 4,
                   "dataformat_id": 6, "a_srs": scr_sortie, "forward": "all"})
    return {"pipeline": etapes}


def ecrire_json(pipeline, chemin):
    with open(chemin, "w", encoding="utf-8") as f:
        json.dump(pipeline, f, indent=1, ensure_ascii=False)
    return chemin


def pipeline_decoupe(nuage, motif_sortie, max_points, scr):
    """Découpe SANS éclaircir en fichiers voisins d'au plus max_points (filters.chipper) ;
    « # » du motif de sortie = numéro du fichier (writers.las)."""
    return {"pipeline": [
        {"type": "readers.las", "filename": nuage},
        {"type": "filters.chipper", "capacity": int(max_points)},
        {"type": "writers.las", "filename": motif_sortie, "compression": True, "minor_version": 4,
         "dataformat_id": 6, "a_srs": scr, "forward": "all"},
    ]}


def eclaircir_plus_bas(x, y, z, pas):
    """Indices des points à garder : le plus bas de chaque maille carrée de « pas » m (numpy)."""
    import numpy as np
    ix = np.floor(np.asarray(x) / pas).astype(np.int64)
    iy = np.floor(np.asarray(y) / pas).astype(np.int64)
    ordre = np.lexsort((np.asarray(z), iy, ix))           # par maille, puis z croissant
    ix_o, iy_o = ix[ordre], iy[ordre]
    premier = np.ones(len(ordre), dtype=bool)
    premier[1:] = (ix_o[1:] != ix_o[:-1]) | (iy_o[1:] != iy_o[:-1])
    return np.sort(ordre[premier])
