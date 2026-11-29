"""Fenêtre principale de l'extension (construite en code, compatible QGIS 3 et 4)."""

import os

from qgis.core import (
    QgsApplication, QgsCoordinateReferenceSystem, QgsCoordinateTransform, QgsProject, QgsRectangle, QgsSettings,
)
from qgis.gui import QgsFileWidget, QgsMapLayerComboBox
from qgis.PyQt.QtCore import Qt
from qgis.PyQt.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QCompleter, QDialog, QDialogButtonBox, QDoubleSpinBox, QFileDialog, QFormLayout,
    QGroupBox,
    QHBoxLayout, QLabel, QMessageBox, QProgressBar, QPushButton, QStackedWidget, QTabWidget, QVBoxLayout, QWidget,
)

from .compat import enum, fetch_qgis, filtre_couches_lignes
from .departements import DEPARTEMENTS
from .fonds import FONDS, ajouter_fond
from .geoplateforme import ErreurGeoplateforme, Geoplateforme, libelle_pr
from .outil_carte import OutilDeuxPoints
from .parametres import CLASSES, CLASSES_DEFAUT, LARGEUR_MAX, LARGEUR_MIN, MODES, SCR, Parametres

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
        self.sections = {}          # section → liste de PR (route courante)
        self.points_clics = []
        self.scr_clics = ""
        self.outil = None
        self.outil_precedent = None
        self._gest_charge = None
        self.setWindowTitle("LiDAR HD IGN Route")
        self.setMinimumWidth(520)

        onglets = QTabWidget()
        onglets.addTab(self._onglet_route(), "Route")
        onglets.addTab(self._onglet_corridor(), "Corridor et points")
        onglets.addTab(self._onglet_sorties(), "Sources et sorties")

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
        w = QWidget()
        form = QFormLayout(w)

        bt_troncon = QPushButton("Ouvrir un tronçon…")
        bt_troncon.setToolTip("Reprendre les choix (route, délimitation) d’un fichier de tronçon écrit par le "
                              "programme de téléchargement, et vérifier que ses dalles sont dans le dossier")
        bt_troncon.clicked.connect(lambda: self.ouvrir_troncon())
        form.addRow("Tronçon téléchargé", bt_troncon)

        self.cb_dep = QComboBox()
        self.cb_dep.setEditable(True)
        for code, nom in DEPARTEMENTS:
            self.cb_dep.addItem("%s — %s" % (code, nom), nom)
        self.cb_dep.activated.connect(self.charger_routes)
        self.cb_dep.lineEdit().editingFinished.connect(self.charger_routes)
        form.addRow("Département", self.cb_dep)

        ligne = QHBoxLayout()
        self.cb_route = QComboBox()
        self.cb_route.setEditable(True)   # liste cherchable : taper « 84 » propose D84, D84A, D184…
        self.cb_route.setInsertPolicy(enum(QComboBox, "InsertPolicy", "NoInsert"))
        self.cb_route.lineEdit().setPlaceholderText("Taper un numéro pour filtrer (ex. 84)")
        completer = self.cb_route.completer()
        completer.setFilterMode(enum(Qt, "MatchFlag", "MatchContains"))
        completer.setCompletionMode(enum(QCompleter, "CompletionMode", "PopupCompletion"))
        completer.setCaseSensitivity(enum(Qt, "CaseSensitivity", "CaseInsensitive"))
        self.cb_route.setMaxVisibleItems(20)
        self.cb_route.setToolTip("Toutes les routes départementales du département choisi")
        self.cb_route.currentIndexChanged.connect(self._route_changee)
        self.lab_nb_routes = QLabel()
        bt = QPushButton("↻")
        bt.setToolTip("Recharger la liste des routes depuis la Géoplateforme")
        bt.setFixedWidth(32)
        bt.clicked.connect(lambda: self.charger_routes(forcer=True))
        ligne.addWidget(self.cb_route, 1)
        ligne.addWidget(self.lab_nb_routes)
        ligne.addWidget(bt)
        form.addRow("Route", ligne)

        ligne = QHBoxLayout()
        self.cb_fond = QComboBox()
        for cle, (nom, _uri, _f) in FONDS.items():
            self.cb_fond.addItem(nom, cle)
        bt_fond = QPushButton("Ajouter")
        bt_fond.setToolTip("Ajoute ce fond de carte sous les couches du projet, pour se repérer")
        bt_fond.clicked.connect(self._ajouter_fond)
        bt_zoom = QPushButton("Zoomer sur la route")
        bt_zoom.clicked.connect(self._zoomer_route)
        ligne.addWidget(self.cb_fond, 1)
        ligne.addWidget(bt_fond)
        ligne.addWidget(bt_zoom)
        form.addRow("Fond de carte", ligne)
        bt_dalles = QPushButton("Dalles de la route (vert : disponibles, rouge : à télécharger)")
        bt_dalles.setToolTip("Dalles LiDAR HD de 1 km qui recoupent le corridor sur toute la route choisie "
                             "(largeur de l’onglet Corridor), comparées au dossier des dalles locales ; "
                             "les liens des dalles à télécharger sont écrits dans le dossier de sortie.")
        bt_dalles.clicked.connect(self._afficher_dalles)
        form.addRow("", bt_dalles)

        self.cb_mode = QComboBox()
        for cle, texte in MODES.items():
            self.cb_mode.addItem(texte, cle)
        self.cb_mode.currentIndexChanged.connect(self._mode_change)
        form.addRow("Délimitation", self.cb_mode)

        self.pile = QStackedWidget()
        self.pages = {}
        for cle in MODES:
            page = getattr(self, "_page_" + cle)()
            self.pages[cle] = self.pile.addWidget(page)
        form.addRow(self.pile)
        return w

    def _page_entiere(self):
        lab = QLabel("Toute la route dans le département choisi.")
        lab.setWordWrap(True)
        lab.setAlignment(enum(Qt, "AlignmentFlag", "AlignTop") | enum(Qt, "AlignmentFlag", "AlignLeft"))
        return lab

    def _page_communes(self):
        w = QWidget()
        f = QFormLayout(w)
        f.setContentsMargins(0, 0, 0, 0)
        self.cb_com_debut = QComboBox()
        self.cb_com_fin = QComboBox()
        f.addRow("Commune de début", self.cb_com_debut)
        f.addRow("Commune de fin", self.cb_com_fin)
        note = QLabel("Communes touchées par la route (ordre alphabétique) ; l’axe est coupé à leurs limites.")
        note.setWordWrap(True)
        f.addRow(note)
        return w

    def _page_pr(self):
        w = QWidget()
        f = QFormLayout(w)
        f.setContentsMargins(0, 0, 0, 0)
        self.cb_sec_debut, self.cb_pr_debut, self.sp_abs_debut = self._ligne_pr(f, "Début")
        self.cb_sec_fin, self.cb_pr_fin, self.sp_abs_fin = self._ligne_pr(f, "Fin")
        note = QLabel("PR de la BD TOPO fournis par le Département. Un PR se désigne avec sa section : "
                      "la numérotation repart à chaque section.")
        note.setWordWrap(True)
        f.addRow(note)
        return w

    def _ligne_pr(self, form, titre):
        sec = QComboBox()
        pr = QComboBox()
        absc = _spin(0, 100000, 0, 10, 0, " m")
        absc.setPrefix("+ ")
        sec.currentIndexChanged.connect(lambda _i, s=sec, p=pr: self._remplir_pr(s, p))
        ligne = QHBoxLayout()
        ligne.addWidget(pr, 1)
        ligne.addWidget(absc)
        form.addRow("%s : section" % titre, sec)
        form.addRow("%s : PR" % titre, ligne)
        return sec, pr, absc

    def _page_clics(self):
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        bt = QPushButton("Cliquer le début puis la fin sur la carte…")
        bt.clicked.connect(self._demarrer_clics)
        self.lab_clics = QLabel("Aucun point.")
        self.lab_clics.setWordWrap(True)
        v.addWidget(bt)
        v.addWidget(self.lab_clics)
        v.addStretch()   # contenu en haut de la page
        return w

    def _page_axe(self):
        w = QWidget()
        f = QFormLayout(w)
        f.setContentsMargins(0, 0, 0, 0)
        self.cb_couche = QgsMapLayerComboBox()
        self.cb_couche.setFilters(filtre_couches_lignes())
        self.cb_couche.setAllowEmptyLayer(True)
        f.addRow("Couche de l’axe", self.cb_couche)
        note = QLabel("Polyligne exportée de COVADIS (DXF, SHP, GPKG) ou toute couche ligne du projet ; "
                      "si des entités sont sélectionnées, seules celles-ci sont utilisées.")
        note.setWordWrap(True)
        f.addRow(note)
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

        g = QGroupBox("Points à garder")
        f = QFormLayout(g)
        self.ck_classes = {}
        for num, nom in CLASSES.items():
            ck = QCheckBox("%d — %s" % (num, nom))
            ck.setChecked(num in CLASSES_DEFAUT)
            self.ck_classes[num] = ck
            f.addRow(ck)
        ligne = QHBoxLayout()
        self.ck_eclaircir = QCheckBox("Éclaircir : un point (le plus bas) par maille de")
        self.sp_pas = _spin(0.1, 50, 1.0, 0.1, 1)
        self.ck_eclaircir.toggled.connect(self.sp_pas.setEnabled)
        self.sp_pas.setEnabled(False)
        ligne.addWidget(self.ck_eclaircir)
        ligne.addWidget(self.sp_pas)
        ligne.addStretch()
        f.addRow(ligne)
        ligne = QHBoxLayout()
        self.ck_limite = QCheckBox("Découper aussi le nuage en fichiers de")
        self.sp_limite = QDoubleSpinBox()
        self.sp_limite.setRange(10000, 50000000)
        self.sp_limite.setDecimals(0)
        self.sp_limite.setSingleStep(100000)
        self.sp_limite.setGroupSeparatorShown(True)
        self.sp_limite.setValue(500000)
        self.sp_limite.setSuffix(" points au plus")
        self.ck_limite.setToolTip("Pour CivilCraft (500 000 points au plus par import) : le nuage de sol est découpé, "
                                  "sans enlever aucun point, en fichiers voisins (dossier nuage_decoupe_500k) ; le "
                                  "nuage complet et le MNT sont conservés.")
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

        self.ck_nuage = QCheckBox("Nuage de points (LAZ)")
        f.addRow(self.ck_nuage)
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

        self.cb_scr = QComboBox()
        for code, nom in SCR.items():
            self.cb_scr.addItem("%s (%s)" % (nom, code), code)
        f.addRow("Système de coordonnées", self.cb_scr)
        note = QLabel("Altitudes NGF-IGN69, celles des dalles. Axe (GPKG + DXF avec les points de début et de fin), "
                      "corridor et rapport sont toujours produits.")
        note.setWordWrap(True)
        f.addRow(note)
        bt_axe = QPushButton("Exporter seulement l’axe en DXF (sans extraction)")
        bt_axe.setToolTip("Axe du tronçon choisi, points de début et de fin, contour du corridor, dans le système "
                          "de coordonnées choisi ci-dessus ; fichier écrit dans le dossier de sortie.")
        bt_axe.clicked.connect(self._exporter_axe)
        f.addRow(bt_axe)
        v.addWidget(g)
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

    def gestionnaire(self):
        i = self.cb_dep.currentIndex()
        texte = self.cb_dep.currentText().strip()
        if i >= 0 and self.cb_dep.itemText(i) == texte:
            return self.cb_dep.itemData(i)
        return texte.split("—")[-1].strip()   # saisie libre

    def charger_routes(self, *_args, forcer=False):
        gest = self.gestionnaire()
        if not gest:
            return
        if not forcer and gest == self._gest_charge and self.cb_route.count():
            return   # même département (ex. perte de focus) : on garde les listes déjà chargées
        if forcer:
            self.gp._cache.clear()
        precedente = self.cb_route.currentText() or QgsSettings().value(CLE + "route", "")
        routes = self._attente(self.gp.routes, gest)
        self.cb_route.blockSignals(True)
        self.cb_route.clear()
        for r in routes or []:
            self.cb_route.addItem(r["numero"], r["cleabs"])
        i = self.cb_route.findText(precedente)
        self.cb_route.setCurrentIndex(i if i >= 0 else 0)
        self.cb_route.blockSignals(False)
        self.lab_nb_routes.setText("%d RD" % len(routes or []))
        self._gest_charge = gest if routes else None
        if routes is not None:
            self._info("%d routes départementales pour %s." % (len(routes), gest) if routes
                       else "Aucune route départementale trouvée pour « %s »." % gest, erreur=not routes)
        self._route_changee()

    def route_choisie(self):
        """Numéro saisi s'il figure dans la liste (insensible à la casse : « d84 » → « D84 »), sinon ''."""
        texte = self.cb_route.currentText().strip()
        i = self.cb_route.findText(texte, enum(Qt, "MatchFlag", "MatchFixedString"))
        return self.cb_route.itemText(i) if i >= 0 else ""

    def _route_changee(self, *_args):
        self.sections = {}
        for cb in (self.cb_com_debut, self.cb_com_fin, self.cb_sec_debut, self.cb_sec_fin,
                   self.cb_pr_debut, self.cb_pr_fin):
            cb.clear()
        self._charger_selon_mode()

    def _mode_change(self, *_args):
        self.pile.setCurrentIndex(self.pages[self.cb_mode.currentData()])
        self._charger_selon_mode()

    def _charger_selon_mode(self):
        route, gest, mode = self.route_choisie(), self.gestionnaire(), self.cb_mode.currentData()
        if not route:
            return
        if mode == "communes" and self.cb_com_debut.count() == 0:
            communes = self._attente(self.gp.communes_traversees, route, gest) or []
            for cb in (self.cb_com_debut, self.cb_com_fin):
                for code, nom in communes:
                    cb.addItem("%s (%s)" % (nom, code), code)
            if communes:
                self.cb_com_fin.setCurrentIndex(len(communes) - 1)
        if mode == "pr" and self.cb_sec_debut.count() == 0:
            self.sections = self._attente(self.gp.sections_pr, route, gest) or {}
            for cb in (self.cb_sec_debut, self.cb_sec_fin):
                cb.blockSignals(True)
                cb.addItems(list(self.sections))
                cb.blockSignals(False)
            if self.sections:
                self.cb_sec_fin.setCurrentIndex(len(self.sections) - 1)
                self._remplir_pr(self.cb_sec_debut, self.cb_pr_debut)
                self._remplir_pr(self.cb_sec_fin, self.cb_pr_fin, dernier=True)
            elif route:
                self._info("Pas de PR dans la BD TOPO pour %s (%s)." % (route, gest), erreur=True)

    def _remplir_pr(self, cb_sec, cb_pr, dernier=False):
        cb_pr.clear()
        for pr in self.sections.get(cb_sec.currentText(), []):
            if pr["type"] in ("DS", "FS"):
                continue
            cb_pr.addItem(libelle_pr(pr), pr["libelle"])
        if dernier and cb_pr.count():
            cb_pr.setCurrentIndex(cb_pr.count() - 1)

    def _ajouter_fond(self):
        cle = self.cb_fond.currentData()
        if ajouter_fond(cle) is None:
            self._info("Fond « %s » indisponible (réseau ?)." % FONDS[cle][0], erreur=True)
        else:
            self._info("Fond « %s » ajouté sous les couches du projet." % FONDS[cle][0])
            QgsSettings().setValue(CLE + "fond", cle)

    def _zoomer_route(self):
        """Cadre la carte sur la route choisie (tronçons BD TOPO), dans le SCR de la carte."""
        route, gest = self.route_choisie(), self.gestionnaire()
        if not route:
            self._info("Choisis d’abord une route.", erreur=True)
            return
        tron = self._attente(self.gp.troncons, route, gest)
        if not tron:
            return
        from .moteur import _coords   # LineString ou MultiLineString (relecture Antigravity #118)
        xs, ys = [], []
        for t in tron:
            for ligne in _coords(t["geom"]):
                for x, y in ligne:
                    xs.append(x)
                    ys.append(y)
        if not xs:
            return
        self._afficher_trace(route, gest, tron)
        canvas = self.iface.mapCanvas()
        tr = QgsCoordinateTransform(QgsCoordinateReferenceSystem("EPSG:2154"),
                                    canvas.mapSettings().destinationCrs(), QgsProject.instance())
        emprise = tr.transformBoundingBox(QgsRectangle(min(xs), min(ys), max(xs), max(ys)))
        emprise.scale(1.1)
        canvas.setExtent(emprise)
        canvas.refresh()
        self._info("Carte cadrée sur la %s (%s), tracé en rouge." % (route, gest))

    def _afficher_dalles(self):
        """Dalles qui recoupent le corridor de toute la route choisie (même hors de l'écran)."""
        from . import couche_dalles
        from .dalles import ecrire_liens, emprise_dalle
        from .moteur import _coords, corridor
        route, gest = self.route_choisie(), self.gestionnaire()
        if not route:
            self._info("Choisis d’abord une route.", erreur=True)
            return
        tron = self._attente(self.gp.troncons, route, gest)
        if not tron:
            return
        lignes = [l for t in tron for l in _coords(t["geom"])]
        largeur = max(self.sp_gauche.value(), self.sp_droite.value()) if self.ck_asym.isChecked() else self.sp_largeur.value()
        QApplication.setOverrideCursor(enum(Qt, "CursorShape", "WaitCursor"))
        try:
            poly = corridor(lignes, largeur, largeur)
            bb = poly.boundingBox()
            candidates = self.gp.dalles((bb.xMinimum(), bb.yMinimum(), bb.xMaximum(), bb.yMaximum()))
            dalles = [d for d in candidates
                      if poly.intersects(QgsRectangle(*emprise_dalle(d["coordonnees_nw"])))]
        except ErreurGeoplateforme as e:
            self._info(str(e), erreur=True)
            return
        finally:
            QApplication.restoreOverrideCursor()
        nom = "Dalles LiDAR HD — %s (%s), corridor %g m" % (route, gest, largeur)
        couche, nb_ok, nb_manque = couche_dalles.construire(dalles, self.fw_dalles.filePath(), nom)
        couche_dalles.afficher(couche)
        self._afficher_trace(route, gest, tron)
        texte = "%s : %d dalle(s) disponible(s) dans le dossier, %d à télécharger." % (route, nb_ok, nb_manque)
        sortie = self.fw_sortie.filePath()
        if nb_manque and sortie:
            os.makedirs(sortie, exist_ok=True)
            presentes = {f["dalle"] for f in couche.getFeatures() if f["statut"] == couche_dalles.LOCALE}
            chemin = os.path.join(sortie, "liens_dalles_%s_%s.txt" % (route, gest.replace(" ", "_")))
            ecrire_liens([d for d in dalles if d["coordonnees_nw"] not in presentes], chemin)
            texte += "\nLiens des dalles à télécharger : %s" % chemin
        elif nb_manque:
            texte += "\nChoisis un dossier de sortie (onglet Sources et sorties) pour y écrire leurs liens."
        self._info(texte)

    def _afficher_trace(self, route, gest, tron):
        """Couche temporaire du tracé BD TOPO (rouge, au-dessus), remplacée à chaque zoom."""
        from qgis.core import (QgsFeature, QgsGeometry, QgsLineSymbol, QgsPointXY, QgsSingleSymbolRenderer,
                               QgsVectorLayer)
        from .moteur import _coords
        projet = QgsProject.instance()
        for c in list(projet.mapLayers().values()):
            if c.customProperty("lidarhd_ign_route/trace"):
                projet.removeMapLayer(c)
        couche = QgsVectorLayer("LineString?crs=EPSG:2154", "trace", "memory")
        couche.setCustomProperty("lidarhd_ign_route/trace", True)
        entites = []
        for t in tron:
            for coords in _coords(t["geom"]):
                if len(coords) >= 2:
                    f = QgsFeature()
                    f.setGeometry(QgsGeometry.fromPolylineXY([QgsPointXY(x, y) for x, y in coords]))
                    entites.append(f)
        couche.dataProvider().addFeatures(entites)
        couche.setRenderer(QgsSingleSymbolRenderer(QgsLineSymbol.createSimple(
            {"line_color": "220,30,30,220", "line_width": "1.2"})))
        couche.setName("Tracé %s (%s) — BD TOPO" % (route, gest))
        projet.addMapLayer(couche, False)
        projet.layerTreeRoot().insertLayer(0, couche)

    def _effacer_marques(self):
        if self.outil:
            self.outil.nettoyer()

    def reject(self):
        self._effacer_marques()
        super().reject()

    def closeEvent(self, event):
        self._effacer_marques()
        super().closeEvent(event)

    def _demarrer_clics(self):
        canvas = self.iface.mapCanvas()
        self._effacer_marques()
        self.outil = OutilDeuxPoints(canvas)
        self.outil.termine.connect(self._clics_termines)
        self.outil.annule.connect(self._clics_annules)
        self.outil_precedent = canvas.mapTool()
        canvas.setMapTool(self.outil)
        self.iface.messageBar().pushInfo("LiDAR HD IGN Route", "Clique le début puis la fin du tronçon (Échap pour annuler).")
        self.hide()

    def _fin_clics(self):
        canvas = self.iface.mapCanvas()
        if self.outil_precedent is not None:
            canvas.setMapTool(self.outil_precedent)
        else:
            canvas.unsetMapTool(self.outil)
        self.show()
        self.raise_()

    def _clics_termines(self, points):
        self.points_clics = [(p.x(), p.y()) for p in points]
        self.scr_clics = self.iface.mapCanvas().mapSettings().destinationCrs().authid()
        self.lab_clics.setText("Début : %.1f ; %.1f\nFin : %.1f ; %.1f\n(%s)" % (
            self.points_clics[0] + self.points_clics[1] + (self.scr_clics,)))
        self._fin_clics()

    def _clics_annules(self):
        if self.outil:
            self.outil.nettoyer()
        self._fin_clics()

    # ------------------------------------------------------------------ fichier de tronçon (§12)
    def ouvrir_troncon(self, chemin=None):
        """Remplit la fenêtre avec les choix d'un fichier de tronçon (programme de téléchargement)."""
        from . import troncon as T
        from .dalles import dalles_locales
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
            self._info(str(e), erreur=True)
            return False
        QgsSettings().setValue(CLE + "dossier_troncons", os.path.dirname(chemin))
        v = T.valeurs_parametres(d)

        # département et route (sans recharger les listes de la délimitation entre-temps)
        i = self.cb_dep.findData(v["gestionnaire"])
        if i >= 0:
            self.cb_dep.setCurrentIndex(i)
        else:
            self.cb_dep.setEditText(v["gestionnaire"])
        self.cb_route.blockSignals(True)
        self.charger_routes()
        self.cb_route.blockSignals(True)
        i = self.cb_route.findText(v["route"])
        if i < 0:
            self.cb_route.blockSignals(False)
            self._info("La route %s (%s) du tronçon n’est pas dans la liste de la Géoplateforme."
                       % (v["route"], v["gestionnaire"]), erreur=True)
            return False
        self.cb_route.setCurrentIndex(i)
        self.cb_route.blockSignals(False)
        self.cb_mode.blockSignals(True)
        self.cb_mode.setCurrentIndex(max(self.cb_mode.findData(v["mode"]), 0))
        self.cb_mode.blockSignals(False)
        self.pile.setCurrentIndex(self.pages[self.cb_mode.currentData()])
        self._route_changee()          # recharge communes ou PR selon le mode

        mode = v["mode"]
        if mode == "communes":
            for cb, code in ((self.cb_com_debut, v.get("commune_debut")), (self.cb_com_fin, v.get("commune_fin"))):
                j = cb.findData(code)
                if j >= 0:
                    cb.setCurrentIndex(j)
        elif mode == "pr":
            for cb_sec, cb_pr, sp, cote in ((self.cb_sec_debut, self.cb_pr_debut, self.sp_abs_debut, "debut"),
                                            (self.cb_sec_fin, self.cb_pr_fin, self.sp_abs_fin, "fin")):
                j = cb_sec.findText(v.get("section_" + cote, ""))
                if j >= 0:
                    cb_sec.setCurrentIndex(j)
                    self._remplir_pr(cb_sec, cb_pr)
                j = cb_pr.findData(str(v.get("pr_" + cote, "")))
                if j >= 0:
                    cb_pr.setCurrentIndex(j)
                sp.setValue(float(v.get("abscisse_" + cote, 0)))
        elif mode == "clics":
            self.points_clics = list(v.get("points_clics") or [])
            self.scr_clics = v.get("scr_clics") or "EPSG:2154"
            if len(self.points_clics) == 2:
                self.lab_clics.setText("Début : %.1f ; %.1f\nFin : %.1f ; %.1f\n(%s, fichier de tronçon)" % (
                    self.points_clics[0] + self.points_clics[1] + (self.scr_clics,)))
        if "marge_extremites" in v:
            self.sp_marge.setValue(v["marge_extremites"])

        # dossier des dalles et contrôle de présence
        dossier = self.fw_dalles.filePath() or d.get("dossier_dalles", "")
        if not self.fw_dalles.filePath() and dossier:
            self.fw_dalles.setFilePath(dossier)
        locales = dalles_locales(dossier)
        attendues = d.get("dalles") or []
        manquantes = [n for n in attendues if n not in locales]
        largeur_t = float(d.get("largeur_telechargement") or 0)
        largeur = max(self.sp_gauche.value(), self.sp_droite.value()) if self.ck_asym.isChecked() \
            else self.sp_largeur.value()
        lignes = ["Tronçon ouvert : %s (%s) — %s." % (v["route"], v["gestionnaire"], MODES.get(mode, mode))]
        if manquantes:
            lignes.append("%d dalle(s) du tronçon absente(s) de %s : %s%s. Relance le programme de téléchargement."
                          % (len(manquantes), dossier, ", ".join(manquantes[:8]), "…" if len(manquantes) > 8 else ""))
        else:
            lignes.append(("La dalle du tronçon est dans %s." % dossier) if len(attendues) == 1 else
                          "Les %d dalles du tronçon sont dans %s." % (len(attendues), dossier))
        if largeur_t and largeur > largeur_t:
            lignes.append("Attention : corridor de %g m, plus large que les %g m téléchargés : des dalles "
                          "pourront manquer." % (largeur, largeur_t))
        self._info("\n".join(lignes), erreur=bool(manquantes) or (largeur_t and largeur > largeur_t))
        return True

    # ------------------------------------------------------------------ paramètres
    def lire_parametres(self):
        asym = self.ck_asym.isChecked()
        couche = self.cb_couche.currentLayer()
        return Parametres(
            gestionnaire=self.gestionnaire(),
            route=self.route_choisie(),
            mode=self.cb_mode.currentData(),
            commune_debut=self.cb_com_debut.currentData() or "",
            commune_fin=self.cb_com_fin.currentData() or "",
            section_debut=self.cb_sec_debut.currentText(),
            pr_debut=self.cb_pr_debut.currentData() or "",
            abscisse_debut=self.sp_abs_debut.value(),
            section_fin=self.cb_sec_fin.currentText(),
            pr_fin=self.cb_pr_fin.currentData() or "",
            abscisse_fin=self.sp_abs_fin.value(),
            points_clics=list(self.points_clics),
            scr_clics=self.scr_clics,
            couche_axe=couche.id() if couche else "",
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
            sortie_mnt=self.ck_mnt.isChecked(),
            pas_mnt=self.cb_pas_mnt.currentData(),
            sortie_courbes=self.ck_courbes.isChecked(),
            equidistance=self.sp_equi.value(),
            maitresse=self.sp_maitresse.value(),
            scr_sortie=self.cb_scr.currentData(),
        )

    def lancer(self):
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

    def _exporter_axe(self):
        from .axe import ErreurAxe
        from .moteur import ErreurMoteur, exporter_axe_dxf, preparer_entrees
        p = self.lire_parametres()
        sans_objet = ("dossier des dalles", "classe", "au moins une sortie", "équidistance", "éclaircissement")
        erreurs = [e for e in p.erreurs() if not any(m in e for m in sans_objet)]   # inutiles pour l'axe seul
        if erreurs:
            self._info("\n".join("• " + e for e in erreurs), erreur=True)
            return
        QApplication.setOverrideCursor(enum(Qt, "CursorShape", "WaitCursor"))
        try:
            chemin, alertes = exporter_axe_dxf(p, preparer_entrees(p), self.gp)
        except (ErreurMoteur, ErreurAxe, ErreurGeoplateforme) as e:
            self._info(str(e), erreur=True)
            return
        finally:
            QApplication.restoreOverrideCursor()
        self._sauver()
        texte = "Axe exporté en DXF (%s) : %s\nCalques AXE, POINTS_EXTRACTION, CORRIDOR." % (p.scr_sortie, chemin)
        if alertes:
            texte += "\n• " + "\n• ".join(alertes)
        self._info(texte)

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
        s.setValue(CLE + "gestionnaire", self.gestionnaire())
        s.setValue(CLE + "route", self.route_choisie())
        s.setValue(CLE + "mode", self.cb_mode.currentData())
        s.setValue(CLE + "largeur", self.sp_largeur.value())
        s.setValue(CLE + "asymetrique", self.ck_asym.isChecked())
        s.setValue(CLE + "largeur_gauche", self.sp_gauche.value())
        s.setValue(CLE + "largeur_droite", self.sp_droite.value())
        s.setValue(CLE + "marge", self.sp_marge.value())
        s.setValue(CLE + "classes", ",".join(str(n) for n, ck in self.ck_classes.items() if ck.isChecked()))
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

    def _cases(self):
        return {"eclaircir": self.ck_eclaircir, "sortie_nuage": self.ck_nuage,
                "sortie_mnt": self.ck_mnt, "sortie_courbes": self.ck_courbes, "limite": self.ck_limite}

    def _restaurer(self):
        s = QgsSettings()
        gest = s.value(CLE + "gestionnaire", "Tarn")
        i = self.cb_dep.findData(gest)
        if i >= 0:
            self.cb_dep.setCurrentIndex(i)
        else:
            self.cb_dep.setEditText(gest)
        i = self.cb_fond.findData(s.value(CLE + "fond", "osm"))
        self.cb_fond.setCurrentIndex(max(i, 0))
        i = self.cb_mode.findData(s.value(CLE + "mode", "entiere"))
        self.cb_mode.setCurrentIndex(max(i, 0))
        self.pile.setCurrentIndex(self.pages[self.cb_mode.currentData()])
        f = lambda cle, defaut: float(s.value(CLE + cle, defaut))
        self.sp_largeur.setValue(f("largeur", 100))
        self.ck_asym.setChecked(str(s.value(CLE + "asymetrique", "false")).lower() == "true")
        self.sp_gauche.setValue(f("largeur_gauche", 100))
        self.sp_droite.setValue(f("largeur_droite", 100))
        self.sp_marge.setValue(f("marge", 50))
        classes = s.value(CLE + "classes", "")
        if classes:
            choisies = {int(c) for c in str(classes).split(",") if c.strip().isdigit()}
            for n, ck in self.ck_classes.items():
                ck.setChecked(n in choisies)
        self.fw_dalles.setFilePath(s.value(CLE + "dossier_dalles", ""))
        self.fw_sortie.setFilePath(s.value(CLE + "dossier_sortie", ""))
        i = self.cb_pas_mnt.findData(f("pas_mnt", 0.5))
        self.cb_pas_mnt.setCurrentIndex(max(i, 0))
        self.sp_equi.setValue(f("equidistance", 1))
        self.sp_maitresse.setValue(f("maitresse", 5))
        i = self.cb_scr.findData(s.value(CLE + "scr", "EPSG:2154"))
        self.cb_scr.setCurrentIndex(max(i, 0))
        defauts = {"eclaircir": False, "sortie_nuage": True, "sortie_mnt": True, "sortie_courbes": True,
                   "limite": False}
        for cle, ck in self._cases().items():
            ck.setChecked(str(s.value(CLE + cle, defauts[cle])).lower() == "true")
        self.sp_pas.setValue(f("pas_eclaircissement", 1.0))
        self.sp_pas.setEnabled(self.ck_eclaircir.isChecked())
        self.sp_limite.setValue(f("max_points", 500000))
        self.sp_limite.setEnabled(self.ck_limite.isChecked())
        self.sp_largeur.valueChanged.connect(self._maj_largeurs)

    def showEvent(self, event):
        super().showEvent(event)
        if self.cb_route.count() == 0:
            self.charger_routes()
