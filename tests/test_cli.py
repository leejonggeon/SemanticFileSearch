import json

import pytest

from semantic_file_search import app, config


@pytest.fixture
def isolated_settings(tmp_path, monkeypatch):
    """설정/DB 를 tmp_path 로 격리."""
    monkeypatch.setattr(config, "data_dir", lambda: tmp_path)
    return tmp_path / "settings.json"


def test_add_list_remove_root(isolated_settings, tmp_path, capsys):
    a = tmp_path / "a"
    b = tmp_path / "b"
    a.mkdir()
    b.mkdir()

    assert app.main(["--add-root", str(a), "--add-root", str(b)]) == 0
    saved = json.loads(isolated_settings.read_text(encoding="utf-8"))
    defaults = saved["roots"][:-2]  # 첫 실행 기본값(문서/바탕 화면/다운로드 중 존재하는 것)
    assert saved["roots"] == defaults + [str(a), str(b)]

    # 대소문자/구분자 차이가 있어도 제거됨
    assert app.main(["--remove-root", str(a).upper() + "\\"]) == 0
    assert json.loads(isolated_settings.read_text(encoding="utf-8"))["roots"] == defaults + [str(b)]

    # 없는 폴더 제거 -> 종료 코드 1, 설정 유지
    assert app.main(["--remove-root", str(tmp_path / "nope")]) == 1
    assert json.loads(isolated_settings.read_text(encoding="utf-8"))["roots"] == defaults + [str(b)]

    capsys.readouterr()
    assert app.main(["--list-roots"]) == 0
    out = capsys.readouterr().out
    assert str(b) in out and str(a) not in out


def test_add_remove_exclude(isolated_settings, capsys):
    assert app.main(["--add-exclude", "Temp", "--add-exclude", "node_modules"]) == 0
    excl = json.loads(isolated_settings.read_text(encoding="utf-8"))["exclude_dirs"]
    assert "Temp" in excl and excl.count("node_modules") == 1  # 기본값과 중복 추가 안 됨

    assert app.main(["--remove-exclude", "temp"]) == 0
    assert "Temp" not in json.loads(isolated_settings.read_text(encoding="utf-8"))["exclude_dirs"]
    assert app.main(["--remove-exclude", "temp"]) == 1


def test_index_without_roots_fails_cleanly(isolated_settings, capsys):
    isolated_settings.write_text(json.dumps({"roots": []}), encoding="utf-8")
    assert app.main(["--index"]) == 2
    assert "--add-root" in capsys.readouterr().err


def test_status_without_db(isolated_settings, capsys):
    assert app.main(["--status"]) == 0
    out = capsys.readouterr().out
    assert "색인 DB" in out and "없음" in out
