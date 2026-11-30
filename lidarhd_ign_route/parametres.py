"""Paramètres d'une extraction, saisis dans la fenêtre. Module sans dépendance à QGIS."""

from dataclasses import dataclass, field

MODES = {
    "entiere": "Route entière",
    "communes": "Entre deux communes",
    "pr": "Entre deux PR",
    "clics": "Entre deux points cliqués sur la carte",
    "axe": "Mon axe (couche ligne)",
}

# Les 12 classes du LiDAR HD de l'IGN (cahier des charges §15)
CLASSES = {
    1: "Non classé",
    2: "Sol",
    3: "Végétation basse (< 0,5 m)",
    4: "Végétation moyenne (0,5 à 1,5 m)",
    5: "Végétation haute (> 1,5 m)",
    6: "Bâtiment",
    9: "Eau",
    17: "Tablier de pont",
    64: "Sursol pérenne",
    65: "Artefacts",
    66: "Points virtuels (sous les ponts)",
    67: "Divers bâtis",
}
CLASSES_SOL = (2, 66)                      # nuage de sol, base du MNT et des courbes (fixe)
CLASSES_DEFAUT = tuple(c for c in CLASSES if c != 65)     # nuage complet : tout sauf les artefacts
PRESETS = {                                # boutons de la fenêtre pour le nuage complet
    "Tout sauf artefacts": CLASSES_DEFAUT,
    "Tout": tuple(CLASSES),
    "Terrain + ouvrages": (2, 9, 17, 66),
    "Végétation": (3, 4, 5),
    "Bâti": (6, 64, 67),
    "Aucune": (),
}

SCR = {
    "EPSG:2154": "RGF93 v1 / Lambert-93",
    "EPSG:3944": "RGF93 v1 / CC44",
}

LARGEUR_MIN, LARGEUR_MAX = 5, 1000


@dataclass
class Parametres:
    # route
    gestionnaire: str = "Tarn"
    route: str = ""
    mode: str = "entiere"
    commune_debut: str = ""   # code INSEE
    commune_fin: str = ""
    section_debut: str = ""
    pr_debut: str = ""
    abscisse_debut: float = 0.0
    section_fin: str = ""
    pr_fin: str = ""
    abscisse_fin: float = 0.0
    points_clics: list = field(default_factory=list)   # [(x, y), (x, y)] dans le SCR de la carte
    scr_clics: str = ""
    couche_axe: str = ""      # identifiant de couche QGIS
    # corridor
    largeur_gauche: float = 100.0
    largeur_droite: float = 100.0
    marge_extremites: float = 50.0
    # points
    classes: tuple = CLASSES_DEFAUT      # classes du NUAGE COMPLET (le nuage de sol est toujours 2 + 66)
    eclaircir: bool = False
    pas_eclaircissement: float = 1.0
    max_points: int = 0       # > 0 : nuage découpé (sans éclaircir) en fichiers d'au plus ce nombre (CivilCraft : 500 000)
    # sources
    dossier_dalles: str = ""
    # sorties
    dossier_sortie: str = ""
    sortie_nuage: bool = True            # nuage de sol (2 + 66)
    sortie_complet: bool = False         # nuage complet (classes choisies)
    sortie_mnt: bool = True
    pas_mnt: float = 0.5
    sortie_courbes: bool = True
    sortie_kml: bool = False   # axe.kml (Google Earth) en plus, sur option (choix YannFR81)
    equidistance: float = 1.0
    maitresse: float = 5.0
    scr_sortie: str = "EPSG:2154"

    def erreurs(self):
        """Liste des problèmes qui empêchent de lancer (vide = OK)."""
        e = []
        if self.mode not in MODES:
            e.append("Mode de délimitation inconnu.")
        if self.mode != "axe":
            if not self.gestionnaire:
                e.append("Choisis un département.")
            if not self.route:
                e.append("Choisis une route.")
        if self.mode == "communes":
            if not self.commune_debut or not self.commune_fin:
                e.append("Choisis les communes de début et de fin.")
            elif self.commune_debut == self.commune_fin:
                e.append("Les communes de début et de fin sont identiques.")
        if self.mode == "pr":
            if not (self.section_debut and self.pr_debut and self.section_fin and self.pr_fin):
                e.append("Choisis les PR de début et de fin (section et PR).")
            elif (self.section_debut, self.pr_debut, self.abscisse_debut) == (self.section_fin, self.pr_fin, self.abscisse_fin):
                e.append("Les PR de début et de fin sont identiques.")
            if self.abscisse_debut < 0 or self.abscisse_fin < 0:
                e.append("Les abscisses depuis le PR doivent être positives.")
        if self.mode == "clics" and len(self.points_clics) != 2:
            e.append("Clique deux points sur la carte (début et fin).")
        if self.mode == "axe" and not self.couche_axe:
            e.append("Choisis la couche de ton axe.")
        for nom, v in (("gauche", self.largeur_gauche), ("droite", self.largeur_droite)):
            if not LARGEUR_MIN <= v <= LARGEUR_MAX:
                e.append("Largeur %s hors limites (%d à %d m)." % (nom, LARGEUR_MIN, LARGEUR_MAX))
        if self.marge_extremites < 0:
            e.append("La marge aux extrémités doit être positive.")
        if self.sortie_complet and not self.classes:
            e.append("Coche au moins une classe pour le nuage complet.")
        if self.max_points < 0:
            e.append("Le nombre maximal de points doit être positif.")
        if self.eclaircir and self.pas_eclaircissement <= 0:
            e.append("Le pas d’éclaircissement doit être positif.")
        if not (self.sortie_nuage or self.sortie_complet or self.sortie_mnt or self.sortie_courbes):
            e.append("Coche au moins une sortie.")
        if self.sortie_courbes:
            if self.equidistance <= 0:
                e.append("L’équidistance des courbes doit être positive.")
            elif self.maitresse < self.equidistance:
                e.append("L’équidistance des courbes maîtresses doit être ≥ celle des courbes.")
        if not self.dossier_dalles:
            e.append("Choisis le dossier des dalles LiDAR HD téléchargées (l’extension ne télécharge rien).")
        if not self.dossier_sortie:
            e.append("Choisis le dossier de sortie.")
        if self.scr_sortie not in SCR:
            e.append("Système de coordonnées de sortie non géré.")
        return e

    def resume(self):
        """Texte court pour le journal et la confirmation."""
        if self.mode == "axe":
            quoi = "axe de la couche choisie"
        else:
            quoi = "%s (%s)" % (self.route, self.gestionnaire)
        delim = {
            "entiere": "route entière",
            "communes": "de %s à %s" % (self.commune_debut, self.commune_fin),
            "pr": "de %s PR %s + %g à %s PR %s + %g" % (
                self.section_debut, self.pr_debut, self.abscisse_debut,
                self.section_fin, self.pr_fin, self.abscisse_fin),
            "clics": "entre deux points cliqués",
            "axe": "axe utilisateur",
        }.get(self.mode, self.mode)
        if self.largeur_gauche == self.largeur_droite:
            larg = "%g m de part et d’autre" % self.largeur_gauche
        else:
            larg = "%g m à gauche, %g m à droite" % (self.largeur_gauche, self.largeur_droite)
        sorties = [s for s, ok in (
            ("nuage de sol 2+66", self.sortie_nuage),
            ("nuage complet %s" % "+".join(str(c) for c in sorted(self.classes)), self.sortie_complet),
            ("MNT %g m" % self.pas_mnt, self.sortie_mnt),
            ("courbes %g/%g m" % (self.equidistance, self.maitresse), self.sortie_courbes)) if ok]
        return "%s, %s ; corridor %s ; %s ; %s" % (quoi, delim, larg, ", ".join(sorties), self.scr_sortie)
