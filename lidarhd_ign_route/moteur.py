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
from .compat import enum, fetch_qgis
from .dalles import (
    eclaircir_plus_bas, ecrire_json, ecrire_liens, emprise_dalle, pipeline_dalle, pipeline_decoupe, pipeline_fusion,
    repartir,
)
from .geoplateforme import ErreurGeoplateforme, Geoplateforme, cle_section
from .rapport import html_rapport, nom_dossier

L93 = "EPSG:2154"
TOLERANCE_PR = 15.0       # m : au-delà, alerte (cahier des charges §2)
TOLERANCE_POINT = 100.0   # m : au-delà, erreur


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
    return {n: trouver(n) for n in ("pdal", "pdal_wrench", "gdalwarp", "gdal_contour", "gdalbuildvrt",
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
def _coords(geom):
    """Lignes [(x, y)] d'une géométrie GeoJSON LineString / MultiLineString."""
    if not geom:
        return []
    if geom["type"] == "LineString":
        return [[tuple(c[:2]) for c in geom["coordinates"]]]
    if geom["type"] == "MultiLineString":
        return [[tuple(c[:2]) for c in partie] for partie in geom["coordinates"]]
    return []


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


# ----------------------------------------------------------------------------------------------- axe
def construire_axe(p, gp, entrees, alertes):
    """Polylignes de l'axe en Lambert 93, et l'information « ordonné » (une seule ligne de début à fin)."""
    if p.mode == "axe":
        lignes = entrees["axe"]
        if len(lignes) > 1 and p.largeur_gauche != p.largeur_droite:
            g = A.Graphe(lignes)
            lignes = [g.chemin_principal()]
            alertes.append("Axe en plusieurs morceaux : chemin principal retenu pour les largeurs gauche/droite.")
        return lignes

    tron = gp.troncons(p.route, p.gestionnaire)
    if not tron:
        raise ErreurMoteur("Aucun tronçon en service trouvé pour %s (%s) dans la BD TOPO." % (p.route, p.gestionnaire))
    lignes_tron = [l for t in tron for l in _coords(t["geom"])]
    graphe = A.Graphe(lignes_tron)
    comps = graphe.composantes()
    if len(comps) > 1 and p.mode == "entiere":
        alertes.append("La route est en %d morceaux non reliés dans la BD TOPO : tous sont couverts par le "
                       "corridor (sauf largeurs gauche/droite : morceau principal seul)." % len(comps))

    if p.mode == "entiere":
        if p.largeur_gauche != p.largeur_droite:
            return [graphe.chemin_principal(comps[0])]
        return lignes_tron

    if p.mode == "communes":
        def noeuds(code):
            res = set()
            for t in tron:
                if code in (t["props"].get("insee_commune_gauche"), t["props"].get("insee_commune_droite")):
                    for l in _coords(t["geom"]):
                        res |= {A._cle(l[0]), A._cle(l[-1])}
            return [n for n in res if n in graphe.coord]
        debut, fin = noeuds(p.commune_debut), noeuds(p.commune_fin)
        if not debut or not fin:
            raise ErreurMoteur("La route ne traverse pas l’une des communes choisies.")
        a = graphe.plus_loin(debut, fin)
        b = graphe.plus_loin(fin, [a])
        return [graphe.chemin(a, b)]

    if p.mode == "pr":
        prs = gp.points_de_repere(p.route, p.gestionnaire)

        def trouver(section, libelle):
            for e in prs:
                pr = e["props"]
                nom = str(pr.get("libelle") or pr.get("numero") or "")   # même repli que geoplateforme.sections_pr
                if pr.get("identifiant_de_section") == section and nom == str(libelle) \
                        and pr.get("type_de_pr") in ("PR", "PR0", "PRF") and e["geom"]:
                    if pr.get("statut") == "Calculé":
                        alertes.append("PR %s de %s : position calculée (non confirmée par le Département)." % (libelle, section))
                    return pr, tuple(e["geom"]["coordinates"][:2])
            raise ErreurMoteur("PR %s introuvable dans la section %s." % (libelle, section))
        pr_a, pa = trouver(p.section_debut, p.pr_debut)
        pr_b, pb = trouver(p.section_fin, p.pr_fin)
        da, db = p.abscisse_debut, p.abscisse_fin
        if (cle_section(p.section_fin), pr_b.get("ordre") or 0) < (cle_section(p.section_debut), pr_a.get("ordre") or 0):
            pa, pb, da, db = pb, pa, db, da
            alertes.append("PR de fin avant le PR de début dans le sens de la route : inversés.")
        ligne, infos = A.troncon_entre_points(graphe, pa, pb, p.marge_extremites, da, db, TOLERANCE_POINT)
        for nom, e in (("début", infos["ecart_a"]), ("fin", infos["ecart_b"])):
            if e > TOLERANCE_PR:
                alertes.append("PR de %s à %.0f m de l’axe BD TOPO (seuil %.0f m) : vérifie la coupe." % (nom, e, TOLERANCE_PR))
        return [ligne]

    if p.mode == "clics":
        pa, pb = entrees["clics"]
        ligne, _ = A.troncon_entre_points(graphe, pa, pb, p.marge_extremites, 0, 0, TOLERANCE_POINT)
        return [ligne]

    raise ErreurMoteur("Mode de délimitation inconnu : %s" % p.mode)


def points_extraction(p, lignes):
    """Points de début et de fin de l'extraction (Lambert 93) avec leur libellé : [(x, y, texte)].

    Modes PR et clics : la ligne porte la marge à chaque bout, les points sont à « marge » mètres des extrémités
    (c'est-à-dire aux PR + abscisses ou aux projetés des clics). Autres modes : extrémités de l'axe s'il est d'un
    seul tenant.
    """
    if len(lignes) != 1 or len(lignes[0]) < 2:
        return []
    ligne = lignes[0]
    total = A.longueur(ligne)
    if p.mode in ("pr", "clics"):
        m = min(p.marge_extremites, total / 2)
        a, b = A.point_a(ligne, m), A.point_a(ligne, total - m)
    else:
        a, b = ligne[0], ligne[-1]
    if p.mode == "pr":
        textes = ("DEBUT %s PR %s+%g" % (p.section_debut, p.pr_debut, p.abscisse_debut),
                  "FIN %s PR %s+%g" % (p.section_fin, p.pr_fin, p.abscisse_fin))
    elif p.mode == "clics":
        textes = ("DEBUT (clic)", "FIN (clic)")
    elif p.mode == "communes":
        textes = ("DEBUT commune %s" % p.commune_debut, "FIN commune %s" % p.commune_fin)
    else:
        textes = ("DEBUT", "FIN")
    return [(a[0], a[1], textes[0]), (b[0], b[1], textes[1])]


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


def exporter_axe_dxf(p, entrees, gp=None):
    """Bouton « Exporter l'axe en DXF » (fil principal, sans extraction) : renvoie (chemin, alertes)."""
    gp = gp or Geoplateforme(fetch_qgis)
    alertes = []
    lignes = construire_axe(p, gp, entrees, alertes)
    poly = corridor(lignes, p.largeur_gauche, p.largeur_droite)
    os.makedirs(p.dossier_sortie, exist_ok=True)
    nom = nom_dossier(p, time.strftime("%Y%m%d-%H%M"))
    chemin = os.path.join(p.dossier_sortie, nom + "_axe.dxf")
    temp = tempfile.mkdtemp(prefix="lidarhd_axe_")
    try:
        ecrire_dxf_axe(outils(), chemin, lignes, points_extraction(p, lignes), poly, p.scr_sortie, temp)
    finally:
        shutil.rmtree(temp, ignore_errors=True)
    return chemin, alertes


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

    besoin_nuage = p.sortie_nuage or ((p.sortie_mnt or p.sortie_courbes) and not p.mnt_ign)
    besoin_mnt = p.sortie_mnt or p.sortie_courbes
    resultat = {"dossier": dossier, "fichiers": fichiers, "alertes": alertes, "stats": stats, "dalles": []}

    manquantes_tot = []
    if besoin_nuage:
        presentes, manquantes = repartir(dalles, p.dossier_dalles, "nuage")
        if manquantes:
            fichiers["liens"] = os.path.join(dossier, "liens_dalles_manquantes.txt")
            ecrire_liens(manquantes, fichiers["liens"], "nuage")
            manquantes_tot += manquantes
    if besoin_mnt and p.mnt_ign:
        presentes_mnt, manquantes_mnt = repartir(dalles, p.dossier_dalles, "mnt")
        if manquantes_mnt:
            fichiers["liens_mnt"] = os.path.join(dossier, "liens_mnt_manquants.txt")
            ecrire_liens(manquantes_mnt, fichiers["liens_mnt"], "mnt")
            manquantes_tot += manquantes_mnt
    if manquantes_tot:
        resultat["statut"] = "dalles_manquantes"
        resultat["manquantes"] = sorted({d["coordonnees_nw"] for d in manquantes_tot})
        resultat["dalles"] = [{k: v for k, v in d.items() if k != "_morceau"} for d in dalles]
        _ecrire_rapport(p, resultat, dossier, t0)
        return resultat

    temp = tempfile.mkdtemp(prefix="lidarhd_", dir=dossier)
    try:
        # 3. nuage de sol, dalle par dalle
        nuage = None
        if besoin_nuage:
            morceaux = []
            for i, (d, chemin) in enumerate(presentes):
                avancer(5 + int(60 * i / len(presentes)), "Dalle %s (%d/%d)" % (d["coordonnees_nw"], i + 1, len(presentes)))
                sortie = os.path.join(temp, "dalle_%s.laz" % d["coordonnees_nw"])
                pipe = pipeline_dalle(chemin, d["_morceau"].asWkt(2), p.classes, sortie, scr)
                lancer([exe["pdal"], "pipeline", ecrire_json(pipe, sortie + ".json")], tache)
                if p.eclaircir:
                    _eclaircir(sortie, p.pas_eclaircissement, scr)
                if os.path.exists(sortie) and nb_points(exe, sortie) > 0:
                    morceaux.append(sortie)
                resultat["dalles"].append(dict({k: v for k, v in d.items() if k != "_morceau"}, fichier=chemin))
            if not morceaux:
                raise ErreurMoteur("Aucun point des classes %s dans le corridor." % "+".join(map(str, p.classes)))
            avancer(66, "Fusion du nuage")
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
            if p.max_points and stats["points"] > p.max_points:
                avancer(72, "Découpage en fichiers de %s points" % "{:,}".format(p.max_points).replace(",", " "))
                fichiers["nuage_decoupe"], decoupe = _decouper(exe, nuage, dossier, temp, p, scr, tache)
                stats["fichiers_decoupe"] = len(decoupe)
                resultat["decoupe"] = [(os.path.basename(f), n) for f, n in decoupe]
            elif p.max_points:
                alertes.append("Le nuage compte déjà moins de %s points : pas de découpage nécessaire."
                               % "{:,}".format(p.max_points).replace(",", " "))
            stats["densite"] = stats["points"] / max(stats["surface_corridor"], 1.0)
            if p.sortie_nuage:
                fichiers["nuage"] = nuage
            if stats["densite"] < 2:
                alertes.append("Densité moyenne faible (%.1f points/m²) : bois ou bâti denses ? Vérifie le MNT." % stats["densite"])
        else:
            resultat["dalles"] = [dict({k: v for k, v in d.items() if k != "_morceau"}) for d in dalles]

        # 4. MNT
        mnt = None
        if besoin_mnt:
            avancer(76, "Calcul du MNT")
            brut = os.path.join(temp, "mnt_brut.tif")
            if p.mnt_ign:
                vrt = os.path.join(temp, "mnt_ign.vrt")
                lancer([exe["gdalbuildvrt"], vrt] + [c for _d, c in presentes_mnt], tache)
                source, opts_srs = vrt, ["-s_srs", L93, "-t_srs", scr, "-r", "bilinear"]
            else:
                lancer([exe["pdal_wrench"], "to_raster_tin", "--input=" + nuage, "--output=" + brut,
                        "--resolution=%g" % p.pas_mnt, "--tile-size=1000", "--threads=4"], tache)
                source, opts_srs = brut, []
            mnt = os.path.join(dossier if p.sortie_mnt else temp, "mnt_%sm.tif" % ("%g" % p.pas_mnt).replace(".", "_"))
            lancer([exe["gdalwarp"], "-overwrite", "-cutline", fichiers["corridor"], "-cl", "corridor",
                    "-crop_to_cutline", "-tap", "-tr", str(p.pas_mnt), str(p.pas_mnt), "-dstnodata", "-9999",
                    "-co", "COMPRESS=DEFLATE", "-co", "TILED=YES"] + opts_srs + [source, mnt], tache)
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


def _decouper(exe, nuage, dossier, temp, p, scr, tache):
    """Découpe le nuage complet, SANS éclaircir, en fichiers voisins d'au plus p.max_points points chacun
    (CivilCraft : 500 000 par import) avec filters.chipper. Renvoie (dossier, [(fichier, points)])."""
    sous = os.path.join(dossier, "nuage_decoupe_%dk" % (p.max_points // 1000))
    os.makedirs(sous, exist_ok=True)
    lancer([exe["pdal"], "pipeline", ecrire_json(
        pipeline_decoupe(nuage, os.path.join(sous, "nuage_sol_#.laz"), p.max_points, scr),
        os.path.join(temp, "decoupe.json"))], tache)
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
    for c in couches:
        if c.isValid():
            projet.addMapLayer(c, False)
            groupe.addLayer(c)
    return couches
