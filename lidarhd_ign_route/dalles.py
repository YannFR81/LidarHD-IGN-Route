"""Dalles LiDAR HD et pipelines PDAL. Module sans dépendance à QGIS.

Une dalle couvre 1 km × 1 km ; ``coordonnees_nw`` = « XXXX-YYYY » en km = coin nord-ouest (Lambert 93).
"""

import glob
import json
import math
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


# Seules les dalles nuage servent (option MNT IGN retirée le 2026-11-29).
def nom_dalle(i, j):
    """« 0619-6292 » depuis les indices kilométriques du coin nord-ouest."""
    return "%04d-%04d" % (i, j)


def _dist_point_segment(p, a, b):
    ax, ay = a
    dx, dy = b[0] - ax, b[1] - ay
    l2 = dx * dx + dy * dy
    t = 0.0 if l2 == 0 else max(0.0, min(1.0, ((p[0] - ax) * dx + (p[1] - ay) * dy) / l2))
    return math.hypot(p[0] - ax - t * dx, p[1] - ay - t * dy)


def _segment_coupe_rectangle(a, b, r):
    """Vrai si le segment [a, b] touche le rectangle r = (xmin, ymin, xmax, ymax) (Liang-Barsky)."""
    x0, y0, x1, y1 = r
    t0, t1 = 0.0, 1.0
    dx, dy = b[0] - a[0], b[1] - a[1]
    for pk, qk in ((-dx, a[0] - x0), (dx, x1 - a[0]), (-dy, a[1] - y0), (dy, y1 - a[1])):
        if pk == 0:
            if qk < 0:
                return False
        else:
            t = qk / pk
            if pk < 0:
                t0 = max(t0, t)
            else:
                t1 = min(t1, t)
            if t0 > t1:
                return False
    return True


def distance_segment_rectangle(a, b, r):
    """Distance minimale (m) entre le segment [a, b] et le rectangle r (0 s'ils se touchent)."""
    if _segment_coupe_rectangle(a, b, r):
        return 0.0
    x0, y0, x1, y1 = r
    coins = ((x0, y0), (x1, y0), (x1, y1), (x0, y1))
    cotes = list(zip(coins, coins[1:] + coins[:1]))
    return min([_dist_point_segment(c, a, b) for c in coins] +
               [_dist_point_segment(q, c, d) for q in (a, b) for c, d in cotes])


def dalles_proches(lignes, distance):
    """Noms des dalles de 1 km dont le carré est à au plus ``distance`` m d'une des lignes (Lambert 93).

    Calcul exact (pas d'approximation du tampon) : c'est un sur-ensemble des dalles que l'extension QGIS
    retiendra pour un corridor de même largeur, donc aucune ne manquera au découpage.
    """
    noms = set()
    for ligne in lignes:
        for a, b in zip(ligne, ligne[1:]):
            i0 = int(math.floor((min(a[0], b[0]) - distance) / TAILLE))
            i1 = int(math.floor((max(a[0], b[0]) + distance) / TAILLE))
            j0 = int(math.floor((min(a[1], b[1]) - distance) / TAILLE))
            j1 = int(math.floor((max(a[1], b[1]) + distance) / TAILLE))
            # une case de plus de chaque côté : une ligne posée sur une limite touche aussi la dalle voisine
            for i in range(i0 - 1, i1 + 2):
                for j in range(j0 - 1, j1 + 2):
                    nom = nom_dalle(i, j + 1)        # coin nord-ouest : ordonnée du haut du carré
                    if nom in noms:
                        continue
                    r = (i * TAILLE, j * TAILLE, (i + 1) * TAILLE, (j + 1) * TAILLE)
                    if distance_segment_rectangle(a, b, r) <= distance:
                        noms.add(nom)
    return noms


def blocs(noms, cote=5):
    """Regroupe des noms de dalles en emprises de ``cote`` km (Lambert 93) pour interroger le WFS par morceaux."""
    groupes = {}
    for nom in noms:
        x0, y0, _x1, _y1 = emprise_dalle(nom)
        groupes.setdefault((int(x0 // (cote * TAILLE)), int(y0 // (cote * TAILLE))), set()).add(nom)
    res = []
    for (bi, bj), membres in sorted(groupes.items()):
        emp = [emprise_dalle(n) for n in membres]
        # emprise resserrée d'1 m : le WFS (intersects) ne renvoie pas les dalles voisines qui touchent le bord
        res.append(((min(e[0] for e in emp) + 1, min(e[1] for e in emp) + 1,
                     max(e[2] for e in emp) - 1, max(e[3] for e in emp) - 1), membres))
    return res


MOTIF = "LHD_FXX_%s_%s_PTS_*.laz"
URL = "url_npl"


def fichier_local(dossier, coordonnees_nw):
    """Chemin d'une dalle nuage déjà téléchargée dans le dossier (ou ses sous-dossiers), sinon None."""
    if not dossier or not os.path.isdir(dossier):
        return None
    x, y = coordonnees_nw.split("-")
    motif = MOTIF % (x.strip(), y.strip())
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


def repartir(dalles, dossier):
    """(présentes [(dalle, chemin)], manquantes [dalle]) — l'extension ne télécharge rien."""
    presentes, manquantes = [], []
    for d in dalles:
        chemin = fichier_local(dossier, d["coordonnees_nw"])
        if chemin:
            presentes.append((d, chemin))
        else:
            manquantes.append(d)
    return presentes, manquantes


def ecrire_liens(manquantes, chemin):
    """Fichier texte des liens de téléchargement (une URL par ligne, comme celui de cartes.gouv.fr)."""
    urls = [d[URL] for d in manquantes if d.get(URL)]
    with open(chemin, "w", encoding="utf-8") as f:
        f.write("\n".join(urls) + ("\n" if urls else ""))
    return urls


def expression_classes(classes):
    return " || ".join("Classification == %d" % int(c) for c in sorted(classes))


def _ecrivain(sortie, scr, where=None):
    e = {"type": "writers.las", "filename": sortie, "compression": True, "minor_version": 4,
         "dataformat_id": 6, "a_srs": scr, "forward": "all"}
    if where:
        e["where"] = where
    return e


def pipeline_dalle(source, polygone_wkt, classes, sortie, scr_sortie="EPSG:2154", threads=4,
                   classes_complet=None, sortie_complet=None):
    """Pipeline PDAL : lecture COPC limitée au polygone (seuls les blocs utiles sont lus), reprojection
    éventuelle, tri par classe, écriture LAZ 1.4.

    Avec ``classes_complet`` et ``sortie_complet`` : deux sorties depuis UNE SEULE lecture de la dalle
    (cahier §15). PDAL n'exécute qu'une feuille par pipeline : les deux écrivains sont donc ENCHAÎNÉS, chacun
    filtrant ses points par l'option « where » (un écrivain transmet tous les points à l'étape suivante).
    """
    etapes = [{"type": "readers.copc", "filename": source, "polygon": polygone_wkt, "threads": threads}]
    if scr_sortie != "EPSG:2154":
        etapes.append({"type": "filters.reprojection", "in_srs": "EPSG:2154", "out_srs": scr_sortie})
    if sortie_complet and classes_complet:
        etapes.append(_ecrivain(sortie_complet, scr_sortie, expression_classes(classes_complet)))
        etapes.append(_ecrivain(sortie, scr_sortie, expression_classes(classes)))
    else:
        etapes.append({"type": "filters.expression", "expression": expression_classes(classes)})
        etapes.append(_ecrivain(sortie, scr_sortie))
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


def lire_comptes_classes(info_json):
    """{classe: points} depuis la sortie JSON de « pdal info --stats --filters.stats.count=Classification »."""
    import json as _json
    d = _json.loads(info_json) if isinstance(info_json, str) else info_json
    for st in d.get("stats", {}).get("statistic", []):
        if st.get("name") == "Classification":
            res = {}
            for texte in st.get("counts", []):
                valeur, _sep, n = str(texte).partition("/")
                res[int(float(valeur))] = int(n)
            return res
    return {}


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
