"""Moteur d'extraction : axe → corridor → dalles locales → nuage de sol → MNT → courbes → rapport.

La partie lourde tourne dans une QgsTask (fil secondaire) ; les outils externes (pdal, pdal_wrench, GDAL)
sont lancés en sous-processus, ce qui permet l'annulation. Aucune couche du projet n'est touchée hors du fil
principal : la lecture de la couche d'axe et des clics se fait avant (preparer_entrees), l'ajout des
résultats après (ajouter_au_projet).
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import traceback

from qgis.core import (
    Qgis, QgsApplication, QgsCoordinateReferenceSystem, QgsCoordinateTransform, QgsCoordinateTransformContext,
    QgsFeature, QgsGeometry, QgsPointXY, QgsProject, QgsRectangle, QgsTask, QgsVectorFileWriter, QgsVectorLayer,
)

from . import axe as A
from .axe import coords_geojson as _coords, construire_axe, points_extraction  # noqa: F401 (_coords : fenetre)
from .compat import enum, fetch_qgis
from .dalles import (
    eclaircir_plus_bas, ecrire_json, ecrire_liens, emprise_dalle, lire_comptes_classes, pipeline_dalle,
    pipeline_decoupe, pipeline_fusion, repartir,
)
from .parametres import CLASSES, CLASSES_SOL
from .geoplateforme import ErreurGeoplateforme, Geoplateforme
from .rapport import html_rapport, nom_dossier

L93 = "EPSG:2154"


class ErreurMoteur(Exception):
    pass


class Annulation(Exception):
    pass


# ----------------------------------------------------------------------------------------------- outils
def outils():
    """Chemins des exécutables de l'installation QGIS (OSGeo4W) : pdal, pdal_wrench, GDAL."""
    prefixe = QgsApplication.prefixPath()                       # …/OSGeo4W/apps/qgis-ltr
    racine = os.path.normpath(os.path.join(prefixe, "..", ".."))
    dossiers = [prefixe, os.path.join(racine, "bin"), os.path.join(prefixe, "bin")]
    ext = ".exe" if sys.platform.startswith("win") else ""

    def trouver(nom):
        for d in dossiers:
            chemin = os.path.join(d, nom + ext)
            if os.path.isfile(chemin):
                return chemin
        return shutil.which(nom) or nom
    return {n: trouver(n) for n in ("pdal", "pdal_wrench", "gdalwarp", "gdal_contour",
                                    "ogr2ogr", "ogrinfo")}


def lancer(cmd, tache=None):
    """Lance un outil externe ; lève Annulation si la tâche est annulée, ErreurMoteur si l'outil échoue."""
    drapeaux = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, creationflags=drapeaux,
                            text=True, encoding="utf-8", errors="replace")
    while True:
        try:
            out, err = proc.communicate(timeout=0.5)
            break
        except subprocess.TimeoutExpired:
            if tache is not None and tache.isCanceled():
                proc.kill()
                proc.communicate()
                raise Annulation()
    if proc.returncode != 0:
        raise ErreurMoteur("%s a échoué (code %s) :\n%s" % (os.path.basename(cmd[0]), proc.returncode,
                                                           (err or out or "").strip()[-1500:]))
    return out


def dossier_unique(base):
    """Crée et renvoie « base », ou « base_2 », « base_3 »… s'il existe déjà (deux extractions dans la même minute)."""
    chemin, n = base, 1
    while os.path.exists(chemin):
        n += 1
        chemin = "%s_%d" % (base, n)
    os.makedirs(chemin)
    return chemin


def nb_points(outils_, fichier):
    out = lancer([outils_["pdal"], "info", "--summary", fichier])
    return int(json.loads(out)["summary"]["num_points"])


# ----------------------------------------------------------------------------------------------- géométrie
def ligne_qgs(coords):
    return QgsGeometry.fromPolylineXY([QgsPointXY(x, y) for x, y in coords])


def _cote(nom):
    try:
        return getattr(Qgis.BufferSide, nom)
    except AttributeError:
        return getattr(QgsGeometry, "Side" + nom)


def corridor(lignes, gauche, droite, segments=8):
    """Polygone du corridor autour des lignes (Lambert 93). Largeurs différentes : une seule ligne ordonnée."""
    geoms = [ligne_qgs(l) for l in lignes if len(l) >= 2]
    if not geoms:
        raise ErreurMoteur("Axe vide : impossible de construire le corridor.")
    if gauche == droite:
        return QgsGeometry.unaryUnion(geoms).buffer(gauche, segments)
    if len(geoms) != 1:
        raise ErreurMoteur("Largeurs différentes à gauche et à droite : il faut un axe d’un seul tenant.")
    g = geoms[0]
    morceaux = [g.singleSidedBuffer(gauche, segments, _cote("Left")),
                g.singleSidedBuffer(droite, segments, _cote("Right"))]
    return QgsGeometry.unaryUnion([m for m in morceaux if m and not m.isEmpty()])


def transformer(geom, vers):
    if vers == L93:
        return QgsGeometry(geom)
    g = QgsGeometry(geom)
    g.transform(QgsCoordinateTransform(QgsCoordinateReferenceSystem(L93), QgsCoordinateReferenceSystem(vers),
                                       QgsCoordinateTransformContext()))
    return g


def ecrire_gpkg(chemin, nom_couche, geometries, scr, type_geom):
    """Écrit une couche GeoPackage (une entité par géométrie). Utilisable hors du fil principal."""
    couche = QgsVectorLayer("%s?crs=%s" % (type_geom, scr), nom_couche, "memory")
    entites = []
    for g in geometries:
        f = QgsFeature(couche.fields())
        f.setGeometry(g)
        entites.append(f)
    couche.dataProvider().addFeatures(entites)
    opts = QgsVectorFileWriter.SaveVectorOptions()
    opts.driverName = "GPKG"
    opts.layerName = nom_couche
    err = QgsVectorFileWriter.writeAsVectorFormatV3(couche, chemin, QgsCoordinateTransformContext(), opts)
    if err[0] != enum(QgsVectorFileWriter, "WriterError", "NoError"):
        raise ErreurMoteur("Écriture de %s impossible : %s" % (os.path.basename(chemin), err[1]))
    return chemin


# ----------------------------------------------------------------------------------------------- entrées
def preparer_entrees(p, projet=None):
    """À appeler dans le fil principal : clics et couche d'axe convertis en Lambert 93."""
    projet = projet or QgsProject.instance()
    l93 = QgsCoordinateReferenceSystem(L93)
    entrees = {"clics": [], "axe": []}
    if p.mode == "clics" and p.points_clics:
        tr = QgsCoordinateTransform(QgsCoordinateReferenceSystem(p.scr_clics), l93, projet)
        for x, y in p.points_clics:
            q = tr.transform(QgsPointXY(x, y))
            entrees["clics"].append((q.x(), q.y()))
    if p.mode == "axe":
        couche = projet.mapLayer(p.couche_axe)
        if couche is None:
            raise ErreurMoteur("La couche d’axe n’est plus dans le projet.")
        tr = QgsCoordinateTransform(couche.crs(), l93, projet)
        entites = couche.selectedFeatures() or list(couche.getFeatures())
        for f in entites:
            g = QgsGeometry(f.geometry())
            if g.isEmpty():
                continue
            g.convertToStraightSegment()   # arcs (DXF, GPKG courbes) → segments
            g.transform(tr)
            parties = g.asMultiPolyline() if g.isMultipart() else [g.asPolyline()]
            for partie in parties:
                entrees["axe"].append([(pt.x(), pt.y()) for pt in partie])
        if not entrees["axe"]:
            raise ErreurMoteur("La couche d’axe ne contient aucune ligne.")
    return entrees


def ecrire_dxf_axe(exe, chemin_dxf, lignes, points, poly, scr, temp, tache=None):
    """DXF dans le SCR de sortie : calques AXE, POINTS_EXTRACTION (point + texte) et CORRIDOR."""
    from .compat import champ_texte
    gpkg = os.path.join(temp, "axe_dxf.gpkg")
    ecrire_gpkg(gpkg, "axe", [transformer(ligne_qgs(l), scr) for l in lignes], scr, "LineString")
    # points : couche avec un champ « nom »
    couche = QgsVectorLayer("Point?crs=%s" % scr, "points", "memory")
    couche.dataProvider().addAttributes([champ_texte("nom")])
    couche.updateFields()
    entites = []
    for x, y, texte in points:
        f = QgsFeature(couche.fields())
        f.setGeometry(transformer(QgsGeometry.fromPointXY(QgsPointXY(x, y)), scr))
        f["nom"] = texte
        entites.append(f)
    couche.dataProvider().addFeatures(entites)
    opts = QgsVectorFileWriter.SaveVectorOptions()
    opts.driverName, opts.layerName = "GPKG", "points"
    opts.actionOnExistingFile = enum(QgsVectorFileWriter, "ActionOnExistingFile", "CreateOrOverwriteLayer")
    QgsVectorFileWriter.writeAsVectorFormatV3(couche, gpkg, QgsCoordinateTransformContext(), opts)
    opts.layerName = "corridor"
    couche_c = QgsVectorLayer("MultiPolygon?crs=%s" % scr, "corridor", "memory")
    fc = QgsFeature()
    fc.setGeometry(transformer(poly, scr))
    couche_c.dataProvider().addFeatures([fc])
    QgsVectorFileWriter.writeAsVectorFormatV3(couche_c, gpkg, QgsCoordinateTransformContext(), opts)
    sql = ("SELECT geom, 'AXE' AS Layer, NULL AS OGR_STYLE FROM axe "
           "UNION ALL SELECT geom, 'POINTS_EXTRACTION' AS Layer, NULL AS OGR_STYLE FROM points "
           "UNION ALL SELECT geom, 'POINTS_EXTRACTION' AS Layer, "
           "'LABEL(f:\"Arial\",t:\"' || replace(nom, '\"', '') || '\",s:3g,dx:2g,dy:2g)' AS OGR_STYLE FROM points "
           "UNION ALL SELECT geom, 'CORRIDOR' AS Layer, NULL AS OGR_STYLE FROM corridor")
    if os.path.exists(chemin_dxf):
        os.remove(chemin_dxf)
    lancer([exe["ogr2ogr"], "-f", "DXF", chemin_dxf, gpkg, "-dialect", "SQLite", "-sql", sql], tache)
    return chemin_dxf


def anneaux_l93(geom):
    """Polygones d'une QgsGeometry (Lambert 93) : [[anneau extérieur, trou, …], …], anneaux [(x, y), …]."""
    parties = geom.asMultiPolygon() if geom.isMultipart() else [geom.asPolygon()]
    return [[[(pt.x(), pt.y()) for pt in anneau] for anneau in partie] for partie in parties if partie]


def ecrire_kml_axe(chemin, p, lignes, poly):
    """axe.kml (Google Earth) : axe, points de début et de fin, corridor ; toujours en WGS84."""
    from .kml import ecrire
    return ecrire(chemin, p.resume().split(" ; ")[0], lignes, points_extraction(p, lignes), anneaux_l93(poly),
                  description="Corridor %g m / %g m — IGN – LiDAR HD, BD TOPO (Licence Ouverte Etalab 2.0)"
                  % (p.largeur_gauche, p.largeur_droite))


def exporter_axe(p, entrees, gp=None, fmt="dxf"):
    """Boutons « Exporter seulement l'axe en DXF / KML » (fil principal, sans extraction) : (chemin, alertes)."""
    gp = gp or Geoplateforme(fetch_qgis)
    alertes = []
    lignes = construire_axe(p, gp, entrees, alertes)
    poly = corridor(lignes, p.largeur_gauche, p.largeur_droite)
    os.makedirs(p.dossier_sortie, exist_ok=True)
    nom = nom_dossier(p, time.strftime("%Y%m%d-%H%M"))
    chemin = os.path.join(p.dossier_sortie, nom + "_axe." + fmt)
    if fmt == "kml":
        return ecrire_kml_axe(chemin, p, lignes, poly), alertes
    temp = tempfile.mkdtemp(prefix="lidarhd_axe_")
    try:
        ecrire_dxf_axe(outils(), chemin, lignes, points_extraction(p, lignes), poly, p.scr_sortie, temp)
    finally:
        shutil.rmtree(temp, ignore_errors=True)
    return chemin, alertes


def exporter_axe_dxf(p, entrees, gp=None):
    return exporter_axe(p, entrees, gp, "dxf")


# ----------------------------------------------------------------------------------------------- moteur
def executer(p, entrees, tache=None, gp=None):
    """Toute la chaîne. Renvoie un dictionnaire de résultats (voir rapport.html_rapport)."""
    t0 = time.time()
    gp = gp or Geoplateforme(fetch_qgis)
    exe = outils()
    alertes, fichiers = [], {}

    def avancer(pourcent, texte=None):
        if tache is not None:
            if tache.isCanceled():
                raise Annulation()
            if texte:
                tache.etape = texte   # avant setProgress : la fenêtre lit l'étape à chaque progression
            tache.setProgress(pourcent)

    # 1. axe et corridor (Lambert 93)
    avancer(1, "Axe de la route")
    lignes = construire_axe(p, gp, entrees, alertes)
    poly = corridor(lignes, p.largeur_gauche, p.largeur_droite)
    longueur_axe = sum(A.longueur(l) for l in lignes)
    stats = {"longueur_axe": longueur_axe, "surface_corridor": poly.area()}

    dossier = dossier_unique(os.path.join(p.dossier_sortie, nom_dossier(p, time.strftime("%Y%m%d-%H%M"))))
    scr = p.scr_sortie
    fichiers["axe"] = ecrire_gpkg(os.path.join(dossier, "axe.gpkg"), "axe",
                                  [transformer(ligne_qgs(l), scr) for l in lignes], scr, "LineString")
    fichiers["corridor"] = ecrire_gpkg(os.path.join(dossier, "corridor.gpkg"), "corridor",
                                       [transformer(poly, scr)], scr, "MultiPolygon")
    temp_axe = tempfile.mkdtemp(prefix="lidarhd_axe_", dir=dossier)
    try:
        fichiers["axe_dxf"] = ecrire_dxf_axe(exe, os.path.join(dossier, "axe.dxf"), lignes,
                                             points_extraction(p, lignes), poly, scr, temp_axe, tache)
    finally:
        shutil.rmtree(temp_axe, ignore_errors=True)
    if getattr(p, "sortie_kml", False):
        fichiers["axe_kml"] = ecrire_kml_axe(os.path.join(dossier, "axe.kml"), p, lignes, poly)

    # 2. dalles concernées
    avancer(4, "Recherche des dalles")
    bb = poly.boundingBox()
    candidates = gp.dalles((bb.xMinimum(), bb.yMinimum(), bb.xMaximum(), bb.yMaximum()))
    dalles = []
    for d in candidates:
        x0, y0, x1, y1 = emprise_dalle(d["coordonnees_nw"])
        carre = QgsGeometry.fromRect(QgsRectangle(x0, y0, x1, y1))
        inter = poly.intersection(carre)
        if inter and not inter.isEmpty() and inter.area() > 1:
            d = dict(d, _morceau=inter)
            dalles.append(d)
    if not dalles:
        raise ErreurMoteur("Aucune dalle LiDAR HD ne couvre le corridor (zone pas encore publiée par l’IGN ?).")
    dalles.sort(key=lambda d: d["coordonnees_nw"])

    # le MNT et les courbes sont toujours calculés à partir du nuage de sol
    besoin_mnt = p.sortie_mnt or p.sortie_courbes
    resultat = {"dossier": dossier, "fichiers": fichiers, "alertes": alertes, "stats": stats, "dalles": []}

    presentes, manquantes = repartir(dalles, p.dossier_dalles)
    if manquantes:
        fichiers["liens"] = os.path.join(dossier, "liens_dalles_manquantes.txt")
        ecrire_liens(manquantes, fichiers["liens"])
        resultat["statut"] = "dalles_manquantes"
        resultat["manquantes"] = sorted({d["coordonnees_nw"] for d in manquantes})
        resultat["dalles"] = [{k: v for k, v in d.items() if k != "_morceau"} for d in dalles]
        _ecrire_rapport(p, resultat, dossier, t0)
        return resultat

    temp = tempfile.mkdtemp(prefix="lidarhd_", dir=dossier)
    try:
        # 3. nuage de sol (2 + 66) et, en option, nuage complet : une seule lecture par dalle (cahier §15)
        complet = bool(getattr(p, "sortie_complet", False) and p.classes)
        morceaux, morceaux_complet = [], []
        for i, (d, chemin) in enumerate(presentes):
            avancer(5 + int(55 * i / len(presentes)), "Dalle %s (%d/%d)" % (d["coordonnees_nw"], i + 1, len(presentes)))
            sortie = os.path.join(temp, "dalle_%s.laz" % d["coordonnees_nw"])
            sortie_c = os.path.join(temp, "complet_%s.laz" % d["coordonnees_nw"]) if complet else None
            pipe = pipeline_dalle(chemin, d["_morceau"].asWkt(2), CLASSES_SOL, sortie, scr,
                                  classes_complet=p.classes if complet else None, sortie_complet=sortie_c)
            lancer([exe["pdal"], "pipeline", ecrire_json(pipe, sortie + ".json")], tache)
            if p.eclaircir:
                _eclaircir(sortie, p.pas_eclaircissement, scr)
            if os.path.exists(sortie) and nb_points(exe, sortie) > 0:
                morceaux.append(sortie)
            if complet and os.path.exists(sortie_c) and nb_points(exe, sortie_c) > 0:
                morceaux_complet.append(sortie_c)
            resultat["dalles"].append(dict({k: v for k, v in d.items() if k != "_morceau"}, fichier=chemin))
        if not morceaux and (p.sortie_nuage or besoin_mnt or not morceaux_complet):
            raise ErreurMoteur("Aucun point de sol (classes 2 + 66) dans le corridor.")
        if not morceaux:
            # seul le nuage complet est demandé, sur une zone sans sol (relecture anti #156)
            alertes.append("Aucun point de sol (2 + 66) dans le corridor : seul le nuage complet est produit.")
            _nuage_complet(exe, p, scr, dossier, temp, morceaux_complet, fichiers, stats, resultat, alertes,
                           tache, avancer)
        else:
            avancer(62, "Fusion du nuage de sol")
            nuage = os.path.join(dossier if p.sortie_nuage else temp, "nuage_sol.laz")
            if len(morceaux) == 1:
                shutil.copyfile(morceaux[0], nuage)
            else:
                lancer([exe["pdal"], "pipeline", ecrire_json(pipeline_fusion(morceaux, nuage, scr),
                                                              os.path.join(temp, "fusion.json"))], tache)
            if p.eclaircir and len(morceaux) > 1:
                # 2e passe sur le nuage fusionné (déjà réduit) : supprime les doublons des mailles à cheval sur
                # deux dalles ; le minimum des minima par dalle est bien le minimum de la maille → résultat exact
                _eclaircir(nuage, p.pas_eclaircissement, scr)
            stats["points"] = nb_points(exe, nuage)
            if p.max_points and p.sortie_nuage and stats["points"] > p.max_points:
                avancer(66, "Découpage du nuage de sol en fichiers de %s points"
                        % "{:,}".format(p.max_points).replace(",", " "))
                fichiers["nuage_decoupe"], decoupe = _decouper(exe, nuage, dossier, temp, p, scr, tache, "nuage_sol")
                stats["fichiers_decoupe"] = len(decoupe)
                resultat["decoupe"] = [(os.path.basename(f), n) for f, n in decoupe]
            elif p.max_points and p.sortie_nuage:
                alertes.append("Le nuage de sol compte déjà moins de %s points : pas de découpage nécessaire."
                               % "{:,}".format(p.max_points).replace(",", " "))
            if complet:
                _nuage_complet(exe, p, scr, dossier, temp, morceaux_complet, fichiers, stats, resultat, alertes,
                               tache, avancer)
            stats["densite"] = stats["points"] / max(stats["surface_corridor"], 1.0)
            if p.sortie_nuage:
                fichiers["nuage"] = nuage
            if stats["densite"] < 2:
                alertes.append("Densité moyenne faible (%.1f points/m²) : bois ou bâti denses ? Vérifie le MNT." % stats["densite"])

        # 4. MNT
        mnt = None
        if besoin_mnt:
            avancer(76, "Calcul du MNT")
            brut = os.path.join(temp, "mnt_brut.tif")
            lancer([exe["pdal_wrench"], "to_raster_tin", "--input=" + nuage, "--output=" + brut,
                    "--resolution=%g" % p.pas_mnt, "--tile-size=1000", "--threads=4"], tache)
            mnt = os.path.join(dossier if p.sortie_mnt else temp, "mnt_%sm.tif" % ("%g" % p.pas_mnt).replace(".", "_"))
            lancer([exe["gdalwarp"], "-overwrite", "-cutline", fichiers["corridor"], "-cl", "corridor",
                    "-crop_to_cutline", "-tap", "-tr", str(p.pas_mnt), str(p.pas_mnt), "-dstnodata", "-9999",
                    "-co", "COMPRESS=DEFLATE", "-co", "TILED=YES", brut, mnt], tache)
            if p.sortie_mnt:
                fichiers["mnt"] = mnt

        # 5. courbes de niveau
        if p.sortie_courbes:
            avancer(88, "Courbes de niveau")
            gpkg = os.path.join(dossier, "courbes.gpkg")
            lancer([exe["gdal_contour"], "-a", "altitude", "-i", str(p.equidistance), "-3d", "-f", "GPKG",
                    "-nln", "courbes", mnt, gpkg], tache)
            lancer([exe["ogrinfo"], gpkg, "-sql", "ALTER TABLE courbes ADD COLUMN maitresse INTEGER"], tache)
            m = float(p.maitresse)
            lancer([exe["ogrinfo"], gpkg, "-sql",
                    "UPDATE courbes SET maitresse = CASE WHEN abs(altitude / %r - round(altitude / %r)) < 1e-6 "
                    "THEN 1 ELSE 0 END" % (m, m)], tache)
            dxf = os.path.join(dossier, "courbes.dxf")
            lancer([exe["ogr2ogr"], "-f", "DXF", dxf, gpkg, "-dialect", "SQLite", "-sql",
                    # le DXF ne prend pas de champs libres : l'altitude est dans le Z des polylignes 3D
                    "SELECT geom, CASE maitresse WHEN 1 THEN 'COURBES_MAITRESSES' ELSE 'COURBES' END "
                    "AS Layer FROM courbes"], tache)
            fichiers["courbes"], fichiers["courbes_dxf"] = gpkg, dxf
    finally:
        shutil.rmtree(temp, ignore_errors=True)

    resultat["statut"] = "ok"
    avancer(97, "Rapport")
    _ecrire_rapport(p, resultat, dossier, t0)
    return resultat


def _nuage_complet(exe, p, scr, dossier, temp, morceaux, fichiers, stats, resultat, alertes, tache, avancer):
    """Fusion, comptage par classe et découpage éventuel du nuage complet (cahier §15)."""
    if not morceaux:
        alertes.append("Nuage complet : aucun point des classes %s dans le corridor."
                       % "+".join(str(c) for c in sorted(p.classes)))
        return
    avancer(70, "Fusion du nuage complet")
    chemin = os.path.join(dossier, "nuage_complet.laz")
    if len(morceaux) == 1:
        shutil.copyfile(morceaux[0], chemin)
    else:
        lancer([exe["pdal"], "pipeline", ecrire_json(pipeline_fusion(morceaux, chemin, scr),
                                                      os.path.join(temp, "fusion_complet.json"))], tache)
    fichiers["nuage_complet"] = chemin
    avancer(72, "Comptage des points par classe")
    comptes = lire_comptes_classes(lancer([exe["pdal"], "info", "--stats",
                                           "--filters.stats.dimensions=Classification",
                                           "--filters.stats.count=Classification", chemin], tache))
    stats["points_complet"] = sum(comptes.values()) or nb_points(exe, chemin)
    resultat["classes_complet"] = comptes
    vides = [c for c in sorted(p.classes) if not comptes.get(c)]
    if vides and comptes:
        alertes.append("Nuage complet : aucun point pour la (les) classe(s) %s dans le corridor."
                       % ", ".join("%d %s" % (c, CLASSES.get(c, "")) for c in vides))
    if p.max_points and stats["points_complet"] > p.max_points:
        avancer(74, "Découpage du nuage complet en fichiers de %s points"
                % "{:,}".format(p.max_points).replace(",", " "))
        fichiers["nuage_complet_decoupe"], decoupe = _decouper(exe, chemin, dossier, temp, p, scr, tache,
                                                               "nuage_complet")
        stats["fichiers_decoupe_complet"] = len(decoupe)
        resultat["decoupe_complet"] = [(os.path.basename(f), n) for f, n in decoupe]


def _decouper(exe, nuage, dossier, temp, p, scr, tache, nom="nuage_sol"):
    """Découpe un nuage, SANS éclaircir, en fichiers voisins d'au plus p.max_points points chacun
    (CivilCraft : 500 000 par import) avec filters.chipper. Renvoie (dossier, [(fichier, points)])."""
    sous = os.path.join(dossier, "%s_decoupe_%dk" % (nom, p.max_points // 1000))
    os.makedirs(sous, exist_ok=True)
    lancer([exe["pdal"], "pipeline", ecrire_json(
        pipeline_decoupe(nuage, os.path.join(sous, nom + "_#.laz"), p.max_points, scr),
        os.path.join(temp, "decoupe_%s.json" % nom))], tache)
    fichiers = sorted(os.path.join(sous, f) for f in os.listdir(sous) if f.endswith(".laz"))
    morceaux = [(f, nb_points(exe, f)) for f in fichiers]
    trop = [m for m in morceaux if m[1] > p.max_points]
    if trop:
        raise ErreurMoteur("Découpage : %d fichier(s) dépassent %d points." % (len(trop), p.max_points))
    return sous, morceaux


def _eclaircir(fichier, pas, scr):
    """Garde le point le plus bas de chaque maille (python-pdal + numpy), en remplaçant le fichier."""
    import pdal
    lecture = pdal.Reader.las(filename=fichier).pipeline()
    lecture.execute()
    tab = lecture.arrays[0]
    if len(tab) == 0:
        return
    garde = eclaircir_plus_bas(tab["X"], tab["Y"], tab["Z"], pas)
    tmp = fichier + ".eclairci.laz"
    pdal.Writer.las(filename=tmp, compression=True, minor_version=4, dataformat_id=6, a_srs=scr,
                    forward="all").pipeline(tab[garde]).execute()
    os.replace(tmp, fichier)


def _ecrire_rapport(p, resultat, dossier, t0):
    resultat["stats"]["duree"] = time.time() - t0
    chemin = os.path.join(dossier, "rapport.html")
    resultat["fichiers"]["rapport"] = chemin
    with open(chemin, "w", encoding="utf-8") as f:
        f.write(html_rapport(p, resultat))


# ----------------------------------------------------------------------------------------------- tâche
class TacheExtraction(QgsTask):
    def __init__(self, p, entrees, rappel):
        super().__init__("LiDAR HD IGN Route — %s" % (p.route or "axe"), enum(QgsTask, "Flag", "CanCancel"))
        self.p, self.entrees, self.rappel = p, entrees, rappel
        self.resultat, self.erreur, self.etape = None, None, ""

    def run(self):
        try:
            self.resultat = executer(self.p, self.entrees, self)
            return True
        except Annulation:
            self.erreur = "Extraction annulée."
        except (ErreurMoteur, A.ErreurAxe, ErreurGeoplateforme) as e:
            self.erreur = str(e)
        except Exception:
            self.erreur = "Erreur inattendue :\n" + traceback.format_exc()
        return False

    def finished(self, ok):
        self.rappel(self, ok)


def ajouter_au_projet(resultat, nom_groupe):
    """Fil principal : ajoute les couches produites dans un groupe du projet."""
    from qgis.core import QgsPointCloudLayer, QgsRasterLayer
    projet = QgsProject.instance()
    racine = projet.layerTreeRoot()
    groupe = racine.insertGroup(0, nom_groupe)
    f = resultat["fichiers"]
    couches = []
    if f.get("courbes"):
        couches.append(QgsVectorLayer(f["courbes"] + "|layername=courbes", "Courbes de niveau", "ogr"))
    couches.append(QgsVectorLayer(f["axe"] + "|layername=axe", "Axe", "ogr"))
    couches.append(QgsVectorLayer(f["corridor"] + "|layername=corridor", "Corridor", "ogr"))
    if f.get("mnt"):
        couches.append(QgsRasterLayer(f["mnt"], "MNT"))
    if f.get("nuage"):
        couches.append(QgsPointCloudLayer(f["nuage"], "Nuage de sol", "pdal"))
    if f.get("nuage_complet"):
        couches.append(QgsPointCloudLayer(f["nuage_complet"], "Nuage complet", "pdal"))
    for c in couches:
        if c.isValid():
            projet.addMapLayer(c, False)
            groupe.addLayer(c)
    return couches


# ----------------------------------------------------------------------------------------------- recalage axe (§16)
def charger_sol_lidar_local(dossier_dalles, lignes, marge=18.0):
    """Lit les points sol (classes 2 et 66) des dalles LAZ locales autour de l'axe (aucun téléchargement)."""
    if not dossier_dalles or not os.path.isdir(dossier_dalles) or not lignes:
        return None
    try:
        import json
        import numpy as np
        import pdal
    except ImportError:
        return None

    from . import dalles as D
    noms = D.dalles_proches(lignes, marge)
    fichiers = [D.fichier_local(dossier_dalles, nom) for nom in sorted(noms)]
    fichiers = [f for f in fichiers if f]
    if not fichiers:
        return None

    xs_all, ys_all, zs_all = [], [], []
    poly_wkt = corridor(lignes, marge, marge).asWkt()
    for chemin in fichiers:
        for reader in (
            {"type": "readers.copc", "filename": chemin, "polygon": poly_wkt, "threads": 4},
            {"type": "readers.las", "filename": chemin},
        ):
            try:
                pipe_def = {
                    "pipeline": [
                        reader,
                        {"type": "filters.expression", "expression": "Classification == 2 || Classification == 66"},
                        {"type": "filters.reprojection", "out_srs": "EPSG:2154"},
                    ]
                }
                if reader["type"] == "readers.las":
                    all_pts = [pt for l in lignes for pt in l]
                    xmin = min(pt[0] for pt in all_pts) - marge
                    xmax = max(pt[0] for pt in all_pts) + marge
                    ymin = min(pt[1] for pt in all_pts) - marge
                    ymax = max(pt[1] for pt in all_pts) + marge
                    pipe_def["pipeline"].insert(1, {"type": "filters.crop", "bounds": f"([{xmin},{xmax}],[{ymin},{ymax}])"})
                p = pdal.Pipeline(json.dumps(pipe_def))
                p.execute()
                if p.arrays:
                    arr = p.arrays[0]
                    if len(arr) > 0:
                        xs_all.append(arr["X"])
                        ys_all.append(arr["Y"])
                        zs_all.append(arr["Z"])
                break
            except Exception:
                continue
    if not xs_all:
        return None
    return np.concatenate(xs_all), np.concatenate(ys_all), np.concatenate(zs_all)


def executer_recalage(p, entrees, pas=10.0, demi_largeur=None, tache=None, params_arp=None):
    """Recale l'axe BD TOPO sur l'ortho 20 cm en mémoire et écrit les sorties §16 (et §17 si params_arp)."""
    from .ortho_wmts import LecteurOrthoWMTS
    from .recalage_axe import ResultatRecalage, recaler_axe
    from .sorties_recalage import exporter_recalage

    if tache:
        tache.etape = "Construction de l’axe BD TOPO"
        tache.setProgress(5)

    gp = Geoplateforme(fetch_qgis)
    alertes = []
    lignes = construire_axe(p, gp, entrees, alertes)
    if not lignes:
        raise ErreurMoteur("Aucun sommet sur l’axe à recaler.")
    if tache and tache.isCanceled():
        raise Annulation()

    horodatage = time.strftime("%Y%m%d-%H%M")
    dossier = os.path.join(p.dossier_sortie, nom_dossier(p, horodatage) + "_recalage")
    os.makedirs(dossier, exist_ok=True)
    exe = outils()

    # Sauvegarde de l'axe BD TOPO superposé (pour comparaison rouge / vert dans QGIS)
    gpkg_bd = os.path.join(dossier, "axe_bdtopo.gpkg")
    ecrire_gpkg(gpkg_bd, "axe", [transformer(ligne_qgs(l), p.scr_sortie) for l in lignes],
                p.scr_sortie, "LineString")

    lecteur = LecteurOrthoWMTS(fetch=fetch_qgis, max_tuiles=200)
    prec = (demi_largeur / 3.0) if (demi_largeur and demi_largeur > 0) else 2.5
    sol_lidar = charger_sol_lidar_local(p.dossier_dalles, lignes, marge=max(18.0, prec * 3.0 + 4.0))
    if sol_lidar is None:
        alertes.append("Dalles LiDAR locales absentes : contrôle LiDAR (1,5 m) et dévers réel non calculés.")

    if tache:
        tache.etape = "Recalage sur l’ortho HR 20 cm"
        tache.setProgress(20)

    tous_profils = []
    toutes_portions = []
    decalage_s = 0.0
    for idx, ligne in enumerate(lignes):
        if tache and tache.isCanceled():
            raise Annulation()
        res_l = recaler_axe(ligne, lecteur, precision_planimetrique=prec, pas=pas, lidar_points_sol=sol_lidar)
        for pr in res_l.profils:
            pr.abscisse += decalage_s
            tous_profils.append(pr)
        toutes_portions.extend(res_l.portions)
        if res_l.profils:
            decalage_s = tous_profils[-1].abscisse + pas
        if tache:
            tache.setProgress(20 + int(60 * (idx + 1) / len(lignes)))

    resultat = ResultatRecalage(profils=tous_profils, portions=toutes_portions)
    if tache:
        tache.etape = "Écriture des sorties (GPKG, DXF, KML, CSV, HTML)"
        tache.setProgress(85)

    sorties = exporter_recalage(
        dossier, p.route or "axe", resultat,
        scr=p.scr_sortie, exe_ogr2ogr=exe["ogr2ogr"],
    )
    sorties["axe_bdtopo"] = gpkg_bd

    axe_plan_resume = None
    if params_arp is not None:
        from .axe_plan import ajuster_axe_plan, associer_devers_elements, diagnostiquer_arp
        from .landxml import (
            ecrire_csv_elements, ecrire_dxf_axe_plan, ecrire_landxml, ecrire_rapport_axe_plan,
        )

        if tache:
            tache.etape = "Axe en plan et export LandXML 1.2"
            tache.setProgress(92)
        portions_valides = [pts for pts in toutes_portions if len(pts) >= 3]
        nom_base = p.route or "axe"
        plans = []
        for idx_p, pts in enumerate(portions_valides, 1):
            suf = "" if len(portions_valides) == 1 else f"_{idx_p}"
            res_plan = ajuster_axe_plan(pts, seuil_ecart=0.20)
            associer_devers_elements(res_plan, tous_profils)
            diagnostiquer_arp(res_plan, params_arp)
            xml_p = ecrire_landxml(os.path.join(dossier, f"axe_plan{suf}.xml"), f"{nom_base}{suf}", res_plan)
            csv_p = ecrire_csv_elements(os.path.join(dossier, f"elements_axe{suf}.csv"), res_plan)
            html_p = ecrire_rapport_axe_plan(
                os.path.join(dossier, f"rapport_axe_plan{suf}.html"),
                f"{nom_base}{suf}", res_plan, params_arp=params_arp,
            )
            dxf_p = ecrire_dxf_axe_plan(
                exe["ogr2ogr"], os.path.join(dossier, f"axe_plan{suf}.dxf"), res_plan, scr=p.scr_sortie,
            )
            plans.append((res_plan, xml_p, csv_p, html_p, dxf_p))
        if plans:
            sorties["landxml"] = plans[0][1]
            sorties["csv_elements"] = plans[0][2]
            sorties["rapport_axe_plan"] = plans[0][3]
            sorties["dxf_axe_plan"] = plans[0][4]
            axe_plan_resume = {
                "nb_portions": len(plans),
                "nb_elements": sum(len(rp.elements) for rp, *_ in plans),
                "ecart_maxi": max(rp.ecart_maxi for rp, *_ in plans),
                "hors_regle": sum(sum(1 for el in rp.elements if el.diagnostic == "hors règle") for rp, *_ in plans),
            }

    if tache:
        tache.setProgress(100)
    return {
        "dossier": dossier,
        "resultat": resultat,
        "sorties": sorties,
        "alertes": alertes,
        "tuiles": lecteur.nb_requetes,
        "axe_plan": axe_plan_resume,
        "lignes_bdtopo": lignes,
        "route": p.route or "axe",
        "scr_sortie": p.scr_sortie,
    }


class TacheRecalage(QgsTask):
    def __init__(self, p, entrees, pas, demi_largeur, rappel, params_arp=None):
        super().__init__("Recalage de l’axe — %s" % (p.route or "axe"), enum(QgsTask, "Flag", "CanCancel"))
        self.p, self.entrees = p, entrees
        self.pas, self.demi_largeur, self.rappel = pas, demi_largeur, rappel
        self.params_arp = params_arp
        self.resultat, self.erreur, self.etape = None, None, ""

    def run(self):
        try:
            self.resultat = executer_recalage(
                self.p, self.entrees, pas=self.pas, demi_largeur=self.demi_largeur,
                tache=self, params_arp=self.params_arp,
            )
            return True
        except Annulation:
            self.erreur = "Recalage annulé."
        except (ErreurMoteur, A.ErreurAxe, ErreurGeoplateforme) as e:
            self.erreur = str(e)
        except Exception:
            self.erreur = "Erreur inattendue :\n" + traceback.format_exc()
        return False

    def finished(self, ok):
        self.rappel(self, ok)


def _appliquer_couleur(couche, couleur_hex, largeur_mm=0.8, taille_mm=2.2):
    """Applique une couleur unie simple (ligne ou point) à une couche vecteur QGIS."""
    from qgis.PyQt.QtGui import QColor
    rend = couche.renderer()
    if rend is None:
        return
    sym = rend.symbol()
    if sym is None:
        return
    sym.setColor(QColor(couleur_hex))
    if hasattr(sym, "setWidth"):
        sym.setWidth(largeur_mm)
    elif hasattr(sym, "setSize"):
        sym.setSize(taille_mm)
    couche.triggerRepaint()


def ajouter_recalage_au_projet(r, nom_groupe):
    """Ajoute les couches superposées du recalage au projet QGIS (rouge BD TOPO, vert recalé, orange douteux)."""
    projet = QgsProject.instance()
    groupe = projet.layerTreeRoot().insertGroup(0, nom_groupe)
    s = r["sorties"]
    defs = [
        (s["axe_bdtopo"] + "|layername=axe", "Axe BD TOPO", "#dc1e1e", 0.7, 2.0),
        (s["gpkg"] + "|layername=axe_recale", "Axe recalé", "#2a8a2e", 0.9, 2.0),
        (s["gpkg"] + "|layername=points_recales", "Points recalés", "#2a8a2e", 0.6, 1.8),
        (s["gpkg"] + "|layername=points_non_recales", "Points non recalés", "#e67e22", 0.8, 2.8),
    ]
    couches = []
    for uri, nom, coul, larg, taille in defs:
        c = QgsVectorLayer(uri, nom, "ogr")
        if c.isValid():
            _appliquer_couleur(c, coul, larg, taille)
            projet.addMapLayer(c, False)
            groupe.addLayer(c)
            couches.append(c)
    return couches


def exporter_recalage_brut(r, fmt="kml", inclure_bd_et_douteux=True, avec_rapport=True):
    """Exporte l’axe recalé brut en KML ou DXF à partir d’un résultat en mémoire."""
    from .sorties_recalage import (
        ecrire_csv_decalages, ecrire_dxf_recale, ecrire_kml_recale, ecrire_rapport_recalage,
    )

    dossier = r["dossier"]
    nom = r.get("route") or "axe"
    res = r["resultat"]
    scr = r.get("scr_sortie") or "EPSG:2154"
    os.makedirs(dossier, exist_ok=True)
    sorties = {}
    if fmt == "kml":
        sorties["kml"] = ecrire_kml_recale(os.path.join(dossier, "axe_recale.kml"), nom, res)
    elif fmt == "dxf":
        exe = outils()
        sorties["dxf"] = ecrire_dxf_recale(
            exe["ogr2ogr"], os.path.join(dossier, "axe_recale.dxf"), res, scr=scr,
            lignes_bdtopo=r.get("lignes_bdtopo") if inclure_bd_et_douteux else None,
            inclure_douteux=inclure_bd_et_douteux,
        )
    else:
        raise ValueError(f"Format inconnu : {fmt}")
    if avec_rapport:
        sorties["csv"] = ecrire_csv_decalages(os.path.join(dossier, "decalages_axe.csv"), res)
        sorties["rapport"] = ecrire_rapport_recalage(os.path.join(dossier, "rapport_recalage.html"), nom, res)
    r["sorties"].update(sorties)
    return sorties


def _ajouter_axe_plan_au_projet(plans, nom):
    """Remplace l’éventuelle couche mémoire précédente et ajoute l’axe en plan coloré et étiqueté (R = ... m) dans QGIS."""
    import math
    from qgis.core import (
        QgsCategorizedSymbolRenderer, QgsLineSymbol, QgsPalLayerSettings,
        QgsRendererCategory, QgsTextBufferSettings, QgsTextFormat, QgsVectorLayerSimpleLabeling,
    )
    from qgis.PyQt.QtGui import QColor, QFont
    from .axe_plan import evaluer_element
    from .compat import champ_reel, champ_texte, enum

    projet = QgsProject.instance()
    for c in list(projet.mapLayers().values()):
        if c.customProperty("lidarhd_ign_route/axe_plan"):
            projet.removeMapLayer(c)
    for idx_p, res_plan in enumerate(plans, 1):
        suf = "" if len(plans) == 1 else f"_{idx_p}"
        couche = QgsVectorLayer("LineString?crs=EPSG:2154", f"Axe en plan {nom}{suf}", "memory")
        couche.setCustomProperty("lidarhd_ign_route/axe_plan", True)
        couche.dataProvider().addAttributes([
            champ_texte("type_elem"), champ_reel("rayon"), champ_reel("param_a"), champ_texte("etiquette"),
        ])
        couche.updateFields()
        feats = []
        for el in res_plan.elements:
            if el.type_elem == "droite":
                pts_el = [(el.x_debut, el.y_debut), (el.x_fin, el.y_fin)]
                etiq = f"L = {el.longueur:.0f} m"
            else:
                n_seg = max(4, int(math.ceil(el.longueur / 2.0)))
                pts_el = [
                    evaluer_element(el.type_elem, el.x_debut, el.y_debut, el.theta_debut,
                                    el.longueur, el.k_debut, el.k_fin, el.longueur * k / n_seg)[:2]
                    for k in range(n_seg + 1)
                ]
                if el.type_elem == "arc" and el.rayon is not None:
                    etiq = f"R = {el.rayon:.0f} m"
                elif el.param_a is not None:
                    etiq = f"A = {el.param_a:.0f} m"
                else:
                    etiq = f"L = {el.longueur:.0f} m"
            g = ligne_qgs(pts_el)
            f = QgsFeature(couche.fields())
            f.setGeometry(g)
            f["type_elem"] = el.type_elem
            f["rayon"] = round(el.rayon, 1) if el.rayon is not None else None
            f["param_a"] = round(el.param_a, 1) if el.param_a is not None else None
            f["etiquette"] = etiq
            feats.append(f)
        couche.dataProvider().addFeatures(feats)
        cats = [
            QgsRendererCategory("droite", QgsLineSymbol.createSimple({"line_color": "#dc1e1e", "line_width": "1.1"}), "Droite"),
            QgsRendererCategory("arc", QgsLineSymbol.createSimple({"line_color": "#1565c0", "line_width": "1.1"}), "Arc"),
            QgsRendererCategory("clothoide", QgsLineSymbol.createSimple({"line_color": "#8e24aa", "line_width": "1.1"}), "Clothoïde"),
        ]
        couche.setRenderer(QgsCategorizedSymbolRenderer("type_elem", cats))

        pal = QgsPalLayerSettings()
        pal.fieldName = "etiquette"
        try:
            pal.placement = Qgis.LabelPlacement.Line          # QGIS ≥ 3.26, seul nom en QGIS 4
        except AttributeError:
            pal.placement = enum(QgsPalLayerSettings, "Placement", "Line")
        fmt = QgsTextFormat()
        fmt.setFont(QFont("Segoe UI", 9, QFont.Weight.Bold if hasattr(QFont, "Weight") else 75))
        fmt.setSize(9)
        fmt.setColor(QColor("#111111"))
        buf = QgsTextBufferSettings()
        buf.setEnabled(True)
        buf.setSize(1.2)
        buf.setColor(QColor("#ffffff"))
        fmt.setBuffer(buf)
        pal.setFormat(fmt)
        couche.setLabeling(QgsVectorLayerSimpleLabeling(pal))
        couche.setLabelsEnabled(True)

        projet.addMapLayer(couche)

        if getattr(res_plan, "points_douteux", None):
            from qgis.core import QgsPointXY
            c_dout = QgsVectorLayer("Point?crs=EPSG:2154", f"Points douteux {nom}{suf}", "memory")
            c_dout.setCustomProperty("lidarhd_ign_route/axe_plan", True)
            c_dout.dataProvider().addAttributes([
                champ_texte("point_num"), champ_reel("ecart_local"), champ_reel("ecart_axe"),
            ])
            c_dout.updateFields()
            feats_d = []
            for pt in res_plan.points_douteux:
                fd = QgsFeature(c_dout.fields())
                fd.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(pt["x"], pt["y"])))
                fd["point_num"] = str(pt["index"])
                fd["ecart_local"] = pt["ecart_local"]
                fd["ecart_axe"] = pt["ecart_axe"]
                feats_d.append(fd)
            c_dout.dataProvider().addFeatures(feats_d)
            _appliquer_couleur(c_dout, "#e67e22", 0.8, 2.8)
            projet.addMapLayer(c_dout)


def calculer_axe_plan_recalage(
    r, params_arp=None, seuil_ecart=0.20,
    autoriser_clothoides=True, avec_arp=True, charger_qgis=True, tache=None,
):
    """Calcule l’axe en plan sur les portions recalées, met en cache le résultat et l’affiche dans QGIS."""
    from .axe_plan import ParametresARP, ajuster_axe_plan, associer_devers_elements, diagnostiquer_arp

    nom = r.get("route") or "axe"
    portions = [pts for pts in r["resultat"].portions if len(pts) >= 3]
    if not portions:
        raise ErreurMoteur("Aucune portion recalée fiable (≥ 3 points) pour calculer l’axe en plan.")

    arp = params_arp or ParametresARP()
    cle_params = (arp.categorie, arp.v85, arp.largeur_voie, arp.nb_voies,
                  round(seuil_ecart, 4), bool(autoriser_clothoides), bool(avec_arp))
    plans = []
    n_port = len(portions)
    for idx_p, pts in enumerate(portions):
        if tache and tache.isCanceled():
            raise Annulation()

        def _prog(pct, txt):
            if tache is not None:
                if tache.isCanceled():
                    raise Annulation()
                tache.etape = txt
                tache.setProgress(int((idx_p * 100 + pct) / n_port))

        res_plan = ajuster_axe_plan(
            pts, seuil_ecart=seuil_ecart, autoriser_clothoides=autoriser_clothoides,
            progres=_prog if tache else None,
            annule=(tache.isCanceled if tache else None),
        )
        if tache and tache.isCanceled():
            raise Annulation()
        if tache:
            tache.etape = "Diagnostic ARP 2022 et dévers"
            tache.setProgress(92)
        associer_devers_elements(res_plan, r["resultat"].profils)
        if avec_arp:
            diagnostiquer_arp(res_plan, arp)
        plans.append(res_plan)

    if charger_qgis:
        _ajouter_axe_plan_au_projet(plans, nom)

    resume = {
        "nb_portions": len(plans),
        "nb_elements": sum(len(rp.elements) for rp in plans),
        "ecart_maxi": max(rp.ecart_maxi for rp in plans),
        "hors_regle": sum(sum(1 for el in rp.elements if el.diagnostic == "hors règle") for rp in plans),
        "nb_douteux": sum(len(rp.points_douteux) for rp in plans),
        "est_g2": all(rp.est_g2 for rp in plans),
    }
    r["plans"] = plans
    r["plans_cles"] = cle_params
    r["plans_arp"] = arp
    r["axe_plan"] = resume
    if tache:
        tache.setProgress(100)
    return plans, resume


class TacheAxePlan(QgsTask):
    """Tâche de fond pour l’ajustement G2 de l’axe en plan (barre de progression + annulation)."""

    def __init__(self, r, params_arp, seuil_ecart, autoriser_clothoides, avec_arp, rappel, fmt_export=None):
        nom = r.get("route") or "axe"
        super().__init__("Calcul axe en plan — %s" % nom, enum(QgsTask, "Flag", "CanCancel"))
        self.r = r
        self.params_arp = params_arp
        self.seuil_ecart = seuil_ecart
        self.autoriser_clothoides = autoriser_clothoides
        self.avec_arp = avec_arp
        self.rappel = rappel
        self.fmt_export = fmt_export
        self.plans = None
        self.resume = None
        self.erreur = None
        self.etape = "Initialisation"

    def run(self):
        try:
            self.plans, self.resume = calculer_axe_plan_recalage(
                self.r, params_arp=self.params_arp, seuil_ecart=self.seuil_ecart,
                autoriser_clothoides=self.autoriser_clothoides, avec_arp=self.avec_arp,
                charger_qgis=False, tache=self,
            )
            return True
        except Annulation:
            self.erreur = "Calcul de l’axe en plan annulé."
        except (ErreurMoteur, Exception) as e:
            self.erreur = str(e) if isinstance(e, ErreurMoteur) else ("Erreur inattendue :\n" + traceback.format_exc())
        return False

    def finished(self, ok):
        self.rappel(self, ok)


def exporter_axe_plan_recalage(
    r, fmt="landxml", params_arp=None, seuil_ecart=0.20,
    autoriser_clothoides=True, avec_arp_et_rapport=True, charger_qgis=False,
):
    """Exporte l’axe en plan en LandXML 1.2 ou DXF (calcule d’abord si paramètres modifiés)."""
    from .axe_plan import ParametresARP
    from .landxml import (
        ecrire_csv_elements, ecrire_dxf_axe_plan, ecrire_landxml, ecrire_rapport_axe_plan,
    )

    dossier = r["dossier"]
    nom = r.get("route") or "axe"
    scr = r.get("scr_sortie") or "EPSG:2154"
    arp = params_arp or ParametresARP()
    cle_params = (arp.categorie, arp.v85, arp.largeur_voie, arp.nb_voies,
                  round(seuil_ecart, 4), bool(autoriser_clothoides), bool(avec_arp_et_rapport))

    if r.get("plans") and r.get("plans_cles") == cle_params:
        plans = r["plans"]
        resume = r["axe_plan"]
        if charger_qgis:
            _ajouter_axe_plan_au_projet(plans, nom)
    else:
        plans, resume = calculer_axe_plan_recalage(
            r, params_arp=arp, seuil_ecart=seuil_ecart,
            autoriser_clothoides=autoriser_clothoides,
            avec_arp=avec_arp_et_rapport, charger_qgis=charger_qgis,
        )

    os.makedirs(dossier, exist_ok=True)
    exe = outils() if fmt == "dxf" else None
    sorties = {}
    for idx_p, res_plan in enumerate(plans, 1):
        suf = "" if len(plans) == 1 else f"_{idx_p}"
        if avec_arp_et_rapport:
            csv_p = ecrire_csv_elements(os.path.join(dossier, f"elements_axe{suf}.csv"), res_plan)
            html_p = ecrire_rapport_axe_plan(
                os.path.join(dossier, f"rapport_axe_plan{suf}.html"),
                f"{nom}{suf}", res_plan, params_arp=arp,
            )
            sorties.setdefault("csv_elements", csv_p)
            sorties.setdefault("rapport_axe_plan", html_p)
        if fmt == "landxml":
            xml_p = ecrire_landxml(os.path.join(dossier, f"axe_plan{suf}.xml"), f"{nom}{suf}", res_plan)
            sorties.setdefault("landxml", xml_p)
        elif fmt == "dxf":
            dxf_p = ecrire_dxf_axe_plan(
                exe["ogr2ogr"], os.path.join(dossier, f"axe_plan{suf}.dxf"), res_plan, scr=scr,
            )
            sorties.setdefault("dxf_axe_plan", dxf_p)
        else:
            raise ValueError(f"Format inconnu : {fmt}")

    r["sorties"].update(sorties)
    return sorties, resume
