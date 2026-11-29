"""telechargeur.telechargement : contre un petit serveur HTTP local qui accepte Range (comme le serveur IGN)."""

import http.server
import os
import threading

import pytest

from telechargeur.telechargement import (
    ARRETEE, ECHEC, OK, PRESENTE, Telechargement, est_lien_nuage, lire_liens, nom_fichier, taille_distante,
)

NUAGE_A = "LHD_FXX_0619_6292_PTS_LAMB93_IGN69.copc.laz"
NUAGE_B = "LHD_FXX_0620_6292_PTS_LAMB93_IGN69.copc.laz"
CONTENU = {NUAGE_A: os.urandom(3 * 1024 * 1024 + 17), NUAGE_B: os.urandom(1024 * 1024)}


class Serveur(http.server.BaseHTTPRequestHandler):
    coupures = {}        # nom → nombre d'octets envoyés avant de couper (une fois)
    refus = {}           # nom → nombre de réponses 429 « Too Many Requests » avant de servir
    requetes = []

    def log_message(self, *a):
        pass

    def _nom(self):
        return self.path.rsplit("/", 1)[-1]

    def _refuser(self):
        nom = self._nom()
        if Serveur.refus.get(nom):
            Serveur.refus[nom] -= 1
            self.send_response(429)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return True
        return False

    def do_HEAD(self):
        if self._refuser():
            return
        data = CONTENU.get(self._nom())
        if data is None:
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()

    def do_GET(self):
        nom = self._nom()
        data = CONTENU.get(nom)
        Serveur.requetes.append((nom, self.headers.get("Range")))
        if self._refuser():
            return
        if data is None:
            self.send_error(404)
            return
        debut = 0
        rng = self.headers.get("Range")
        if rng and rng.startswith("bytes="):
            debut = int(rng[6:].split("-")[0])
            if debut >= len(data):              # comme le serveur IGN : 416 Range Not Satisfiable
                self.send_response(416)
                self.send_header("Content-Range", "bytes */%d" % len(data))
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            self.send_response(206)
            self.send_header("Content-Range", "bytes %d-%d/%d" % (debut, len(data) - 1, len(data)))
        else:
            self.send_response(200)
        corps = data[debut:]
        self.send_header("Content-Length", str(len(corps)))
        self.end_headers()
        coupe = Serveur.coupures.pop(nom, None)
        if coupe is not None:
            self.wfile.write(corps[:coupe])
            self.wfile.flush()
            self.connection.shutdown(2)    # connexion coupée en plein transfert
            return
        self.wfile.write(corps)


@pytest.fixture
def serveur():
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Serveur)
    fil = threading.Thread(target=srv.serve_forever, daemon=True)
    fil.start()
    Serveur.requetes, Serveur.coupures, Serveur.refus = [], {}, {}
    yield "http://127.0.0.1:%d/telechargement/" % srv.server_address[1]
    srv.shutdown()


def test_liens_et_noms(tmp_path):
    assert nom_fichier("https://x/y/%s?a=1" % NUAGE_A) == NUAGE_A
    assert est_lien_nuage("https://x/" + NUAGE_A)
    assert not est_lien_nuage("https://x/LHD_FXX_0619_6292_MNT_O_0M50_LAMB93_IGN69.tif")
    f = tmp_path / "liens.txt"
    f.write_text("﻿https://x/%s\n\nhttps://x/LHD_FXX_0619_6292_MNT_O_0M50_LAMB93_IGN69.tif\n"
                 "https://x/%s\n" % (NUAGE_A, NUAGE_A), encoding="utf-8")
    nuage, ecartes = lire_liens(str(f))
    assert nuage == ["https://x/" + NUAGE_A] and len(ecartes) == 1


def test_telecharge_passe_les_presentes(serveur, tmp_path):
    (tmp_path / NUAGE_B).write_bytes(b"deja la")
    etats = []
    t = Telechargement([serveur + NUAGE_A, serveur + NUAGE_B], str(tmp_path),
                       rappel=lambda nom, etat, recus, total: etats.append((nom, etat)))
    bilan = t.lancer()
    assert bilan[OK] == [NUAGE_A] and bilan[PRESENTE] == [NUAGE_B]
    assert (tmp_path / NUAGE_A).read_bytes() == CONTENU[NUAGE_A]
    assert not (tmp_path / (NUAGE_A + ".part")).exists()
    assert (tmp_path / NUAGE_B).read_bytes() == b"deja la"
    assert taille_distante(serveur + NUAGE_A) == len(CONTENU[NUAGE_A])


def test_reprise_apres_coupure(serveur, tmp_path):
    Serveur.coupures = {NUAGE_A: 1024 * 1024 + 5}
    t = Telechargement([serveur + NUAGE_A], str(tmp_path), pause=0.01)
    assert t.lancer()[OK] == [NUAGE_A]
    assert (tmp_path / NUAGE_A).read_bytes() == CONTENU[NUAGE_A]
    ranges = [r for n, r in Serveur.requetes if n == NUAGE_A]
    assert ranges[0] is None and ranges[1] is not None and ranges[1].startswith("bytes=")


def test_reprise_d_un_part_existant(serveur, tmp_path):
    (tmp_path / (NUAGE_A + ".part")).write_bytes(CONTENU[NUAGE_A][:2000])
    assert Telechargement([serveur + NUAGE_A], str(tmp_path)).lancer()[OK] == [NUAGE_A]
    assert (tmp_path / NUAGE_A).read_bytes() == CONTENU[NUAGE_A]
    assert Serveur.requetes == [(NUAGE_A, "bytes=2000-")]


def test_echec_et_arret(serveur, tmp_path):
    absent = serveur + "LHD_FXX_0001_0001_PTS_LAMB93_IGN69.copc.laz"
    t = Telechargement([absent], str(tmp_path), essais=2, pause=0.01)
    assert t.lancer()[ECHEC] == ["LHD_FXX_0001_0001_PTS_LAMB93_IGN69.copc.laz"]
    assert "404" in t.erreurs["LHD_FXX_0001_0001_PTS_LAMB93_IGN69.copc.laz"]
    t = Telechargement([serveur + NUAGE_A], str(tmp_path))
    t.arreter()
    assert t.lancer()[ARRETEE] == [NUAGE_A]
    assert not (tmp_path / NUAGE_A).exists()


def test_serveur_sature_429(serveur, tmp_path):
    Serveur.refus = {NUAGE_A: 3}
    assert taille_distante(serveur + NUAGE_A, pause_429=0.01) == len(CONTENU[NUAGE_A])
    Serveur.refus = {NUAGE_A: 5}
    t = Telechargement([serveur + NUAGE_A], str(tmp_path), essais=1, pause_429=0.01)
    assert t.lancer()[OK] == [NUAGE_A]          # les 429 ne consomment pas d'essai
    assert (tmp_path / NUAGE_A).read_bytes() == CONTENU[NUAGE_A]


def test_part_deja_complet_416(serveur, tmp_path):
    # coupure juste avant le renommage : le .part a déjà toute la dalle → renommé sans retélécharger
    (tmp_path / (NUAGE_A + ".part")).write_bytes(CONTENU[NUAGE_A])
    assert Telechargement([serveur + NUAGE_A], str(tmp_path), essais=1).lancer()[OK] == [NUAGE_A]
    assert (tmp_path / NUAGE_A).read_bytes() == CONTENU[NUAGE_A]
    assert [r for _n, r in Serveur.requetes] == ["bytes=%d-" % len(CONTENU[NUAGE_A])]


def test_part_trop_long_416(serveur, tmp_path):
    # .part plus long que la dalle distante (dalle republiée ?) → supprimé et téléchargement recommencé
    (tmp_path / (NUAGE_B + ".part")).write_bytes(b"z" * (len(CONTENU[NUAGE_B]) + 10))
    t = Telechargement([serveur + NUAGE_B], str(tmp_path), essais=1)
    assert t.lancer()[OK] == [NUAGE_B]
    assert (tmp_path / NUAGE_B).read_bytes() == CONTENU[NUAGE_B]
    assert t.erreurs_copie() == {}
