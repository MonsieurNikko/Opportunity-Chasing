import json

import pytest

import mesurer_radar


def test_collecte_sauvegardee_avant_quota(monkeypatch, tmp_path):
    collecte = {"sujets": [], "documents_web": {}, "sources_en_erreur": [], "documents_en_erreur": []}
    monkeypatch.setattr(mesurer_radar.radar, "collecter", lambda: collecte)
    monkeypatch.setattr(mesurer_radar.radar, "preparer", lambda question, donnees: donnees)
    monkeypatch.setattr(mesurer_radar, "pic_memoire", lambda: 10)

    def quota(*args, **kwargs):
        raise SystemExit(75)

    monkeypatch.setattr(mesurer_radar.radar, "rechercher", quota)
    with pytest.raises(SystemExit) as exc:
        mesurer_radar.mesurer("Quoi ?", tmp_path)
    assert exc.value.code == 75
    mesure = json.loads((tmp_path / "mesures.json").read_text(encoding="utf-8"))
    assert mesure["question"] == "Quoi ?" and mesure["statut"] == "quota_radar"
    assert json.loads((tmp_path / "collecte.json").read_text(encoding="utf-8")) == collecte


def test_rapport_radar_conserve_si_quota_pendant_le_temoin(monkeypatch, tmp_path):
    collecte = {"sujets": [], "documents_web": {}, "sources_en_erreur": [], "documents_en_erreur": []}
    monkeypatch.setattr(mesurer_radar.radar, "collecter", lambda: collecte)
    monkeypatch.setattr(mesurer_radar.radar, "preparer", lambda question, donnees: donnees)
    monkeypatch.setattr(mesurer_radar, "pic_memoire", lambda: 10)
    monkeypatch.setattr(mesurer_radar.radar, "rechercher", lambda *a, **k: {"faits": []})

    def quota(*args, **kwargs):
        raise SystemExit(75)

    monkeypatch.setattr(mesurer_radar, "codex", quota)
    with pytest.raises(SystemExit):
        mesurer_radar.mesurer("Quoi ?", tmp_path)
    assert json.loads((tmp_path / "mesures.json").read_text(encoding="utf-8"))["statut"] == "quota_temoin"
    assert json.loads((tmp_path / "radar.json").read_text(encoding="utf-8")) == {"faits": []}
