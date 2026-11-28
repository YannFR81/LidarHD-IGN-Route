from lidarhd_ign_route.dalles import dalles_locales


def test_dalles_locales_dossier_absent_ou_vide(tmp_path):
    assert dalles_locales("") == {}
    assert dalles_locales(None) == {}
    assert dalles_locales(str(tmp_path / "inexistant")) == {}
    assert dalles_locales(str(tmp_path)) == {}


def test_dalles_locales_sous_dossiers_et_filtrage(tmp_path):
    sous_a = tmp_path / "bloc_jp"
    sous_b = tmp_path / "bloc_jp" / "sous"
    sous_b.mkdir(parents=True)

    f1 = sous_a / "LHD_FXX_0619_6291_PTS_C_LAMB93_IGN69.copc.laz"
    f2 = sous_b / "LHD_FXX_0620_6292_PTS_LAMB93_IGN69.copc.laz"
    f1.write_bytes(b"LASF")
    f2.write_bytes(b"LASF")

    # Fichiers parasites à ignorer (MNT, autre préfixe, format invalide, texte)
    (tmp_path / "LHD_FXX_0619_6291_MNT_0M50_LAMB93_IGN69.tif").write_bytes(b"II*")
    (tmp_path / "AUTRE_0619_6291_PTS_LAMB93.laz").write_bytes(b"LASF")
    (tmp_path / "LHD_FXX_619_6291_PTS_LAMB93.laz").write_bytes(b"LASF")
    (tmp_path / "notes.txt").write_text("info", encoding="utf-8")

    res = dalles_locales(str(tmp_path))
    assert res == {
        "0619-6291": str(f1),
        "0620-6292": str(f2),
    }


def test_dalles_locales_doublon_garde_premier_trie(tmp_path):
    d_a = tmp_path / "a"
    d_b = tmp_path / "b"
    d_a.mkdir()
    d_b.mkdir()
    f_a = d_a / "LHD_FXX_0619_6291_PTS_C_LAMB93_IGN69.copc.laz"
    f_b = d_b / "LHD_FXX_0619_6291_PTS_C_LAMB93_IGN69.copc.laz"
    f_a.write_bytes(b"LASF")
    f_b.write_bytes(b"LASF")

    assert dalles_locales(str(tmp_path)) == {"0619-6291": str(f_a)}
