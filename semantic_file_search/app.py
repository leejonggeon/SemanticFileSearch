"""진입점: 기본은 GUI, ``--index`` / ``--search`` 옵션으로 CLI 동작."""

from __future__ import annotations

import argparse
import sys
import threading
from pathlib import Path

from . import APP_TITLE, __version__


def _progress_printer(msg: str, done: int, total: int) -> None:
    line = f"\r{msg}" + (f" [{done:,}/{total:,}]" if total else "")
    sys.stdout.write(line.ljust(100))
    sys.stdout.flush()
    if total and done >= total:
        sys.stdout.write("\n")


def _prepare(settings, download: bool = True):
    from .config import db_path, model_dir_candidates
    from .indexer import IndexDB
    from .model import Embedder, download_model, find_model_dir, get_spec

    spec = get_spec(settings.model)
    db = IndexDB(db_path(), spec.name)
    mdir = find_model_dir(spec, model_dir_candidates())
    if mdir is None and download:
        mdir = download_model(spec, model_dir_candidates()[-1], progress=_progress_printer)
    embedder = Embedder(mdir, spec) if mdir else None
    return db, embedder


def _norm_dir(p: str) -> str:
    import os
    return os.path.normpath(os.path.abspath(p))


def _apply_config_ops(settings, args) -> int:
    """--add-root/--remove-root/--add-exclude/--remove-exclude/--list-roots 처리. 미존재 항목이 있으면 1 반환."""
    import os
    rc = 0
    changed = False
    for r in args.add_root or []:
        r = _norm_dir(r)
        if not os.path.isdir(r):
            print(f"경고: 폴더가 존재하지 않습니다 (그래도 추가함): {r}", file=sys.stderr)
        if r not in settings.roots:
            settings.roots.append(r)
            changed = True
            print(f"추가: {r}")
    for r in args.remove_root or []:
        key = os.path.normcase(_norm_dir(r))
        before = len(settings.roots)
        settings.roots = [x for x in settings.roots if os.path.normcase(_norm_dir(x)) != key]
        if len(settings.roots) < before:
            changed = True
            print(f"제거: {r}")
        else:
            print(f"오류: 설정에 없는 폴더: {r}", file=sys.stderr)
            rc = 1
    for name in args.add_exclude or []:
        if name.lower() not in (e.lower() for e in settings.exclude_dirs):
            settings.exclude_dirs.append(name)
            changed = True
            print(f"제외 추가: {name}")
    for name in args.remove_exclude or []:
        before = len(settings.exclude_dirs)
        settings.exclude_dirs = [e for e in settings.exclude_dirs if e.lower() != name.lower()]
        if len(settings.exclude_dirs) < before:
            changed = True
            print(f"제외 해제: {name}")
        else:
            print(f"오류: 제외 목록에 없는 이름: {name}", file=sys.stderr)
            rc = 1
    for ext in args.add_exclude_ext or []:
        ext = ext.lower().lstrip(".")
        if ext and ext not in (e.lower() for e in settings.exclude_exts):
            settings.exclude_exts.append(ext)
            changed = True
            print(f"제외 확장자 추가: {ext}")
    for ext in args.remove_exclude_ext or []:
        ext = ext.lower().lstrip(".")
        before = len(settings.exclude_exts)
        settings.exclude_exts = [e for e in settings.exclude_exts if e.lower() != ext]
        if len(settings.exclude_exts) < before:
            changed = True
            print(f"제외 확장자 해제: {ext}")
        else:
            print(f"오류: 제외 확장자 목록에 없음: {ext}", file=sys.stderr)
            rc = 1
    if args.content:
        on = args.content == "on"
        if settings.content_index != on:
            settings.content_index = on
            changed = True
        print(f"파일 내용 색인: {'켜짐' if on else '꺼짐'}")
    for r in args.add_content_root or []:
        r = _norm_dir(r)
        if r not in settings.content_roots:
            settings.content_roots.append(r)
            changed = True
            print(f"내용 색인 폴더 추가: {r}")
    for r in args.remove_content_root or []:
        key = os.path.normcase(_norm_dir(r))
        before = len(settings.content_roots)
        settings.content_roots = [x for x in settings.content_roots if os.path.normcase(_norm_dir(x)) != key]
        if len(settings.content_roots) < before:
            changed = True
            print(f"내용 색인 폴더 제거: {r}")
        else:
            print(f"오류: 내용 색인 폴더에 없음: {r}", file=sys.stderr)
            rc = 1
    if changed:
        settings.save()
    if args.list_roots or changed:
        _print_roots(settings)
    return rc


_CONTENT_LABELS = {"ok": "내용 색인됨", "empty": "내용 없음", "encrypted": "암호화/DRM", "denied": "접근 거부",
                   "unreadable": "읽기 실패", "unsupported": "미지원 형식", "too_large": "크기 초과", None: "미시도"}


def _print_roots(settings) -> None:
    import os
    from .config import settings_path
    print(f"설정 파일: {settings_path()}")
    print("색인 폴더:" if settings.roots else "색인 폴더: (없음)")
    for r in settings.roots:
        print(f"  {'   ' if os.path.isdir(r) else '[!]'} {r}")
    print(f"제외 폴더 이름: {', '.join(settings.exclude_dirs) if settings.exclude_dirs else '(없음)'}")
    print(f"제외 확장자: {', '.join(settings.exclude_exts) if settings.exclude_exts else '(없음)'}")
    print(f"숨김 파일 포함: {settings.include_hidden}")
    if settings.content_index:
        scope = settings.content_roots or ["(색인 폴더 전체)"]
        print("파일 내용 색인: 켜짐 (벡터만 저장, 평문 미보관)")
        for r in scope:
            print(f"      {r}")
    else:
        print("파일 내용 색인: 꺼짐  (--content on 으로 활성화)")


def _change_data_dir(args) -> int:
    from .config import default_data_dir, move_data, redirect_path, resolve_data_dir, set_redirect

    current, how = resolve_data_dir()
    if args.reset_data_dir:
        target = default_data_dir()
    else:
        target = Path(args.set_data_dir).expanduser().resolve()
    if how.startswith("portable.txt") or how.startswith("환경변수") or how == "--data-dir":
        print(f"현재 데이터 폴더는 '{how}' 로 결정됩니다. 리다이렉트보다 우선하므로 그쪽을 수정하세요: {current}",
              file=sys.stderr)
        return 1
    if target == current:
        print(f"이미 해당 폴더를 사용 중입니다: {current}")
        return 0
    try:
        target.mkdir(parents=True, exist_ok=True)
        probe = target / ".write_test"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink()
    except OSError as e:
        print(f"오류: 폴더에 쓸 수 없습니다: {target} ({e})", file=sys.stderr)
        return 2
    moved = move_data(current, target) if args.move else []
    set_redirect(None if args.reset_data_dir else str(target))
    print(f"데이터 폴더: {current}  ->  {target}")
    print(f"리다이렉트 파일: {redirect_path()} ({'제거됨' if args.reset_data_dir else '기록됨'})")
    if args.move:
        print("이동한 항목: " + (", ".join(moved) if moved else "(없음)"))
    else:
        print("기존 데이터는 이동하지 않았습니다. 새 폴더에서 설정·색인이 새로 생성됩니다. (--move 로 이동 가능)")
    print("실행 중인 GUI 가 있으면 다시 시작해야 적용됩니다.")
    return 0


def _print_status(settings) -> None:
    from datetime import datetime
    from .config import db_path, model_dir_candidates, resolve_data_dir
    from .indexer import IndexDB
    from .model import find_model_dir, get_spec

    ddir, how = resolve_data_dir()
    print(f"데이터 폴더: {ddir}  [{how}]")
    spec = get_spec(settings.model)
    mdir = find_model_dir(spec, model_dir_candidates())
    print(f"모델: {spec.name} -> {mdir if mdir else '(없음, 첫 색인 시 다운로드)'}")
    p = db_path()
    if not p.exists():
        print(f"색인 DB: {p} (없음)")
        return
    db = IndexDB(p)
    last = db.get_meta("last_indexed")
    last_s = datetime.fromtimestamp(float(last)).strftime("%Y-%m-%d %H:%M:%S") if last else "(없음)"
    print(f"색인 DB: {p} ({p.stat().st_size / 1e6:,.1f} MB)")
    print(f"색인 파일 수: {db.count():,}   마지막 색인: {last_s}   DB 모델: {db.get_meta('model') or '(미기록)'}")
    counts = db.content_counts()
    attempted = {k: v for k, v in counts.items() if k is not None}
    if attempted:
        print("내용 색인 상태: " + "  ".join(f"{_CONTENT_LABELS.get(k, k)} {v:,}" for k, v in sorted(attempted.items())))
    db.close()


def main(argv=None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if stream and hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(prog="SemanticFileSearch", description=APP_TITLE)
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    g = parser.add_argument_group("색인 폴더 설정")
    g.add_argument("--add-root", action="append", metavar="DIR", help="색인 폴더를 설정에 추가")
    g.add_argument("--remove-root", action="append", metavar="DIR", help="색인 폴더를 설정에서 제거 (다음 색인 시 해당 파일도 제거)")
    g.add_argument("--list-roots", action="store_true", help="색인 폴더/제외 폴더 목록 출력")
    g.add_argument("--add-exclude", action="append", metavar="NAME", help="제외할 폴더 이름 추가 (예: node_modules)")
    g.add_argument("--remove-exclude", action="append", metavar="NAME", help="제외 폴더 이름 제거")
    g.add_argument("--add-exclude-ext", action="append", metavar="EXT", help="색인에서 제외할 확장자 추가 (예: exe)")
    g.add_argument("--remove-exclude-ext", action="append", metavar="EXT", help="제외 확장자 해제")
    g = parser.add_argument_group("파일 내용 색인 (옵트인)")
    g.add_argument("--content", choices=["on", "off"], help="파일 내용 색인 켜기/끄기 (텍스트·코드·docx/xlsx/pptx·pdf·hwp/hwpx)")
    g.add_argument("--add-content-root", action="append", metavar="DIR",
                   help="내용 색인을 적용할 폴더 추가 (지정하지 않으면 색인 폴더 전체)")
    g.add_argument("--remove-content-root", action="append", metavar="DIR", help="내용 색인 폴더 제거")
    g = parser.add_argument_group("색인/검색")
    g.add_argument("--index", action="store_true", help="설정된 폴더를 색인(증분)하고 종료")
    g.add_argument("--status", action="store_true", help="색인 상태(파일 수, 마지막 색인 시각, 내용 색인 통계) 출력")
    g.add_argument("--search", metavar="QUERY", help="검색어로 CLI 검색 후 종료")
    g.add_argument("--explain", action="store_true",
                   help="--search 와 함께: 의미 결과별 파일명/내용 유사도·어휘 보정·색인 텍스트 출력 (순위 진단용)")
    g.add_argument("--ext", default="", help="확장자 필터 (예: pdf,xlsx)")
    g.add_argument("-k", "--top-k", type=int, default=20)
    g = parser.add_argument_group("모델")
    g.add_argument("--download-model", action="store_true", help="모델만 내려받고 종료 (배포 번들 준비용)")
    g.add_argument("--model-dir", metavar="DIR", help="--download-model 대상 기본 폴더 (하위에 모델명 폴더 생성)")
    g = parser.add_argument_group("데이터 폴더 (설정·색인 DB 저장 위치)")
    g.add_argument("--data-dir", metavar="DIR", help="이번 실행에만 사용할 데이터 폴더 (GUI 실행에도 적용)")
    g.add_argument("--set-data-dir", metavar="DIR", help="데이터 폴더를 영구 변경 (기본 위치에 리다이렉트 기록)")
    g.add_argument("--move", action="store_true", help="--set-data-dir 와 함께: 기존 설정·색인·모델 캐시를 새 폴더로 이동")
    g.add_argument("--reset-data-dir", action="store_true", help="리다이렉트를 제거하고 기본 위치(%%LOCALAPPDATA%%)로 복귀")
    args = parser.parse_args(argv)

    from .config import set_data_dir_override
    if args.data_dir:
        set_data_dir_override(args.data_dir)

    if args.set_data_dir or args.reset_data_dir:
        return _change_data_dir(args)

    config_ops = (args.add_root or args.remove_root or args.list_roots or args.add_exclude or args.remove_exclude
                  or args.add_exclude_ext or args.remove_exclude_ext
                  or args.content or args.add_content_root or args.remove_content_root)
    cli = config_ops or args.index or args.status or args.search or args.download_model
    if not cli:
        from .gui import run
        run()
        return 0

    from .config import Settings

    settings = Settings.load()

    if args.download_model:
        from pathlib import Path
        from .config import model_dir_candidates
        from .model import download_model, get_spec
        base = Path(args.model_dir) if args.model_dir else model_dir_candidates()[-1]
        target = download_model(get_spec(settings.model), base, progress=_progress_printer)
        print(f"\n모델 저장 위치: {target}")
        return 0

    rc = 0
    if config_ops:
        rc = _apply_config_ops(settings, args)

    if args.status:
        _print_status(settings)

    if args.index or args.search:
        if args.index and not settings.roots:
            print("색인 폴더가 없습니다. --add-root DIR 로 먼저 추가하세요.", file=sys.stderr)
            return 2
        db, embedder = _prepare(settings)
        if args.index:
            from .indexer import ContentOptions, update_index
            if embedder is None:
                print("모델을 사용할 수 없어 색인할 수 없습니다.", file=sys.stderr)
                return 2
            content = ContentOptions(settings.content_scope(), settings.content_max_chars, settings.content_max_file_mb)
            stats = update_index(db, embedder, settings.roots, settings.exclude_dirs, settings.include_hidden,
                                 progress=_progress_printer, cancel=threading.Event(),
                                 max_count=settings.max_file_count, content=content,
                                 exclude_exts=settings.exclude_exts)
            print(f"\n스캔 {stats.scanned:,} / 추가 {stats.added:,} / 변경 {stats.updated:,} / "
                  f"삭제 {stats.removed:,} / 전체 {stats.total:,}개 ({stats.seconds:.1f}초)")
            if stats.content:
                print("내용 색인(이번 실행): " + "  ".join(
                    f"{_CONTENT_LABELS.get(k, k)} {v:,}" for k, v in sorted(stats.content.items())))
        if args.search:
            from .search import search
            snap = db.load_snapshot()
            exts = [e for e in args.ext.split(",") if e.strip()]
            res = search(snap, embedder, args.search, args.top_k, exts, use_content=settings.content_index)
            if args.explain:
                from .textnorm import build_index_text, split_tokens
                print(f"질의 토큰: {split_tokens(args.search)}   내용 색인 사용: {settings.content_index}")
            for title, hits in (("정확 일치", res.exact), ("키워드 일치", res.keyword), ("의미 유사 후보", res.semantic)):
                print(f"\n== {title} ({len(hits)}) ==")
                for h in hits:
                    tag = "[내용]" if h.basis == "content" else "[🔒]" if h.content_status == "encrypted" else "      "
                    print(f"  {h.score:6.3f} {tag} {h.path}")
                    if args.explain and h.kind == "semantic":
                        print(f"           파일명 {h.name_sim:.4f}  내용 {h.content_sim:.4f}  어휘보정 {h.lex_adjust:+.3f}"
                              f"  | 색인 텍스트: {build_index_text(h.path)}")
        db.close()
    return rc


if __name__ == "__main__":
    sys.exit(main())
