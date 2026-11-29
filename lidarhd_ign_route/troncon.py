"""Fichier de tronçon (cahier des charges §12). Module sans dépendance à QGIS.

Écrit par le programme de téléchargement, rouvert dans l'extension par « Ouvrir un tronçon… ». Il garde les
CHOIX (département, RD, délimitation, largeur de téléchargement, dalles), jamais de données LiDAR. Texte JSON
lisible au Bloc-notes.
"""

import json
import os
import time

from .rapport import nom_dossier

FORMAT = "lidarhd-ign-route/troncon"
VERSION = 1
DOSSIER = "troncons"          # sous-dossier du dossier des dalles

# champs de parametres.Parametres repris tels quels
CHAMPS = ("gestionnaire", "route", "mode", "commune_debut", "commune_fin", "section_debut", "pr_debut",
          "abscisse_debut", "section_fin", "pr_fin", "abscisse_fin", "points_clics", "scr_clics",
          "marge_extremites")
MODES = ("entiere", "communes", "pr", "clics")


class ErreurTroncon(Exception):
    pass


def nom_troncon(p):
    """Nom de fichier proposé, ex. « D84_PR81-D84-U-4_23+0_a_81-D84-U-4_25+0.json » (clics : daté)."""
    if p.mode == "clics":
        return nom_dossier(p, time.strftime("%Y%m%d-%H%M")) + ".json"
    return nom_dossier(p, "").rstrip("_") + ".json"


def chemin_defaut(dossier_dalles, p):
    return os.path.join(dossier_dalles, DOSSIER, nom_troncon(p))


def contenu(p, largeur, dalles, dossier_dalles="", libelles=None):
    """Dictionnaire du fichier : ``p`` (Parametres), largeur de téléchargement (m), noms des dalles."""
    if p.mode not in MODES:
        raise ErreurTroncon("Mode %r non pris en charge dans un fichier de tronçon." % p.mode)
    return {
        "format": FORMAT,
        "version": VERSION,
        "programme": "LiDAR HD IGN Route — téléchargement (YannFR81)",
        "date": time.strftime("%Y-%m-%d %H:%M"),
        "parametres": {c: _json(getattr(p, c)) for c in CHAMPS},
        "libelles": dict(libelles or {}),          # ex. noms des communes, pour l'affichage
        "largeur_telechargement": float(largeur),
        "dossier_dalles": dossier_dalles,
        "dalles": sorted(dalles),
        "source": "IGN – LiDAR HD (Licence Ouverte Etalab 2.0)",
    }


def ecrire(chemin, donnees):
    os.makedirs(os.path.dirname(os.path.abspath(chemin)), exist_ok=True)
    temp = chemin + ".tmp"
    with open(temp, "w", encoding="utf-8") as f:
        json.dump(donnees, f, ensure_ascii=False, indent=2)
        f.write("\n")
    os.replace(temp, chemin)
    return chemin


def lire(chemin):
    """Dictionnaire validé du fichier (lève ErreurTroncon s'il n'est pas un fichier de tronçon lisible)."""
    try:
        with open(chemin, encoding="utf-8-sig") as f:
            d = json.load(f)
    except (OSError, ValueError) as e:
        raise ErreurTroncon("Fichier de tronçon illisible : %s" % e) from e
    if not isinstance(d, dict) or d.get("format") != FORMAT:
        raise ErreurTroncon("Ce fichier n’est pas un fichier de tronçon LiDAR HD IGN Route.")
    if int(d.get("version", 0)) > VERSION:
        raise ErreurTroncon("Fichier de tronçon d’une version plus récente (%s) : mets l’extension à jour."
                            % d.get("version"))
    par = d.get("parametres") or {}
    if par.get("mode") not in MODES or not par.get("route") or not par.get("gestionnaire"):
        raise ErreurTroncon("Fichier de tronçon incomplet (route, département ou délimitation manquants).")
    return d


def valeurs_parametres(d):
    """Arguments pour parametres.Parametres(**…) tirés d'un fichier lu."""
    par = d["parametres"]
    res = {c: par[c] for c in CHAMPS if c in par}
    if "points_clics" in res:
        res["points_clics"] = [tuple(pt) for pt in res["points_clics"] or []]
    for c in ("abscisse_debut", "abscisse_fin", "marge_extremites"):
        if c in res:
            res[c] = float(res[c])
    return res


def _json(v):
    if isinstance(v, tuple):
        return [_json(x) for x in v]
    if isinstance(v, list):
        return [_json(x) for x in v]
    return v
