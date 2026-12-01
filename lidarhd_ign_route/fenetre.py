"""Fenêtre principale de l'extension (construite en code, compatible QGIS 3 et 4)."""

import os

from qgis.core import (
    QgsApplication, QgsCoordinateReferenceSystem, QgsCoordinateTransform, QgsProject, QgsRectangle, QgsSettings,
)
from qgis.gui import QgsFileWidget, QgsMapLayerComboBox
from qgis.PyQt.QtCore import Qt
from qgis.PyQt.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFileDialog, QFormLayout, QGroupBox,
    QGridLayout, QHBoxLayout, QLabel, QMessageBox, QProgressBar, QPushButton, QRadioButton, QTabWidget, QVBoxLayout,
    QWidget,
)

from .compat import enum, fetch_qgis, filtre_couches_lignes
from .fonds import FONDS, ajouter_fond
from .geoplateforme import ErreurGeoplateforme, Geoplateforme
from .parametres import CLASSES, CLASSES_DEFAUT, LARGEUR_MAX, LARGEUR_MIN, MODES, PRESETS, SCR, Parametres

CLE = "lidarhd_ign_route/"


def _spin(mini, maxi, valeur, pas=1.0, decimales=0, suffixe=" m"):
    s = QDoubleSpinBox()
    s.setRange(mini, maxi)
    s.setDecimals(decimales)
    s.setSingleStep(pas)
    s.setValue(valeur)
    s.setSuffix(suffixe)
    return s


class FenetreLidarRoute(QDialog):
    def __init__(self, iface, parent=None):
        super().__init__(parent or iface.mainWindow())
        self.iface = iface
        self.gp = Geoplateforme(fetch_qgis)
        self.troncon = None         # fichier de tronçon lu (troncon.lire)
        self.chemin_troncon = ""
        self.dernier_recalage = None
        self.setWindowTitle("LiDAR HD IGN Route")
        self.setMinimumWidth(520)

        onglets = QTabWidget()
        onglets.addTab(self._onglet_route(), "Tronçon")
        onglets.addTab(self._onglet_corridor(), "Corridor et points")
        onglets.addTab(self._onglet_sorties(), "Sources et sorties")
        onglets.addTab(self._onglet_recalage(), "Recalage de l’axe")

        self.message = QLabel()
        self.message.setWordWrap(True)
        boutons = QDialogButtonBox()
        self.bouton_lancer = boutons.addButton("Lancer", enum(QDialogButtonBox, "ButtonRole", "AcceptRole"))
        boutons.addButton(enum(QDialogButtonBox, "StandardButton", "Close"))
        boutons.accepted.connect(self.lancer)
        boutons.rejected.connect(self.reject)

        self.tache = None
        self.barre = QProgressBar()
        self.barre.setTextVisible(True)
        self.barre.hide()
        self.bouton_annuler = QPushButton("Annuler l’extraction")
        self.bouton_annuler.clicked.connect(self._annuler)
        self.bouton_annuler.hide()
        ligne_barre = QHBoxLayout()
        ligne_barre.addWidget(self.barre, 1)
        ligne_barre.addWidget(self.bouton_annuler)

        lay = QVBoxLayout(self)
        lay.addWidget(onglets)
        lay.addWidget(self.message)
        lay.addLayout(ligne_barre)
        lay.addWidget(boutons)

        self._restaurer()
        self._maj_largeurs()
        self._maj_sorties()

    # ------------------------------------------------------------------ construction
    def _onglet_route(self):
        """Tronçon à découper : fichier du programme de téléchargement, ou axe d'une couche du projet.

        Le choix du département, de la route et de la délimitation se fait dans le programme de téléchargement
        (cahier des charges §14) : l'extension ne fait que découper les dalles déjà téléchargées.
        """
        w = QWidget()
        v = QVBoxLayout(w)

        g = QGroupBox("Tronçon à découper")
        f = QFormLayout(g)
        self.rb_troncon = QRadioButton("Fichier de tronçon du programme de téléchargement")
        self.rb_axe = QRadioButton("Mon axe (couche ligne du projet, ex. export COVADIS)")
        self.rb_troncon.setChecked(True)
        f.addRow(self.rb_troncon)
        ligne = QHBoxLayout()
        bt_troncon = QPushButton("Ouvrir un tronçon…")
        bt_troncon.setToolTip("Fichier .json écrit par le programme de téléchargement (dossier « troncons » du "
                              "dossier des dalles) : route, délimitation et dalles téléchargées")
        bt_troncon.clicked.connect(lambda: self.ouvrir_troncon())
        ligne.addWidget(bt_troncon)
        ligne.addStretch()
        f.addRow(ligne)
        self.lab_troncon = QLabel("Aucun tronçon ouvert. Choisis la route et télécharge ses dalles avec le "
                                  "programme de téléchargement, puis ouvre ici son fichier de tronçon.")
        self.lab_troncon.setWordWrap(True)
        f.addRow(self.lab_troncon)
        f.addRow(self.rb_axe)
        self.cb_couche = QgsMapLayerComboBox()
        self.cb_couche.setFilters(filtre_couches_lignes())
        self.cb_couche.setAllowEmptyLayer(True)
        f.addRow("Couche de l’axe", self.cb_couche)
        note = QLabel("Si des entités sont sélectionnées, seules celles-ci sont utilisées. Les dalles doivent "
                      "déjà être dans le dossier des dalles ; s’il en manque, leurs liens sont écrits pour le "
                      "programme de téléchargement.")
        note.setWordWrap(True)
        f.addRow(note)
        self.rb_troncon.toggled.connect(self._source_changee)
        v.addWidget(g)

        g = QGroupBox("Carte")
        f = QFormLayout(g)
        ligne = QHBoxLayout()
        self.cb_fond = QComboBox()
        for cle, (nom, _uri, _f) in FONDS.items():
            self.cb_fond.addItem(nom, cle)
        bt_fond = QPushButton("Ajouter")
        bt_fond.setToolTip("Ajoute ce fond de carte sous les couches du projet, pour se repérer")
        bt_fond.clicked.connect(self._ajouter_fond)
        ligne.addWidget(self.cb_fond, 1)
        ligne.addWidget(bt_fond)
        f.addRow("Fond de carte", ligne)
        bt_voir = QPushButton("Voir le tronçon et ses dalles sur la carte")
        bt_voir.setToolTip("Axe (rouge), corridor et grille des dalles du tronçon (vert : dans le dossier, "
                           "rouge : à télécharger) ; les dalles pas encore publiées par l’IGN sont signalées "
                           "dans le message")
        bt_voir.clicked.connect(self.voir_troncon)
        f.addRow(bt_voir)
        v.addWidget(g)
        v.addStretch()
        self._source_changee()
        return w

    def _onglet_corridor(self):
        w = QWidget()
        v = QVBoxLayout(w)

        g = QGroupBox("Corridor")
        f = QFormLayout(g)
        self.sp_largeur = _spin(LARGEUR_MIN, LARGEUR_MAX, 100)
        self.sp_largeur.setToolTip("Largeur de part et d’autre de l’axe")
        self.ck_asym = QCheckBox("Largeurs différentes à gauche et à droite")
        self.sp_gauche = _spin(LARGEUR_MIN, LARGEUR_MAX, 100)
        self.sp_droite = _spin(LARGEUR_MIN, LARGEUR_MAX, 100)
        self.ck_asym.toggled.connect(self._maj_largeurs)
        self.sp_marge = _spin(0, 1000, 50)
        f.addRow("Largeur de part et d’autre", self.sp_largeur)
        f.addRow(self.ck_asym)
        f.addRow("À gauche (sens de l’axe)", self.sp_gauche)
        f.addRow("À droite (sens de l’axe)", self.sp_droite)
        f.addRow("Marge aux extrémités", self.sp_marge)
        self.lab_estimation = QLabel("Longueur, surface et nombre de points : affichés après l’extraction.")
        self.lab_estimation.setWordWrap(True)
        f.addRow(self.lab_estimation)
        v.addWidget(g)

        g = QGroupBox("Nuages de points")
        f = QFormLayout(g)
        note = QLabel("Le nuage de sol garde toujours les classes 2 (sol) et 66 (points virtuels sous les ponts) ; "
                      "le MNT et les courbes en sont tirés. Les classes ci-dessous servent au nuage complet "
                      "(case « Nuage complet » de l’onglet Sources et sorties).")
        note.setWordWrap(True)
        f.addRow(note)
        ligne = QHBoxLayout()
        ligne.addWidget(QLabel("Nuage complet :"))
        for nom_preset, classes_preset in PRESETS.items():
            bt = QPushButton(nom_preset)
            bt.setToolTip("Coche : %s" % (", ".join("%d %s" % (c, CLASSES[c]) for c in classes_preset) or "aucune classe"))
            bt.clicked.connect(lambda _c=False, cl=classes_preset: self._appliquer_classes(cl))
            ligne.addWidget(bt)
        ligne.addStretch()
        f.addRow(ligne)
        grille = QGridLayout()
        self.ck_classes = {}
        for i, (num, nom) in enumerate(CLASSES.items()):
            ck = QCheckBox("%d — %s" % (num, nom))
            ck.setChecked(num in CLASSES_DEFAUT)
            self.ck_classes[num] = ck
            grille.addWidget(ck, i % 6, i // 6)
        f.addRow(grille)
        ligne = QHBoxLayout()
        self.ck_eclaircir = QCheckBox("Éclaircir le nuage de sol : un point (le plus bas) par maille de")
        self.sp_pas = _spin(0.1, 50, 1.0, 0.1, 1)
        self.ck_eclaircir.toggled.connect(self.sp_pas.setEnabled)
        self.sp_pas.setEnabled(False)
        ligne.addWidget(self.ck_eclaircir)
        ligne.addWidget(self.sp_pas)
        ligne.addStretch()
        f.addRow(ligne)
        ligne = QHBoxLayout()
        self.ck_limite = QCheckBox("Découper aussi les nuages en fichiers de")
        self.sp_limite = QDoubleSpinBox()
        self.sp_limite.setRange(10000, 50000000)
        self.sp_limite.setDecimals(0)
        self.sp_limite.setSingleStep(100000)
        self.sp_limite.setGroupSeparatorShown(True)
        self.sp_limite.setValue(500000)
        self.sp_limite.setSuffix(" points au plus")
        self.ck_limite.setToolTip("Pour CivilCraft (500 000 points au plus par import) : chaque nuage produit est "
                                  "découpé, sans enlever aucun point, en fichiers voisins (dossiers "
                                  "nuage_sol_decoupe_500k et nuage_complet_decoupe_500k) ; les nuages entiers et le "
                                  "MNT sont conservés.")
        self.ck_limite.toggled.connect(self.sp_limite.setEnabled)
        self.sp_limite.setEnabled(False)
        ligne.addWidget(self.ck_limite)
        ligne.addWidget(self.sp_limite)
        ligne.addWidget(QLabel("(CivilCraft : 500 000)"))
        ligne.addStretch()
        f.addRow(ligne)
        v.addWidget(g)
        v.addStretch()
        return w

    def _onglet_sorties(self):
        w = QWidget()
        v = QVBoxLayout(w)

        g = QGroupBox("Sources")
        f = QFormLayout(g)
        self.fw_dalles = QgsFileWidget()
        self.fw_dalles.setStorageMode(enum(QgsFileWidget, "StorageMode", "GetDirectory"))
        self.fw_dalles.setToolTip("Dossier des dalles .copc.laz déjà téléchargées (sous-dossiers compris). "
                                  "L’extension ne télécharge rien : s’il en manque, elle écrit leurs liens.")
        f.addRow("Dalles locales", self.fw_dalles)
        v.addWidget(g)

        g = QGroupBox("Sorties")
        f = QFormLayout(g)
        self.fw_sortie = QgsFileWidget()
        self.fw_sortie.setStorageMode(enum(QgsFileWidget, "StorageMode", "GetDirectory"))
        f.addRow("Dossier de sortie", self.fw_sortie)

        self.ck_nuage = QCheckBox("Nuage de sol, classes 2 + 66 (LAZ)")
        f.addRow(self.ck_nuage)
        self.ck_complet = QCheckBox("Nuage complet, classes cochées dans l’onglet Corridor et points (LAZ)")
        self.ck_complet.setToolTip("Toute la classification choisie (végétation, bâti…) dans nuage_complet.laz ; "
                                   "environ 2 à 3 fois plus de points que le sol seul")
        f.addRow(self.ck_complet)
        ligne = QHBoxLayout()
        self.ck_mnt = QCheckBox("MNT (GeoTIFF), pas de")
        self.cb_pas_mnt = QComboBox()
        for p in (0.5, 1.0, 2.0):
            self.cb_pas_mnt.addItem(("%g m" % p).replace(".", ","), p)
        ligne.addWidget(self.ck_mnt)
        ligne.addWidget(self.cb_pas_mnt)
        ligne.addStretch()
        f.addRow(ligne)
        ligne = QHBoxLayout()
        self.ck_courbes = QCheckBox("Courbes de niveau tous les")
        self.sp_equi = _spin(0.1, 100, 1.0, 0.5, 1)
        self.sp_maitresse = _spin(0.1, 500, 5.0, 1, 1)
        ligne.addWidget(self.ck_courbes)
        ligne.addWidget(self.sp_equi)
        ligne.addWidget(QLabel("maîtresses"))
        ligne.addWidget(self.sp_maitresse)
        ligne.addStretch()
        f.addRow(ligne)
        for ck in (self.ck_nuage, self.ck_mnt, self.ck_courbes):
            ck.setChecked(True)
            ck.toggled.connect(self._maj_sorties)
        self.ck_kml = QCheckBox("Axe en KML (Google Earth)")
        self.ck_kml.setToolTip("Écrit aussi axe.kml (axe, points de début et de fin, corridor, en longitude / "
                               "latitude WGS84) dans le dossier de l’extraction")
        f.addRow(self.ck_kml)

        self.cb_scr = QComboBox()
        for code, nom in SCR.items():
            self.cb_scr.addItem("%s (%s)" % (nom, code), code)
        f.addRow("Système de coordonnées", self.cb_scr)
        note = QLabel("Altitudes NGF-IGN69, celles des dalles. Axe (GPKG + DXF avec les points de début et de fin), "
                      "corridor et rapport sont toujours produits.")
        note.setWordWrap(True)
        f.addRow(note)
        ligne = QHBoxLayout()
        bt_axe = QPushButton("Exporter seulement l’axe en DXF")
        bt_axe.setToolTip("Sans extraction : axe du tronçon choisi, points de début et de fin, contour du corridor, "
                          "dans le système de coordonnées choisi ci-dessus ; fichier écrit dans le dossier de sortie.")
        bt_axe.clicked.connect(lambda: self._exporter_axe("dxf"))
        bt_kml = QPushButton("… en KML (Google Earth)")
        bt_kml.setToolTip("Sans extraction : axe, points de début et de fin et corridor en KML (longitude / latitude "
                          "WGS84), à ouvrir dans Google Earth ; fichier écrit dans le dossier de sortie.")
        bt_kml.clicked.connect(lambda: self._exporter_axe("kml"))
        ligne.addWidget(bt_axe, 1)
        ligne.addWidget(bt_kml, 1)
        f.addRow(ligne)
        v.addWidget(g)
        v.addStretch()
        return w

    def _onglet_recalage(self):
        """Recalage de l'axe BD TOPO sur l'ortho 20 cm et exports COVADIS (KML, DXF, LandXML 1.2)."""
        w = QWidget()
        v = QVBoxLayout(w)

        # --- Bloc 1 : Recalage ortho ---
        g = QGroupBox("1. Recalage sur l’ortho HR 20 cm (IGN Géoplateforme)")
        f = QFormLayout(g)

        self.sp_pas_recalage = _spin(5.0, 50.0, 10.0, pas=5.0, decimales=0, suffixe=" m")
        self.sp_pas_recalage.setToolTip("Distance entre deux profils transversaux de contrôle (10 m par défaut).")
        f.addRow("Pas des profils", self.sp_pas_recalage)

        self.sp_largeur_recalage = _spin(0.0, 20.0, 0.0, pas=1.0, decimales=1, suffixe=" m")
        self.sp_largeur_recalage.setSpecialValueText("Automatique (BD TOPO)")
        self.sp_largeur_recalage.setToolTip(
            "Demi-largeur de recherche de part et d’autre de l’axe BD TOPO "
            "(0 = automatique : ± 3 × précision planimétrique, entre 6 et 15 m)."
        )
        f.addRow("Demi-largeur de recherche", self.sp_largeur_recalage)

        self.ck_recaler_qgis = QCheckBox("Afficher les couches de contrôle dans QGIS (BD TOPO, recalé, douteux)")
        self.ck_recaler_qgis.setChecked(True)
        f.addRow(self.ck_recaler_qgis)

        self.bouton_recaler = QPushButton("Recaler l’axe")
        self.bouton_recaler.setToolTip(
            "Lit les tuiles d’ortho 20 cm en mémoire (jamais enregistrées sur disque) et garde le résultat prêt pour les exports."
        )
        self.bouton_recaler.clicked.connect(self._lancer_recalage)
        f.addRow(self.bouton_recaler)

        self.lab_etat_recalage = QLabel("Aucun recalage en mémoire — lancez d’abord « Recaler l’axe ».")
        self.lab_etat_recalage.setWordWrap(True)
        f.addRow(self.lab_etat_recalage)
        v.addWidget(g)

        # --- Bloc 2 : Export de l'axe recalé brut ---
        self.grp_export_brut = QGroupBox("2. Export de l’axe recalé brut (polyligne)")
        fb = QFormLayout(self.grp_export_brut)

        self.ck_rec_inclure_bd = QCheckBox("Inclure l’axe BD TOPO et les points non recalés")
        self.ck_rec_inclure_bd.setChecked(True)
        fb.addRow(self.ck_rec_inclure_bd)

        self.ck_rec_rapport = QCheckBox("Générer le rapport HTML et le CSV des décalages")
        self.ck_rec_rapport.setChecked(True)
        fb.addRow(self.ck_rec_rapport)

        hb_brut = QHBoxLayout()
        self.bouton_kml_recale = QPushButton("Exporter KML recalé")
        self.bouton_kml_recale.setToolTip("Exporte l’axe recalé en KML (WGS84, compatible cartes.gouv.fr).")
        self.bouton_kml_recale.clicked.connect(lambda: self._exporter_recalage_brut("kml"))
        self.bouton_dxf_recale = QPushButton("Exporter DXF recalé")
        self.bouton_dxf_recale.setToolTip("Exporte l’axe recalé en DXF (calques AXE_RECALE, POINTS_RECALES...).")
        self.bouton_dxf_recale.clicked.connect(lambda: self._exporter_recalage_brut("dxf"))
        hb_brut.addWidget(self.bouton_kml_recale)
        hb_brut.addWidget(self.bouton_dxf_recale)
        fb.addRow(hb_brut)
        self.grp_export_brut.setEnabled(False)
        v.addWidget(self.grp_export_brut)

        # --- Bloc 3 : Axe en plan et normes ARP 2022 (COVADIS) ---
        self.grp_export_plan = QGroupBox("3. Axe en plan (droites, arcs, clothoïdes) et normes ARP — COVADIS")
        fp = QFormLayout(self.grp_export_plan)

        self.cb_cat_arp = QComboBox()
        self.cb_cat_arp.addItem("R1 — Relief faible (80 / 90 km/h)", "R1")
        self.cb_cat_arp.addItem("R2 — Relief vallonné", "R2")
        self.cb_cat_arp.addItem("A110 — Artère interurbaine 110 km/h", "A110")
        self.cb_cat_arp.setToolTip("Catégorie ARP (Cerema 2022) utilisée pour le diagnostic géométrique.")
        fp.addRow("Catégorie ARP", self.cb_cat_arp)

        hb_v = QHBoxLayout()
        self.sp_v85 = _spin(50.0, 130.0, 90.0, pas=10.0, decimales=0, suffixe=" km/h")
        self.sp_larg_voie = _spin(2.5, 5.0, 3.5, pas=0.25, decimales=2, suffixe=" m")
        self.sp_nb_voies = _spin(1.0, 6.0, 2.0, pas=1.0, decimales=0, suffixe=" voie(s)")
        hb_v.addWidget(self.sp_v85)
        hb_v.addWidget(self.sp_larg_voie)
        hb_v.addWidget(self.sp_nb_voies)
        fp.addRow("V85 / Chaussée", hb_v)

        self.sp_tol_plan = _spin(0.05, 0.50, 0.20, pas=0.05, decimales=2, suffixe=" m")
        self.sp_tol_plan.setToolTip("Écart maximal autorisé entre l’axe en plan lissé et les points recalés (0,20 m par défaut).")
        fp.addRow("Tolérance d’écart max", self.sp_tol_plan)

        self.ck_clothoides = QCheckBox("Autoriser les clothoïdes de raccordement")
        self.ck_clothoides.setChecked(True)
        fp.addRow(self.ck_clothoides)

        self.ck_arp_rapport = QCheckBox("Contrôler selon l’ARP 2022 et écrire le rapport HTML + CSV")
        self.ck_arp_rapport.setChecked(True)
        fp.addRow(self.ck_arp_rapport)

        self.ck_plan_qgis = QCheckBox("Charger l’axe en plan dans QGIS")
        self.ck_plan_qgis.setChecked(True)
        fp.addRow(self.ck_plan_qgis)

        self.bouton_calc_plan = QPushButton("Calculer et prévisualiser l’axe en plan")
        self.bouton_calc_plan.setToolTip(
            "Calcule l’axe en plan (droites, arcs, clothoïdes) et le contrôle ARP 2022, puis l’affiche dans QGIS."
        )
        self.bouton_calc_plan.clicked.connect(self._calculer_axe_plan)
        fp.addRow(self.bouton_calc_plan)

        self.lab_etat_plan = QLabel("Axe en plan non calculé.")
        self.lab_etat_plan.setWordWrap(True)
        fp.addRow(self.lab_etat_plan)

        hb_plan = QHBoxLayout()
        self.bouton_landxml = QPushButton("Exporter LandXML 1.2 (COVADIS)")
        self.bouton_landxml.setToolTip("Exporte l’axe en plan (Line / Curve / Spiral) en LandXML 1.2 pour COVADIS.")
        self.bouton_landxml.clicked.connect(lambda: self._exporter_axe_plan("landxml"))
        self.bouton_dxf_plan = QPushButton("Exporter DXF axe en plan")
        self.bouton_dxf_plan.setToolTip("Exporte l’axe en plan lissé en DXF (calque AXE_PLAN).")
        self.bouton_dxf_plan.clicked.connect(lambda: self._exporter_axe_plan("dxf"))
        hb_plan.addWidget(self.bouton_landxml)
        hb_plan.addWidget(self.bouton_dxf_plan)
        fp.addRow(hb_plan)
        self.grp_export_plan.setEnabled(False)
        v.addWidget(self.grp_export_plan)

        v.addStretch()
        return w

    # ------------------------------------------------------------------ comportements
    def _maj_largeurs(self):
        asym = self.ck_asym.isChecked()
        self.sp_largeur.setEnabled(not asym)
        self.sp_gauche.setEnabled(asym)
        self.sp_droite.setEnabled(asym)
        if not asym:
            self.sp_gauche.setValue(self.sp_largeur.value())
            self.sp_droite.setValue(self.sp_largeur.value())

    def _maj_sorties(self):
        self.cb_pas_mnt.setEnabled(self.ck_mnt.isChecked())
        self.sp_equi.setEnabled(self.ck_courbes.isChecked())
        self.sp_maitresse.setEnabled(self.ck_courbes.isChecked())

    def _info(self, texte, erreur=False):
        self.message.setStyleSheet("color: #b00020;" if erreur else "")
        self.message.setText(texte)

    def _attente(self, fn, *args):
        """Appel réseau avec curseur d'attente ; renvoie None et affiche l'erreur en cas d'échec."""
        QApplication.setOverrideCursor(enum(Qt, "CursorShape", "WaitCursor"))
        try:
            return fn(*args)
        except ErreurGeoplateforme as e:
            self._info(str(e), erreur=True)
            return None
        finally:
            QApplication.restoreOverrideCursor()

    def _source_changee(self, *_args):
        self.cb_couche.setEnabled(self.rb_axe.isChecked())
        self.lab_troncon.setEnabled(self.rb_troncon.isChecked())

    def _ajouter_fond(self):
        cle = self.cb_fond.currentData()
        if ajouter_fond(cle) is None:
            self._info("Fond « %s » indisponible (réseau ?)." % FONDS[cle][0], erreur=True)
        else:
            self._info("Fond « %s » ajouté sous les couches du projet." % FONDS[cle][0])
            QgsSettings().setValue(CLE + "fond", cle)

    # ------------------------------------------------------------------ fichier de tronçon (§12, §14)
    def ouvrir_troncon(self, chemin=None, silencieux=False):
        """Lit un fichier de tronçon du programme de téléchargement ; renvoie True s'il est utilisable."""
        from . import troncon as T
        if not chemin:
            base = self.fw_dalles.filePath()
            depart = QgsSettings().value(CLE + "dossier_troncons", "") or (
                os.path.join(base, T.DOSSIER) if base else "")
            chemin, _f = QFileDialog.getOpenFileName(self, "Ouvrir un tronçon", depart,
                                                     "Tronçons LiDAR HD (*.json);;Tous les fichiers (*.*)")
            if not chemin:
                return False
        try:
            d = T.lire(chemin)
        except T.ErreurTroncon as e:
            if not silencieux:
                self._info(str(e), erreur=True)
            return False
        self.troncon, self.chemin_troncon = d, chemin
        s = QgsSettings()
        s.setValue(CLE + "dossier_troncons", os.path.dirname(chemin))
        s.setValue(CLE + "troncon", chemin)
        v = T.valeurs_parametres(d)
        # marge du fichier seulement à l'ouverture manuelle : à la réouverture automatique (silencieux), on garde
        # la marge éventuellement réglée dans QGIS (relecture Antigravity #146)
        if "marge_extremites" in v and not silencieux:
            self.sp_marge.setValue(v["marge_extremites"])
        if not self.fw_dalles.filePath() and d.get("dossier_dalles"):
            self.fw_dalles.setFilePath(d["dossier_dalles"])
        self.rb_troncon.setChecked(True)
        texte, alerte = self._resume_troncon()
        if not silencieux:
            self._info(texte, erreur=alerte)
        return True

    def _resume_troncon(self):
        """Texte du tronçon ouvert (route, délimitation, dalles présentes) et vrai s'il y a un problème."""
        from .dalles import dalles_locales
        d = self.troncon
        if not d:
            return "", False
        par = d["parametres"]
        lib = d.get("libelles") or {}
        mode = par.get("mode")
        if mode == "pr":
            delim = "%s PR %s + %g → %s PR %s + %g" % (par.get("section_debut"), par.get("pr_debut"),
                                                     float(par.get("abscisse_debut") or 0), par.get("section_fin"),
                                                     par.get("pr_fin"), float(par.get("abscisse_fin") or 0))
        elif mode == "communes":
            delim = "de %s à %s" % (lib.get("commune_debut") or par.get("commune_debut"),
                                    lib.get("commune_fin") or par.get("commune_fin"))
        else:
            delim = MODES.get(mode, mode).lower()
        dossier = self.fw_dalles.filePath() or d.get("dossier_dalles", "")
        attendues = d.get("dalles") or []
        locales = dalles_locales(dossier)
        manquantes = [n for n in attendues if n not in locales]
        largeur_t = float(d.get("largeur_telechargement") or 0)
        largeur = self._largeur_max()
        lignes = ["%s (%s) — %s" % (par.get("route"), par.get("gestionnaire"), delim),
                  "Téléchargé le %s, %g m de chaque côté de l’axe ; fichier : %s"
                  % (d.get("date", "?"), largeur_t, os.path.basename(self.chemin_troncon))]
        if manquantes:
            lignes.append("%d dalle(s) sur %d absente(s) de %s : %s%s. Relance le programme de téléchargement."
                          % (len(manquantes), len(attendues), dossier, ", ".join(manquantes[:8]),
                             "…" if len(manquantes) > 8 else ""))
        elif attendues:
            lignes.append(("La dalle du tronçon est dans %s." % dossier) if len(attendues) == 1 else
                          "Les %d dalles du tronçon sont dans %s." % (len(attendues), dossier))
        trop_large = bool(largeur_t) and largeur > largeur_t
        if trop_large:
            lignes.append("Attention : corridor de %g m, plus large que les %g m téléchargés : des dalles "
                          "pourront manquer." % (largeur, largeur_t))
        texte = "\n".join(lignes)
        self.lab_troncon.setText(texte)
        return "Tronçon ouvert : " + texte, bool(manquantes) or trop_large

    def _largeur_max(self):
        if self.ck_asym.isChecked():
            return max(self.sp_gauche.value(), self.sp_droite.value())
        return self.sp_largeur.value()

    def voir_troncon(self):
        """Dessine l'axe, le corridor et la grille des dalles du tronçon choisi, et cadre la carte dessus."""
        from qgis.core import QgsFeature, QgsFillSymbol, QgsLineSymbol, QgsSingleSymbolRenderer, QgsVectorLayer
        from . import couche_dalles
        from .axe import ErreurAxe
        from .dalles import blocs, dalles_proches
        from .moteur import ErreurMoteur, construire_axe, corridor, ligne_qgs, preparer_entrees
        if self._rien_de_choisi():
            return
        p = self.lire_parametres()
        QApplication.setOverrideCursor(enum(Qt, "CursorShape", "WaitCursor"))
        try:
            alertes = []
            lignes = construire_axe(p, self.gp, preparer_entrees(p), alertes)
            poly = corridor(lignes, p.largeur_gauche, p.largeur_droite)
            noms = dalles_proches(lignes, max(p.largeur_gauche, p.largeur_droite))
            meta = []
            for bb, membres in blocs(noms):
                meta += [m for m in self.gp.dalles(bb) if m["coordonnees_nw"] in membres]
        except (ErreurMoteur, ErreurAxe, ErreurGeoplateforme) as e:
            self._info(str(e), erreur=True)
            return
        finally:
            QApplication.restoreOverrideCursor()
        projet = QgsProject.instance()
        for c in list(projet.mapLayers().values()):
            if c.customProperty("lidarhd_ign_route/trace"):
                projet.removeMapLayer(c)
        couche_axe = self.cb_couche.currentLayer() if p.mode == "axe" else None
        titre = p.route or (couche_axe.name() if couche_axe else "mon axe")
        couche_c = QgsVectorLayer("Polygon?crs=EPSG:2154", "Corridor %s (aperçu)" % titre, "memory")
        fc = QgsFeature()
        fc.setGeometry(poly)
        couche_c.dataProvider().addFeatures([fc])
        couche_c.setRenderer(QgsSingleSymbolRenderer(QgsFillSymbol.createSimple(
            {"color": "255,200,0,40", "outline_color": "200,120,0,255", "outline_width": "0.4"})))
        couche_a = QgsVectorLayer("LineString?crs=EPSG:2154", "Axe %s (aperçu)" % titre, "memory")
        entites = []
        for l in lignes:
            if len(l) >= 2:
                fa = QgsFeature()
                fa.setGeometry(ligne_qgs(l))
                entites.append(fa)
        couche_a.dataProvider().addFeatures(entites)
        couche_a.setRenderer(QgsSingleSymbolRenderer(QgsLineSymbol.createSimple(
            {"line_color": "220,30,30,230", "line_width": "1.2"})))
        grille, nb_ok, nb_manque = couche_dalles.construire(meta, self.fw_dalles.filePath(),
                                                            "Dalles LiDAR HD — %s" % titre)
        couche_dalles.afficher(grille)
        for c in (couche_c, couche_a):
            c.setCustomProperty("lidarhd_ign_route/trace", True)
            projet.addMapLayer(c, False)
            projet.layerTreeRoot().insertLayer(0, c)
        canvas = self.iface.mapCanvas()
        tr = QgsCoordinateTransform(QgsCoordinateReferenceSystem("EPSG:2154"),
                                    canvas.mapSettings().destinationCrs(), projet)
        emprise = tr.transformBoundingBox(poly.boundingBox())
        emprise.scale(1.1)
        canvas.setExtent(emprise)
        canvas.refresh()
        non_publiees = len(noms) - len(meta)
        texte = "%s : %d dalle(s) dans le dossier, %d à télécharger" % (titre, nb_ok, nb_manque)
        if non_publiees:
            texte += ", %d pas encore publiée(s) par l’IGN (zone sans LiDAR HD)" % non_publiees
        self._info(texte + "." + ("\n• " + "\n• ".join(alertes) if alertes else ""),
                   erreur=bool(nb_manque or non_publiees))

    # ------------------------------------------------------------------ paramètres
    def lire_parametres(self):
        from . import troncon as T
        asym = self.ck_asym.isChecked()
        if self.rb_axe.isChecked():
            couche = self.cb_couche.currentLayer()
            base = {"gestionnaire": "", "route": "", "mode": "axe", "couche_axe": couche.id() if couche else ""}
        elif self.troncon:
            base = T.valeurs_parametres(self.troncon)
            base.pop("marge_extremites", None)          # réglable dans l'onglet Corridor
        else:
            base = {"gestionnaire": "", "route": "", "mode": "entiere"}
        return Parametres(
            **base,
            largeur_gauche=self.sp_gauche.value() if asym else self.sp_largeur.value(),
            largeur_droite=self.sp_droite.value() if asym else self.sp_largeur.value(),
            marge_extremites=self.sp_marge.value(),
            classes=tuple(n for n, ck in self.ck_classes.items() if ck.isChecked()),
            eclaircir=self.ck_eclaircir.isChecked(),
            pas_eclaircissement=self.sp_pas.value(),
            max_points=int(self.sp_limite.value()) if self.ck_limite.isChecked() else 0,
            dossier_dalles=self.fw_dalles.filePath(),
            dossier_sortie=self.fw_sortie.filePath(),
            sortie_nuage=self.ck_nuage.isChecked(),
            sortie_complet=self.ck_complet.isChecked(),
            sortie_mnt=self.ck_mnt.isChecked(),
            pas_mnt=self.cb_pas_mnt.currentData(),
            sortie_courbes=self.ck_courbes.isChecked(),
            sortie_kml=self.ck_kml.isChecked(),
            equidistance=self.sp_equi.value(),
            maitresse=self.sp_maitresse.value(),
            scr_sortie=self.cb_scr.currentData(),
        )

    def _rien_de_choisi(self):
        if self.rb_troncon.isChecked() and not self.troncon:
            self._info("Ouvre d’abord un fichier de tronçon (bouton « Ouvrir un tronçon… »), ou choisis "
                       "« Mon axe ».", erreur=True)
            return True
        if self.rb_axe.isChecked() and self.cb_couche.currentLayer() is None:
            self._info("Choisis la couche de l’axe (liste « Couche de l’axe »), ou ouvre un fichier de tronçon.",
                       erreur=True)
            return True
        return False

    def lancer(self):
        if self._rien_de_choisi():
            return
        p = self.lire_parametres()
        erreurs = p.erreurs()
        if erreurs:
            self._info("\n".join("• " + e for e in erreurs), erreur=True)
            return
        self._sauver()
        from .moteur import ErreurMoteur, TacheExtraction, preparer_entrees
        try:
            entrees = preparer_entrees(p)
        except ErreurMoteur as e:
            self._info(str(e), erreur=True)
            return
        self.tache = TacheExtraction(p, entrees, self._extraction_finie)
        self.tache.progressChanged.connect(self._progression)
        self.bouton_lancer.setEnabled(False)
        self.barre.setValue(0)
        self.barre.show()
        self.bouton_annuler.show()
        self._info("Extraction en cours : %s" % p.resume())
        QgsApplication.taskManager().addTask(self.tache)

    def _exporter_axe(self, fmt="dxf"):
        from .axe import ErreurAxe
        from .moteur import ErreurMoteur, exporter_axe, preparer_entrees
        if self._rien_de_choisi():
            return
        p = self.lire_parametres()
        sans_objet = ("dossier des dalles", "classe", "au moins une sortie", "équidistance", "éclaircissement")
        erreurs = [e for e in p.erreurs() if not any(m in e for m in sans_objet)]   # inutiles pour l'axe seul
        if erreurs:
            self._info("\n".join("• " + e for e in erreurs), erreur=True)
            return
        QApplication.setOverrideCursor(enum(Qt, "CursorShape", "WaitCursor"))
        try:
            chemin, alertes = exporter_axe(p, preparer_entrees(p), self.gp, fmt)
        except (ErreurMoteur, ErreurAxe, ErreurGeoplateforme) as e:
            self._info(str(e), erreur=True)
            return
        finally:
            QApplication.restoreOverrideCursor()
        self._sauver()
        if fmt == "kml":
            texte = "Axe exporté en KML (WGS84, pour Google Earth) : %s\nAxe, points de début et de fin, corridor." % chemin
        else:
            texte = "Axe exporté en DXF (%s) : %s\nCalques AXE, POINTS_EXTRACTION, CORRIDOR." % (p.scr_sortie, chemin)
        if alertes:
            texte += "\n• " + "\n• ".join(alertes)
        self._info(texte)

    def _lancer_recalage(self):
        if self._rien_de_choisi():
            return
        p = self.lire_parametres()
        sans_objet = ("dossier des dalles", "classe", "au moins une sortie", "équidistance", "éclaircissement")
        erreurs = [e for e in p.erreurs() if not any(m in e for m in sans_objet)]
        if erreurs:
            self._info("\n".join("• " + e for e in erreurs), erreur=True)
            return
        self._sauver()
        from .moteur import ErreurMoteur, TacheRecalage, preparer_entrees
        try:
            entrees = preparer_entrees(p)
        except ErreurMoteur as e:
            self._info(str(e), erreur=True)
            return
        pas = self.sp_pas_recalage.value()
        demi_l = self.sp_largeur_recalage.value() or None
        self.tache = TacheRecalage(p, entrees, pas, demi_l, self._recalage_finie, params_arp=None)
        self.tache.progressChanged.connect(self._progression)
        self.bouton_lancer.setEnabled(False)
        self.bouton_recaler.setEnabled(False)
        self.grp_export_brut.setEnabled(False)
        self.grp_export_plan.setEnabled(False)
        self.barre.setValue(0)
        self.barre.show()
        self.bouton_annuler.show()
        self._info("Recalage en cours sur l’ortho HR 20 cm : %s" % p.resume())
        QgsApplication.taskManager().addTask(self.tache)

    def _recalage_finie(self, tache, ok):
        from collections import Counter
        from .moteur import ajouter_recalage_au_projet

        self.tache = None
        self.bouton_lancer.setEnabled(True)
        self.bouton_recaler.setEnabled(True)
        self.barre.hide()
        self.bouton_annuler.hide()
        titre = "LiDAR HD IGN Route — Recalage"
        if not ok:
            self._info(tache.erreur or "Échec du recalage.", erreur=True)
            self.iface.messageBar().pushCritical(titre, (tache.erreur or "Échec").splitlines()[0])
            return
        r = tache.resultat
        self.dernier_recalage = r
        self.grp_export_brut.setEnabled(True)
        self.grp_export_plan.setEnabled(True)
        nom = os.path.basename(r["dossier"])
        if self.ck_recaler_qgis.isChecked():
            ajouter_recalage_au_projet(r, nom)
        res = r["resultat"]
        compteur = Counter(pr.methode for pr in res.profils)
        detail = ", ".join("%s : %d" % (m, n) for m, n in sorted(compteur.items()))
        resume = "Recalage prêt : %d profils, %d portion(s) fiable(s) (%s) — %d tuiles lues" % (
            len(res.profils), len(res.portions), detail, r["tuiles"]
        )
        self.lab_etat_recalage.setText(resume)
        alertes = ("\nPoints d’attention :\n• " + "\n• ".join(r["alertes"])) if r["alertes"] else ""
        self._info("%s.\nDossier : %s%s" % (resume, r["dossier"], alertes), erreur=False)
        self.iface.messageBar().pushSuccess(titre, "%s — %s" % (resume, r["dossier"]))

    def _exporter_recalage_brut(self, fmt):
        if not self.dernier_recalage:
            self._info("Lancez d’abord « Recaler l’axe ».", erreur=True)
            return
        self._sauver()
        from .moteur import exporter_recalage_brut
        QApplication.setOverrideCursor(enum(Qt, "CursorShape", "WaitCursor"))
        try:
            sorties = exporter_recalage_brut(
                self.dernier_recalage, fmt=fmt,
                inclure_bd_et_douteux=self.ck_rec_inclure_bd.isChecked(),
                avec_rapport=self.ck_rec_rapport.isChecked(),
            )
        except Exception as e:
            self._info("Échec export %s : %s" % (fmt.upper(), e), erreur=True)
            return
        finally:
            QApplication.restoreOverrideCursor()
        chemin = sorties.get(fmt, self.dernier_recalage["dossier"])
        self._info("Export %s recalé écrit : %s" % (fmt.upper(), chemin))
        self.iface.messageBar().pushSuccess("LiDAR HD IGN Route", "Export %s écrit : %s" % (fmt.upper(), chemin))

    def _params_axe_plan(self):
        from .axe_plan import ParametresARP
        arp = ParametresARP(
            categorie=self.cb_cat_arp.currentData(),
            v85=self.sp_v85.value(),
            largeur_voie=self.sp_larg_voie.value(),
            nb_voies=int(self.sp_nb_voies.value()),
        )
        tol = self.sp_tol_plan.value()
        clotho = self.ck_clothoides.isChecked()
        avec_arp = self.ck_arp_rapport.isChecked()
        cle = (arp.categorie, arp.v85, arp.largeur_voie, arp.nb_voies, round(tol, 4), bool(clotho), bool(avec_arp))
        return arp, tol, clotho, avec_arp, cle

    def _lancer_tache_axe_plan(self, fmt_export=None):
        from .moteur import TacheAxePlan
        arp, tol, clotho, avec_arp, _ = self._params_axe_plan()
        self.tache = TacheAxePlan(
            self.dernier_recalage, arp, tol, clotho, avec_arp, self._axe_plan_finie, fmt_export=fmt_export,
        )
        self.tache.progressChanged.connect(self._progression)
        self.bouton_lancer.setEnabled(False)
        self.bouton_recaler.setEnabled(False)
        self.bouton_calc_plan.setEnabled(False)
        self.bouton_landxml.setEnabled(False)
        self.bouton_dxf_plan.setEnabled(False)
        self.barre.setValue(0)
        self.barre.show()
        self.bouton_annuler.show()
        self._info("Calcul de l’axe en plan G2 en cours…")
        QgsApplication.taskManager().addTask(self.tache)

    def _calculer_axe_plan(self):
        if not self.dernier_recalage:
            self._info("Lancez d’abord « Recaler l’axe ».", erreur=True)
            return
        self._sauver()
        self._lancer_tache_axe_plan(fmt_export=None)

    def _axe_plan_finie(self, tache, ok):
        from .moteur import _ajouter_axe_plan_au_projet, exporter_axe_plan_recalage

        self.tache = None
        self.bouton_lancer.setEnabled(True)
        self.bouton_recaler.setEnabled(True)
        self.bouton_calc_plan.setEnabled(True)
        self.bouton_landxml.setEnabled(True)
        self.bouton_dxf_plan.setEnabled(True)
        self.barre.hide()
        self.bouton_annuler.hide()
        titre = "LiDAR HD IGN Route — Axe en plan"
        if not ok:
            self._info(tache.erreur or "Échec calcul axe en plan.", erreur=True)
            self.iface.messageBar().pushCritical(titre, (tache.erreur or "Échec").splitlines()[0])
            return

        r = tache.r
        if self.ck_plan_qgis.isChecked():
            _ajouter_axe_plan_au_projet(tache.plans, r.get("route") or "axe")

        if tache.fmt_export:
            self._finaliser_export_axe_plan(tache.fmt_export)
            return

        resume = tache.resume
        tol = self.sp_tol_plan.value()
        mode_txt = "G2" if resume.get("est_g2", True) else "secours G1"
        dout_txt = (" hors %d point(s) douteux" % resume["nb_douteux"]) if resume.get("nb_douteux") else ""
        etat_tol = "OK" if resume["ecart_maxi"] <= tol else ("attention : > tolérance %.2f m" % tol)
        msg = "Axe en plan %s : %d élément(s), écart maxi %.2f m%s (%s), %d alerte(s) ARP" % (
            mode_txt, resume["nb_elements"], resume["ecart_maxi"], dout_txt, etat_tol, resume["hors_regle"],
        )
        self.lab_etat_plan.setText(msg)
        self._info(msg, erreur=(resume["ecart_maxi"] > tol))
        if resume["ecart_maxi"] <= tol:
            self.iface.messageBar().pushSuccess(titre, msg)
        else:
            self.iface.messageBar().pushWarning(titre, msg)

    def _finaliser_export_axe_plan(self, fmt):
        from .moteur import ErreurMoteur, exporter_axe_plan_recalage
        arp, tol, clotho, avec_arp, _ = self._params_axe_plan()
        QApplication.setOverrideCursor(enum(Qt, "CursorShape", "WaitCursor"))
        try:
            sorties, resume = exporter_axe_plan_recalage(
                self.dernier_recalage, fmt=fmt, params_arp=arp,
                seuil_ecart=tol, autoriser_clothoides=clotho,
                avec_arp_et_rapport=avec_arp, charger_qgis=self.ck_plan_qgis.isChecked(),
            )
        except (ErreurMoteur, Exception) as e:
            self._info("Échec export axe en plan : %s" % e, erreur=True)
            return
        finally:
            QApplication.restoreOverrideCursor()
        cle = "landxml" if fmt == "landxml" else "dxf_axe_plan"
        dout_txt = (" hors %d pt(s) douteux" % resume["nb_douteux"]) if resume.get("nb_douteux") else ""
        msg = "Axe en plan (%s) : %d élément(s), écart maxi %.2f m%s, %d alerte(s) ARP — %s" % (
            "LandXML 1.2" if fmt == "landxml" else "DXF",
            resume["nb_elements"], resume["ecart_maxi"], dout_txt, resume["hors_regle"],
            sorties.get(cle, self.dernier_recalage["dossier"]),
        )
        self.lab_etat_plan.setText(msg)
        self._info(msg, erreur=(resume["ecart_maxi"] > tol))
        if resume["ecart_maxi"] <= tol:
            self.iface.messageBar().pushSuccess("LiDAR HD IGN Route — Axe en plan", msg)
        else:
            self.iface.messageBar().pushWarning("LiDAR HD IGN Route — Axe en plan", msg)

    def _exporter_axe_plan(self, fmt):
        if not self.dernier_recalage:
            self._info("Lancez d’abord « Recaler l’axe ».", erreur=True)
            return
        self._sauver()
        _, _, _, _, cle = self._params_axe_plan()
        if self.dernier_recalage.get("plans") and self.dernier_recalage.get("plans_cles") == cle:
            self._finaliser_export_axe_plan(fmt)
        else:
            self._lancer_tache_axe_plan(fmt_export=fmt)

    def _progression(self, valeur):
        self.barre.setValue(int(valeur))
        if self.tache is not None and self.tache.etape:
            self.barre.setFormat("%s — %%p %%" % self.tache.etape)

    def _annuler(self):
        if self.tache is not None:
            self.tache.cancel()

    def _extraction_finie(self, tache, ok):
        from .moteur import ajouter_au_projet
        self.tache = None
        self.bouton_lancer.setEnabled(True)
        self.barre.hide()
        self.bouton_annuler.hide()
        titre = "LiDAR HD IGN Route"
        if not ok:
            self._info(tache.erreur or "Échec de l’extraction.", erreur=True)
            self.iface.messageBar().pushCritical(titre, (tache.erreur or "Échec").splitlines()[0])
            return
        r = tache.resultat
        if r.get("statut") == "dalles_manquantes":
            liens = r["fichiers"].get("liens")
            texte = ("%d dalle(s) manquante(s) dans %s : %s.\nLeurs liens de téléchargement sont dans :\n%s\n"
                     "Ouvre ce fichier avec le programme de téléchargement (bouton « Ouvrir un fichier de "
                     "liens… »), puis relance." % (
                         len(r["manquantes"]), tache.p.dossier_dalles, ", ".join(r["manquantes"]), liens))
            self._info(texte, erreur=True)
            from . import couche_dalles
            couche, _ok, _manque = couche_dalles.construire(r["dalles"], tache.p.dossier_dalles,
                                                             "Dalles LiDAR HD du tronçon")
            couche_dalles.afficher(couche)
            QMessageBox.warning(self, titre, texte + "\n\nLa grille des dalles du tronçon est affichée sur la carte "
                                "(vert : disponibles, rouge : à télécharger).")
            return
        s = r["stats"]
        nom = os.path.basename(r["dossier"])
        ajouter_au_projet(r, nom)
        resume = "Terminé en %.0f s : axe %s m, corridor %s ha" % (
            s["duree"], "{:,.0f}".format(s["longueur_axe"]).replace(",", " "),
            ("%.1f" % (s["surface_corridor"] / 1e4)).replace(".", ","))
        if s.get("points"):
            resume += ", %s points (%s/m²)" % ("{:,}".format(s["points"]).replace(",", " "),
                                               ("%.1f" % s["densite"]).replace(".", ","))
        if s.get("fichiers_decoupe"):
            resume += " ; découpé en %d fichiers de %s points au plus" % (
                s["fichiers_decoupe"], "{:,}".format(tache.p.max_points).replace(",", " "))
        self.lab_estimation.setText(resume + ".")
        alertes = ("\nPoints d’attention :\n• " + "\n• ".join(r["alertes"])) if r["alertes"] else ""
        self._info("%s.\nRésultats : %s%s" % (resume, r["dossier"], alertes), erreur=False)
        self.iface.messageBar().pushSuccess(titre, "%s — %s" % (resume, r["dossier"]))

    # ------------------------------------------------------------------ réglages mémorisés
    def _sauver(self):
        s = QgsSettings()
        s.setValue(CLE + "source", "axe" if self.rb_axe.isChecked() else "troncon")
        s.setValue(CLE + "largeur", self.sp_largeur.value())
        s.setValue(CLE + "asymetrique", self.ck_asym.isChecked())
        s.setValue(CLE + "largeur_gauche", self.sp_gauche.value())
        s.setValue(CLE + "largeur_droite", self.sp_droite.value())
        s.setValue(CLE + "marge", self.sp_marge.value())
        s.setValue(CLE + "classes_complet", ",".join(str(n) for n, ck in self.ck_classes.items() if ck.isChecked()))
        s.setValue(CLE + "dossier_dalles", self.fw_dalles.filePath())
        s.setValue(CLE + "dossier_sortie", self.fw_sortie.filePath())
        s.setValue(CLE + "pas_mnt", self.cb_pas_mnt.currentData())
        s.setValue(CLE + "equidistance", self.sp_equi.value())
        s.setValue(CLE + "maitresse", self.sp_maitresse.value())
        s.setValue(CLE + "scr", self.cb_scr.currentData())
        for cle, ck in self._cases().items():
            s.setValue(CLE + cle, ck.isChecked())
        s.setValue(CLE + "pas_eclaircissement", self.sp_pas.value())
        s.setValue(CLE + "max_points", self.sp_limite.value())
        s.setValue(CLE + "pas_recalage", self.sp_pas_recalage.value())
        s.setValue(CLE + "largeur_recalage", self.sp_largeur_recalage.value())
        s.setValue(CLE + "cat_arp", self.cb_cat_arp.currentData())
        s.setValue(CLE + "v85", self.sp_v85.value())
        s.setValue(CLE + "larg_voie", self.sp_larg_voie.value())
        s.setValue(CLE + "nb_voies", self.sp_nb_voies.value())
        s.setValue(CLE + "tol_plan", self.sp_tol_plan.value())

    def _appliquer_classes(self, classes):
        for n, ck in self.ck_classes.items():
            ck.setChecked(n in classes)

    def _cases(self):
        return {"eclaircir": self.ck_eclaircir, "sortie_nuage": self.ck_nuage, "sortie_complet": self.ck_complet,
                "sortie_mnt": self.ck_mnt, "sortie_courbes": self.ck_courbes, "sortie_kml": self.ck_kml,
                "limite": self.ck_limite, "recaler_qgis": self.ck_recaler_qgis,
                "rec_inclure_bd": self.ck_rec_inclure_bd, "rec_rapport": self.ck_rec_rapport,
                "clothoides": self.ck_clothoides, "arp_rapport": self.ck_arp_rapport,
                "plan_qgis": self.ck_plan_qgis}

    def _restaurer(self):
        s = QgsSettings()
        i = self.cb_fond.findData(s.value(CLE + "fond", "osm"))
        self.cb_fond.setCurrentIndex(max(i, 0))
        f = lambda cle, defaut: float(s.value(CLE + cle, defaut))
        self.sp_largeur.setValue(f("largeur", 100))
        self.ck_asym.setChecked(str(s.value(CLE + "asymetrique", "false")).lower() == "true")
        self.sp_gauche.setValue(f("largeur_gauche", 100))
        self.sp_droite.setValue(f("largeur_droite", 100))
        self.sp_marge.setValue(f("marge", 50))
        classes = s.value(CLE + "classes_complet", None)     # nouvelle clé (§15) : l'ancienne concernait le sol
        if classes is not None:
            self._appliquer_classes({int(c) for c in str(classes).split(",") if c.strip().isdigit()})
        self.fw_dalles.setFilePath(s.value(CLE + "dossier_dalles", ""))
        self.fw_sortie.setFilePath(s.value(CLE + "dossier_sortie", ""))
        i = self.cb_pas_mnt.findData(f("pas_mnt", 0.5))
        self.cb_pas_mnt.setCurrentIndex(max(i, 0))
        self.sp_equi.setValue(f("equidistance", 1))
        self.sp_maitresse.setValue(f("maitresse", 5))
        i = self.cb_scr.findData(s.value(CLE + "scr", "EPSG:2154"))
        self.cb_scr.setCurrentIndex(max(i, 0))
        defauts = {"eclaircir": False, "sortie_nuage": True, "sortie_mnt": True, "sortie_courbes": True,
                   "sortie_kml": False, "sortie_complet": False,
                   "limite": False, "recaler_qgis": True, "rec_inclure_bd": True,
                   "rec_rapport": True, "clothoides": True, "arp_rapport": True, "plan_qgis": False}
        for cle, ck in self._cases().items():
            ck.setChecked(str(s.value(CLE + cle, defauts[cle])).lower() == "true")
        self.sp_pas.setValue(f("pas_eclaircissement", 1.0))
        self.sp_pas.setEnabled(self.ck_eclaircir.isChecked())
        self.sp_limite.setValue(f("max_points", 500000))
        self.sp_limite.setEnabled(self.ck_limite.isChecked())
        self.sp_pas_recalage.setValue(f("pas_recalage", 10.0))
        self.sp_largeur_recalage.setValue(f("largeur_recalage", 0.0))
        i = self.cb_cat_arp.findData(s.value(CLE + "cat_arp", "R1"))
        self.cb_cat_arp.setCurrentIndex(max(i, 0))
        self.sp_v85.setValue(f("v85", 90.0))
        self.sp_larg_voie.setValue(f("larg_voie", 3.5))
        self.sp_nb_voies.setValue(f("nb_voies", 2.0))
        self.sp_tol_plan.setValue(f("tol_plan", 0.20))
        self.sp_largeur.valueChanged.connect(self._maj_largeurs)
        # dernier tronçon ouvert (sans message s'il a été déplacé ou supprimé)
        dernier = s.value(CLE + "troncon", "")
        if dernier and os.path.isfile(dernier):
            self.ouvrir_troncon(dernier, silencieux=True)
        if s.value(CLE + "source", "troncon") == "axe":
            self.rb_axe.setChecked(True)
