import json

import pytest

from semantic_file_search import app, config


@pytest.fixture
def iso(tmp_path, monkeypatch):
    """app_dir/default_data_dir 를 tmp 로 격리하고 환경변수·override 를 비운다."""
    appd = tmp_path / "app"
    appd.mkdir()
    default = tmp_path / "localappdata"
    monkeypatch.setattr(config, "app_dir", lambda: appd)
    monkeypatch.setattr(config, "default_data_dir", lambda: default)
    monkeypatch.delenv(config.ENV_DATA_DIR, raising=False)
    config.set_data_dir_override(None)
    yield appd, default
    config.set_data_dir_override(None)


def test_resolution_precedence(iso, tmp_path, monkeypatch):
    appd, default = iso
    assert config.resolve_data_dir() == (default, "기본 위치")

    config.set_redirect(str(tmp_path / "redir"))
    d, how = config.resolve_data_dir()
    assert d == (tmp_path / "redir").resolve() and how.startswith("리다이렉트")

    (appd / "portable.txt").write_text("", encoding="utf-8")
    assert config.resolve_data_dir() == (appd / "data", "portable.txt")
    (appd / "portable.txt").write_text(r".\mydata", encoding="utf-8")
    assert config.resolve_data_dir()[0] == (appd / "mydata").resolve()
    (appd / "portable.txt").write_text(str(tmp_path / "abs"), encoding="utf-8")
    assert config.resolve_data_dir()[0] == (tmp_path / "abs").resolve()

    monkeypatch.setenv(config.ENV_DATA_DIR, str(tmp_path / "env"))
    assert config.resolve_data_dir()[0] == (tmp_path / "env").resolve()

    config.set_data_dir_override(str(tmp_path / "cli"))
    assert config.resolve_data_dir() == ((tmp_path / "cli").resolve(), "--data-dir")


def test_set_data_dir_move_and_reset(iso, tmp_path, capsys):
    appd, default = iso
    default.mkdir()
    (default / "settings.json").write_text(json.dumps({"roots": ["X"]}), encoding="utf-8")
    (default / "index.sqlite3").write_bytes(b"db")
    (default / "models" / "m").mkdir(parents=True)

    new = tmp_path / "D_drive" / "sfs"
    assert app.main(["--set-data-dir", str(new), "--move"]) == 0
    assert config.data_dir() == new.resolve()
    assert (new / "settings.json").exists() and (new / "index.sqlite3").exists() and (new / "models" / "m").is_dir()
    assert not (default / "index.sqlite3").exists()
    assert config.Settings.load().roots == ["X"]  # 설정이 새 위치에서 읽힘

    assert app.main(["--set-data-dir", str(new)]) == 0  # 동일 폴더 재지정은 no-op
    assert "이미" in capsys.readouterr().out

    assert app.main(["--reset-data-dir", "--move"]) == 0
    assert config.resolve_data_dir() == (default, "기본 위치")
    assert (default / "index.sqlite3").exists()


def test_set_data_dir_refuses_when_portable(iso, tmp_path, capsys):
    appd, _ = iso
    (appd / "portable.txt").write_text("", encoding="utf-8")
    assert app.main(["--set-data-dir", str(tmp_path / "x")]) == 1
    assert "portable.txt" in capsys.readouterr().err
