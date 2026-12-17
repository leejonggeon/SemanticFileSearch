import os
import time

import pytest

from semantic_file_search.indexer import ContentOptions, IndexDB, update_index
from semantic_file_search.search import search


def _touch(path, content="x"):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def test_incremental_index_add_update_remove(tmp_path, fake_embedder):
    root = tmp_path / "root"
    _touch(root / "docs" / "분기보고서_2024.pdf")
    _touch(root / "docs" / "meeting_notes.docx")
    _touch(root / "node_modules" / "pkg" / "index.js")  # 제외 대상
    db = IndexDB(tmp_path / "idx.sqlite3", "fake")

    stats = update_index(db, fake_embedder, [str(root)], ["node_modules"])
    assert (stats.scanned, stats.added, stats.updated, stats.removed, stats.total) == (2, 2, 0, 0, 2)

    # 변경 없음 -> 임베딩 호출 없음
    fake_embedder.calls.clear()
    stats = update_index(db, fake_embedder, [str(root)], ["node_modules"])
    assert (stats.added, stats.updated, stats.removed) == (0, 0, 0)
    assert all(len(c) == 0 for c in fake_embedder.calls)

    # 변경 + 삭제 + 추가
    target = root / "docs" / "meeting_notes.docx"
    _touch(target, "longer content")
    os.utime(target, (time.time() + 10, time.time() + 10))
    (root / "docs" / "분기보고서_2024.pdf").unlink()
    _touch(root / "img" / "beach.jpg")
    stats = update_index(db, fake_embedder, [str(root)], ["node_modules"])
    assert (stats.added, stats.updated, stats.removed, stats.total) == (1, 1, 1, 2)

    snap = db.load_snapshot()
    assert sorted(snap.names) == ["beach.jpg", "meeting_notes.docx"]
    assert snap.emb.shape == (2, fake_embedder.dim)


def test_missing_root_keeps_entries_but_dropped_root_removes_them(tmp_path, fake_embedder):
    a = tmp_path / "a"
    b = tmp_path / "b"
    _touch(a / "one.txt")
    _touch(b / "two.txt")
    db = IndexDB(tmp_path / "idx.sqlite3", "fake")
    update_index(db, fake_embedder, [str(a), str(b)], [])
    assert db.count() == 2

    # b 가 일시적으로 사라짐(드라이브 분리 등) -> 보존
    import shutil
    shutil.rmtree(b)
    update_index(db, fake_embedder, [str(a), str(b)], [])
    assert db.count() == 2

    # 설정에서 b 제거 -> 색인에서도 제거
    update_index(db, fake_embedder, [str(a)], [])
    assert db.count() == 1


def test_model_change_resets_index(tmp_path, fake_embedder):
    root = tmp_path / "root"
    _touch(root / "x.txt")
    db = IndexDB(tmp_path / "idx.sqlite3", "fake")
    update_index(db, fake_embedder, [str(root)], [])
    db.close()
    db2 = IndexDB(tmp_path / "idx.sqlite3", "other-model")
    assert db2.count() == 0


def test_text_version_change_resets_index(tmp_path, fake_embedder, monkeypatch):
    root = tmp_path / "root"
    _touch(root / "x.txt")
    db = IndexDB(tmp_path / "idx.sqlite3", "fake")
    update_index(db, fake_embedder, [str(root)], [])
    db.close()

    assert IndexDB(tmp_path / "idx.sqlite3", "fake").count() == 1  # 동일 버전 -> 유지
    import semantic_file_search.indexer as indexer_mod
    monkeypatch.setattr(indexer_mod, "TEXT_VERSION", "999")
    assert IndexDB(tmp_path / "idx.sqlite3", "fake").count() == 0  # 규칙 변경 -> 초기화


def test_search_groups_exact_keyword_semantic(tmp_path, fake_embedder):
    root = tmp_path / "root"
    for name in ["report.pdf", "annual_report_2024.pdf", "notes/report.pdf", "img/beach.jpg", "code/invoiceGenerator.py"]:
        _touch(root / name)
    db = IndexDB(tmp_path / "idx.sqlite3", "fake")
    update_index(db, fake_embedder, [str(root)], [])
    snap = db.load_snapshot()

    res = search(snap, fake_embedder, "report.pdf", top_k=10)
    assert sorted(h.name for h in res.exact) == ["report.pdf", "report.pdf"]
    exact_idx = {h.index for h in res.exact}
    assert [h.name for h in res.keyword] == ["annual_report_2024.pdf"]
    assert all(h.index not in exact_idx for h in res.semantic)

    res = search(snap, fake_embedder, "invoice generator", top_k=10)
    assert res.exact == []
    assert res.keyword[0].name == "invoiceGenerator.py"
    assert res.semantic[0].name == "invoiceGenerator.py"

    res = search(snap, fake_embedder, "report", top_k=10, exts=["jpg"])
    assert res.keyword == [] and all(h.name.endswith(".jpg") for h in res.semantic)

    res = search(snap, None, "report", top_k=10)
    assert res.semantic == [] and res.keyword


def test_content_indexing_opt_in_and_encrypted_fallback(tmp_path, fake_embedder):
    root = tmp_path / "root"
    _touch(root / "proj" / "data.json", '{"topic": "아파트 부동산 실거래가 시세"}')
    _touch(root / "proj" / "notes.txt", "회의 일정 공유")
    (root / "proj" / "secret.docx").parent.mkdir(parents=True, exist_ok=True)
    (root / "proj" / "secret.docx").write_bytes(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\x00" * 600)
    _touch(root / "other" / "readme.md", "부동산 관련 메모")  # 내용 색인 범위 밖
    db = IndexDB(tmp_path / "idx.sqlite3", "fake")

    # 1) 내용 색인 꺼짐: 파일명만, content_status 는 전부 NULL
    update_index(db, fake_embedder, [str(root)], [])
    assert db.content_counts() == {None: 4}
    snap = db.load_snapshot()
    assert len(snap.cemb_rows) == 0
    res = search(snap, fake_embedder, "부동산 시세", 10)
    assert all(h.basis == "name" and h.score == 0 for h in res.semantic)  # 파일명만으로는 아무 단서 없음

    # 2) 내용 색인 켜짐 (proj 폴더만): 변경 없는 기존 파일도 한 번 처리됨
    content = ContentOptions([str(root / "proj")])
    stats = update_index(db, fake_embedder, [str(root)], [], content=content)
    assert stats.updated == 3 and stats.content == {"ok": 2, "encrypted": 1}
    counts = db.content_counts()
    assert counts == {"ok": 2, "encrypted": 1, None: 1}

    snap = db.load_snapshot()
    assert len(snap.cemb_rows) == 2
    res = search(snap, fake_embedder, "부동산 시세", 10)
    assert res.semantic[0].name == "data.json" and res.semantic[0].basis == "content"
    enc = next(h for h in res.semantic if h.name == "secret.docx")
    assert enc.content_status == "encrypted" and enc.basis == "name"

    # 3) use_content=False 면 내용 벡터를 무시
    res = search(snap, fake_embedder, "부동산 시세", 10, use_content=False)
    assert all(h.basis == "name" for h in res.semantic)

    # 4) 재실행: 처리할 것 없음 (이미 시도한 파일은 다시 열지 않음)
    stats = update_index(db, fake_embedder, [str(root)], [], content=content)
    assert stats.updated == 0 and stats.content == {}


def test_exclude_exts_skips_and_purges(tmp_path, fake_embedder):
    root = tmp_path / "root"
    _touch(root / "setup.EXE")
    _touch(root / "notes.txt")
    _touch(root / "lib.dll")
    db = IndexDB(tmp_path / "idx.sqlite3", "fake")

    update_index(db, fake_embedder, [str(root)], [])
    assert db.count() == 3

    # 제외 확장자 적용 -> 기존 항목은 '사라진 파일' 로 정리됨 (대소문자 무시)
    stats = update_index(db, fake_embedder, [str(root)], [], exclude_exts=["exe", ".DLL"])
    assert stats.removed == 2 and db.count() == 1
    assert db.load_snapshot().names == ["notes.txt"]


def test_year_lexical_rerank_and_optional_suffix(tmp_path, fake_embedder):
    root = tmp_path / "root"
    for y in ("2023", "2024", "2025"):
        _touch(root / y / "공인전자문서센터_매출현황.xlsx")
    _touch(root / "2025" / "공인전자문서센터_매출_분석_2024년대비.xlsx")
    db = IndexDB(tmp_path / "idx.sqlite3", "fake")
    update_index(db, fake_embedder, [str(root)], [])
    snap = db.load_snapshot()

    # 키워드 일치: '년' 은 선택 토큰 → 2024 와 매출 이 경로/파일명에 있으면 매칭
    res = search(snap, fake_embedder, "2024년 매출", top_k=10)
    kw = [h.path for h in res.keyword]
    assert any("\\2024\\" in p for p in kw)
    assert all("\\2024\\" in p or "2024년대비" in p for p in kw)

    # 의미 순위: 해시 임베더는 연도 토큰을 구분하지만, 보정 없이도/있어도 2024 폴더가 1위이고
    # 보정값은 질의 연도 포함 경로에 +, 다른 연도만 있는 경로에 - 가 적용되어야 한다
    res = search(snap, fake_embedder, "2024년 공인전자문서센터 매출현황", top_k=10)
    top = res.semantic[0]
    assert "\\2024\\" in top.path and top.lex_adjust > 0
    other = next(h for h in res.semantic if "\\2023\\" in h.path)
    assert other.lex_adjust < 0
    # 보정 끄면 lex_adjust 는 0
    res_off = search(snap, fake_embedder, "2024년 공인전자문서센터 매출현황", top_k=10, lexical=False)
    assert all(h.lex_adjust == 0 for h in res_off.semantic)


def test_lexical_adjust_values():
    from semantic_file_search.search import lexical_adjust, LEX_YEAR_HIT, LEX_YEAR_MISS, LEX_CAP
    years, nums, words = {"2024"}, set(), ["매출"]
    assert lexical_adjust(r"d:\업무\2024\매출현황.xlsx", "매출현황.xlsx", years, nums, words) == pytest.approx(LEX_YEAR_HIT + 0.015)
    assert lexical_adjust(r"d:\업무\2025\매출현황.xlsx", "매출현황.xlsx", years, nums, words) == pytest.approx(LEX_YEAR_MISS + 0.015)
    assert lexical_adjust(r"d:\업무\기타\계획.xlsx", "계획.xlsx", years, nums, words) == 0.0  # 연도 자체가 없으면 감점 없음
    assert lexical_adjust(r"d:\2024\2024\2024\2024.xlsx", "2024.xlsx", {"2024"}, {"1", "2", "3"}, []) <= LEX_CAP
