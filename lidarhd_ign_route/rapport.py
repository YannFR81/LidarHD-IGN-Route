"""Rapport HTML d'une extraction. Module sans dépendance à QGIS."""

import html
import os

GENERATEUR = "LiDAR HD IGN Route (YannFR81)"


def _e(x):
    return html.escape(str(x if x is not None else ""))


def nom_dossier(p, horodatage):
    """Nom du dossier de sortie, ex. « D84_PR81-D84-U-1_5+200_a_81-D84-U-2_12+0_20261128-0130 »."""
    route = p.route or "axe"
    if p.mode == "pr":
        quoi = "PR%s_%s+%g_a_%s_%s+%g" % (p.section_debut, p.pr_debut, p.abscisse_debut,
                                        p.section_fin, p.pr_fin, p.abscisse_fin)
    elif p.mode == "communes":
        quoi = "%s_a_%s" % (p.commune_debut, p.commune_fin)
    else:
        quoi = {"entiere": "entiere", "clics": "clics", "axe": "axe"}.get(p.mode, p.mode)
    brut = "%s_%s_%s" % (route, quoi, horodatage)
    return "".join(c if c.isalnum() or c in "+-_." else "_" for c in brut)


def html_rapport(p, r):
    """r : dictionnaire produit par le moteur (stats, dalles, fichiers, alertes)."""
    s = r.get("stats", {})
    lignes = [
        "<!doctype html><html lang='fr'><head><meta charset='utf-8'>",
        "<title>Rapport %s</title>" % _e(p.route or "axe"),
        "<style>body{font-family:Segoe UI,Arial,sans-serif;margin:24px;max-width:960px;color:#222}"
        "table{border-collapse:collapse;margin:8px 0 18px}td,th{border:1px solid #ccc;padding:4px 8px;text-align:left}"
        "th{background:#eef3ee}.alerte{color:#9a3c00}.note{color:#555;font-size:90%}</style></head><body>",
        "<h1>Extraction LiDAR HD — %s</h1>" % _e(p.resume()),
        "<h2>Résultat</h2><table>",
    ]
    for cle, texte, fmt in (
        ("longueur_axe", "Longueur de l’axe", "%.0f m"),
        ("surface_corridor", "Surface du corridor", "%.2f ha"),
        ("points", "Points du nuage de sol (2 + 66)", "{:,}"),
        ("densite", "Densité moyenne du sol", "%.1f points/m²"),
        ("fichiers_decoupe", "Nuage de sol découpé (CivilCraft) en", "%d fichiers"),
        ("points_complet", "Points du nuage complet", "{:,}"),
        ("fichiers_decoupe_complet", "Nuage complet découpé (CivilCraft) en", "%d fichiers"),
        ("duree", "Durée du calcul", "%.0f s"),
    ):
        if s.get(cle) is not None:
            v = s[cle] / 10000.0 if cle == "surface_corridor" else s[cle]
            txt = fmt.format(v).replace(",", " ") if fmt.startswith("{") else fmt % v
            lignes.append("<tr><th>%s</th><td>%s</td></tr>" % (texte, _e(txt)))
    lignes.append("</table>")

    if r.get("alertes"):
        lignes.append("<h2>Points d’attention</h2><ul>")
        lignes += ["<li class='alerte'>%s</li>" % _e(a) for a in r["alertes"]]
        lignes.append("</ul>")

    if r.get("classes_complet"):
        from .parametres import CLASSES
        total = sum(r["classes_complet"].values()) or 1
        lignes.append("<h2>Nuage complet : points par classe</h2><table>"
                      "<tr><th>Classe</th><th>Points</th><th>Part</th></tr>")
        lignes += ["<tr><td>%d — %s</td><td>%s</td><td>%s</td></tr>" % (
            c, _e(CLASSES.get(c, "?")), _e("{:,}".format(n).replace(",", " ")),
            _e(("%.1f %%" % (100.0 * n / total)).replace(".", ",")))
            for c, n in sorted(r["classes_complet"].items())]
        lignes.append("</table>")

    for cle, titre in (("decoupe", "Nuage de sol découpé pour CivilCraft (sans éclaircissement)"),
                       ("decoupe_complet", "Nuage complet découpé pour CivilCraft")):
        if r.get(cle):
            lignes.append("<h2>%s</h2><table><tr><th>Fichier</th><th>Points</th></tr>" % _e(titre))
            lignes += ["<tr><td>%s</td><td>%s</td></tr>" % (_e(f), _e("{:,}".format(n).replace(",", " ")))
                       for f, n in r[cle]]
            lignes.append("</table>")

    if r.get("dalles"):
        lignes.append("<h2>Dalles LiDAR HD utilisées</h2><table><tr><th>Dalle</th><th>Vol</th>"
                      "<th>Édition</th><th>Classement</th><th>Points (dalle)</th><th>Fichier</th></tr>")
        for d in r["dalles"]:
            lignes.append("<tr><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td></tr>" % (
                _e(d.get("coordonnees_nw")), _e((d.get("date_debut_acquisition") or "").rstrip("Z")),
                _e((d.get("date_edition") or "").rstrip("Z")), _e(d.get("procede_classement")),
                _e("{:,}".format(d["nombre_points"]).replace(",", " ") if d.get("nombre_points") else ""),
                _e(os.path.basename(d.get("fichier", "")))))
        lignes.append("</table>")

    if r.get("fichiers"):
        lignes.append("<h2>Fichiers produits</h2><ul>")
        lignes += ["<li>%s : %s</li>" % (_e(k), _e(os.path.basename(v))) for k, v in r["fichiers"].items() if v]
        lignes.append("</ul>")

    lignes.append(
        "<p class='note'>Classement IGN automatique non contrôlé (procédés IGN_AUTO_*) : à vérifier sur profils "
        "avant usage en conception. Le MNT est une grille interpolée : les ruptures nettes (bordures, fil d’eau) "
        "sont adoucies. Altitudes NGF-IGN69. Source : IGN – LiDAR HD, BD TOPO, Licence Ouverte Etalab 2.0. "
        "Généré par %s.</p></body></html>" % _e(GENERATEUR))
    return "\n".join(lignes)
