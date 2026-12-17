"""파일 스캔, SQLite 색인 저장, 증분 임베딩 갱신."""

from __future__ import annotations

import os
import sqlite3
import stat as statmod
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Iterator, Optional, Sequence

import numpy as np

from .extract import extract_text, is_supported
from .model import Embedder
from .textnorm import TEXT_VERSION, build_index_text

ProgressCB = Callable[[str, int, int], None]  # (phase message, done, total; total==0 -> 미정)

_FILE_ATTRIBUTE_HIDDEN = 0x2
_FILE_ATTRIBUTE_REPARSE_POINT = 0x400
_EMB_DTYPE = np.float16
_DEFAULT_DIM = 384
CONTENT_STATUSES = ("ok", "empty", "encrypted", "denied", "unreadable", "unsupported", "too_large")


@dataclass
class ContentOptions:
    roots: list[str]            # 내용 색인을 적용할 폴더 (비어 있으면 비활성)
    max_chars: int = 1500
    max_file_mb: int = 50

    def __post_init__(self):
        self._norm = [_norm_root(r) for r in self.roots]

    @property
    def enabled(self) -> bool:
        return bool(self._norm)

    def covers(self, path: str) -> bool:
        np_ = os.path.normcase(path)
        return any(np_.startswith(r) for r in self._norm)


def _norm_root(r: str) -> str:
    return os.path.normcase(str(Path(r))).rstrip("\\/") + os.sep


@dataclass
class IndexStats:
    scanned: int = 0
    added: int = 0
    updated: int = 0
    removed: int = 0
    total: int = 0
    seconds: float = 0.0
    cancelled: bool = False
    content: dict = field(default_factory=dict)  # status -> count (이번 실행에서 처리한 파일 기준)


@dataclass
class IndexSnapshot:
    """검색용 인메모리 스냅샷."""
    paths: list[str] = field(default_factory=list)
    names: list[str] = field(default_factory=list)
    stems: list[str] = field(default_factory=list)
    exts: list[str] = field(default_factory=list)
    sizes: np.ndarray = field(default_factory=lambda: np.zeros(0, dtype=np.int64))
    mtimes: np.ndarray = field(default_factory=lambda: np.zeros(0, dtype=np.float64))
    emb: np.ndarray = field(default_factory=lambda: np.zeros((0, _DEFAULT_DIM), dtype=np.float32))
    lower_names: list[str] = field(default_factory=list)
    lower_stems: list[str] = field(default_factory=list)
    lower_paths: list[str] = field(default_factory=list)
    content_status: list[Optional[str]] = field(default_factory=list)
    # 내용 벡터가 있는 행만 모은 행렬과 그 행 인덱스
    cemb: np.ndarray = field(default_factory=lambda: np.zeros((0, _DEFAULT_DIM), dtype=np.float32))
    cemb_rows: np.ndarray = field(default_factory=lambda: np.zeros(0, dtype=np.int64))

    def __len__(self) -> int:
        return len(self.paths)


class IndexDB:
    def __init__(self, path: Path, model_name: str = ""):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(str(self.path), check_same_thread=False)
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.execute("PRAGMA synchronous=NORMAL")
        self._init_schema(model_name)

    def _init_schema(self, model_name: str) -> None:
        self.conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS files (
                id INTEGER PRIMARY KEY,
                path TEXT NOT NULL UNIQUE,
                name TEXT NOT NULL,
                stem TEXT NOT NULL,
                ext TEXT NOT NULL,
                size INTEGER NOT NULL,
                mtime REAL NOT NULL,
                text TEXT NOT NULL,
                emb BLOB NOT NULL
            );
            CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);
            """
        )
        # 내용 색인 컬럼 (구버전 DB 마이그레이션). content_status NULL = 아직 시도 안 함
        cols = {r[1] for r in self.conn.execute("PRAGMA table_info(files)")}
        if "content_status" not in cols:
            self.conn.execute("ALTER TABLE files ADD COLUMN content_status TEXT")
        if "cemb" not in cols:
            self.conn.execute("ALTER TABLE files ADD COLUMN cemb BLOB")
        self.conn.commit()
        if not model_name:
            return
        # 모델 또는 색인 텍스트 규칙이 바뀌면 벡터가 호환되지 않으므로 전체 재색인
        signature = f"{model_name}|text_v{TEXT_VERSION}"
        stored = self.get_meta("model")
        stored_sig = f"{stored}|text_v{self.get_meta('text_version')}"
        if stored is None:
            self.set_meta("model", model_name)
            self.set_meta("text_version", TEXT_VERSION)
        elif stored_sig != signature:
            self.conn.execute("DELETE FROM files")
            self.set_meta("model", model_name)
            self.set_meta("text_version", TEXT_VERSION)
            self.conn.commit()

    def close(self) -> None:
        self.conn.close()

    def get_meta(self, key: str) -> Optional[str]:
        row = self.conn.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
        return row[0] if row else None

    def set_meta(self, key: str, value: str) -> None:
        self.conn.execute("INSERT OR REPLACE INTO meta(key, value) VALUES(?, ?)", (key, value))
        self.conn.commit()

    def count(self) -> int:
        return self.conn.execute("SELECT COUNT(*) FROM files").fetchone()[0]

    def content_counts(self) -> dict[str, int]:
        """DB 전체의 내용 색인 상태별 파일 수 (None 키 = 시도 안 함)."""
        return {s: n for s, n in self.conn.execute(
            "SELECT content_status, COUNT(*) FROM files GROUP BY content_status")}

    def load_signatures(self) -> dict[str, tuple[int, float, Optional[str]]]:
        return {p: (s, m, cs) for p, s, m, cs in
                self.conn.execute("SELECT path, size, mtime, content_status FROM files")}

    def delete_paths(self, paths: Sequence[str]) -> None:
        self.conn.executemany("DELETE FROM files WHERE path=?", ((p,) for p in paths))

    def upsert(self, rows: Sequence[tuple]) -> None:
        self.conn.executemany(
            """INSERT INTO files(path, name, stem, ext, size, mtime, text, emb, content_status, cemb)
               VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT(path) DO UPDATE SET name=excluded.name, stem=excluded.stem, ext=excluded.ext,
                 size=excluded.size, mtime=excluded.mtime, text=excluded.text, emb=excluded.emb,
                 content_status=excluded.content_status, cemb=excluded.cemb""",
            rows,
        )

    def commit(self) -> None:
        self.conn.commit()

    def load_snapshot(self) -> IndexSnapshot:
        snap = IndexSnapshot()
        cur = self.conn.execute(
            "SELECT path, name, stem, ext, size, mtime, emb, content_status, cemb FROM files ORDER BY id")
        sizes: list[int] = []
        mtimes: list[float] = []
        blobs: list[bytes] = []
        cblobs: list[bytes] = []
        crows: list[int] = []
        for i, (path, name, stem, ext, size, mtime, emb, cstatus, cemb) in enumerate(cur):
            snap.paths.append(path)
            snap.names.append(name)
            snap.stems.append(stem)
            snap.exts.append(ext)
            sizes.append(size)
            mtimes.append(mtime)
            blobs.append(emb)
            snap.content_status.append(cstatus)
            if cemb:
                cblobs.append(cemb)
                crows.append(i)
        snap.sizes = np.asarray(sizes, dtype=np.int64)
        snap.mtimes = np.asarray(mtimes, dtype=np.float64)
        if blobs:
            snap.emb = np.frombuffer(b"".join(blobs), dtype=_EMB_DTYPE).reshape(len(blobs), -1).astype(np.float32)
        if cblobs:
            snap.cemb = np.frombuffer(b"".join(cblobs), dtype=_EMB_DTYPE).reshape(len(cblobs), -1).astype(np.float32)
            snap.cemb_rows = np.asarray(crows, dtype=np.int64)
        snap.lower_names = [n.lower() for n in snap.names]
        snap.lower_stems = [s.lower() for s in snap.stems]
        snap.lower_paths = [p.lower() for p in snap.paths]
        return snap


def _is_hidden(entry: os.DirEntry) -> bool:
    if entry.name.startswith("."):
        return True
    try:
        attrs = getattr(entry.stat(follow_symlinks=False), "st_file_attributes", 0)
    except OSError:
        return False
    return bool(attrs & _FILE_ATTRIBUTE_HIDDEN)


def _is_reparse(entry: os.DirEntry) -> bool:
    try:
        if entry.is_symlink():
            return True
        attrs = getattr(entry.stat(follow_symlinks=False), "st_file_attributes", 0)
    except OSError:
        return True
    return bool(attrs & _FILE_ATTRIBUTE_REPARSE_POINT)


def scan_files(roots: Sequence[str], exclude_dirs: Sequence[str], include_hidden: bool = False,
               cancel: Optional[threading.Event] = None,
               on_progress: Optional[Callable[[int], None]] = None,
               max_count: int = 0, exclude_exts: Sequence[str] = ()) -> Iterator[tuple[str, int, float]]:
    """roots 하위의 일반 파일을 (절대경로, 크기, 수정시각) 으로 순회. exclude_exts 확장자는 건너뛴다."""
    excludes = {e.lower() for e in exclude_dirs}
    ext_excludes = {e.lower().lstrip(".") for e in exclude_exts if e.strip()}
    seen = 0
    for root in roots:
        root_path = Path(root)
        if not root_path.is_dir():
            continue
        stack = [str(root_path)]
        while stack:
            if cancel is not None and cancel.is_set():
                return
            current = stack.pop()
            try:
                it = os.scandir(current)
            except (PermissionError, FileNotFoundError, OSError):
                continue
            with it:
                for entry in it:
                    try:
                        if entry.is_dir(follow_symlinks=False):
                            if entry.name.lower() in excludes or _is_reparse(entry):
                                continue
                            if not include_hidden and _is_hidden(entry):
                                continue
                            stack.append(entry.path)
                        elif entry.is_file(follow_symlinks=False):
                            if not include_hidden and _is_hidden(entry):
                                continue
                            if ext_excludes:
                                dot = entry.name.rfind(".")
                                if dot > 0 and entry.name[dot + 1:].lower() in ext_excludes:
                                    continue
                            st = entry.stat(follow_symlinks=False)
                            if not statmod.S_ISREG(st.st_mode):
                                continue
                            seen += 1
                            if on_progress and seen % 500 == 0:
                                on_progress(seen)
                            yield entry.path, st.st_size, st.st_mtime
                            if max_count and seen >= max_count:
                                return
                    except OSError:
                        continue


def update_index(db: IndexDB, embedder: Embedder, roots: Sequence[str], exclude_dirs: Sequence[str],
                 include_hidden: bool = False, progress: Optional[ProgressCB] = None,
                 cancel: Optional[threading.Event] = None, batch_size: int = 512,
                 max_count: int = 0, content: Optional[ContentOptions] = None,
                 exclude_exts: Sequence[str] = ()) -> IndexStats:
    """증분 색인: 신규/변경 파일만 임베딩하고 사라진 파일은 제거한다.

    content 가 주어지면 해당 범위의 지원 파일에 대해 내용 벡터도 생성한다. 내용 색인 범위에 새로 포함된
    기존 파일(content_status 가 NULL)은 파일이 바뀌지 않았어도 한 번 처리한다. 평문은 저장하지 않는다.
    exclude_exts 에 해당하는 기존 색인 항목은 스캔에서 빠지므로 '사라진 파일' 로 정리된다.
    """
    t0 = time.time()
    stats = IndexStats()
    content = content if (content and content.enabled) else None

    def report(msg: str, done: int = 0, total: int = 0) -> None:
        if progress:
            progress(msg, done, total)

    report("기존 색인 불러오는 중")
    existing = db.load_signatures()

    report("파일 스캔 중", 0, 0)
    pending: list[tuple[str, int, float]] = []
    seen_paths: set[str] = set()
    for path, size, mtime in scan_files(roots, exclude_dirs, include_hidden, cancel,
                                        lambda n: report(f"파일 스캔 중: {n:,}개", n, 0), max_count,
                                        exclude_exts=exclude_exts):
        seen_paths.add(path)
        sig = existing.get(path)
        if sig is None:
            stats.added += 1
            pending.append((path, size, mtime))
        elif sig[0] != size or abs(sig[1] - mtime) > 1e-6:
            stats.updated += 1
            pending.append((path, size, mtime))
        elif content and sig[2] is None and content.covers(path) and is_supported(Path(path).suffix.lstrip(".")):
            # 내용 색인 범위에 새로 들어온 기존 파일
            stats.updated += 1
            pending.append((path, size, mtime))
    stats.scanned = len(seen_paths)
    if cancel is not None and cancel.is_set():
        stats.cancelled = True
        stats.seconds = time.time() - t0
        return stats

    # 사라진 파일 제거. 설정에서 빠진 루트의 파일도 제거하되, 일시적으로 연결이 끊긴 루트의 파일은 보존
    all_roots = [_norm_root(r) for r in roots]
    live_roots = [_norm_root(r) for r in roots if Path(r).is_dir()]
    removed = []
    for p in existing:
        if p in seen_paths:
            continue
        np_ = os.path.normcase(p)
        under_live = any(np_.startswith(r) for r in live_roots)
        under_any = any(np_.startswith(r) for r in all_roots)
        if under_live or not under_any:
            removed.append(p)
    if removed:
        report(f"삭제된 파일 정리 중: {len(removed):,}개")
        db.delete_paths(removed)
        db.commit()
        stats.removed = len(removed)

    total_pending = len(pending)
    done = 0
    for start in range(0, total_pending, batch_size):
        if cancel is not None and cancel.is_set():
            stats.cancelled = True
            break
        chunk = pending[start:start + batch_size]
        texts = [build_index_text(p) for p, _, _ in chunk]
        vecs = embedder.encode_passages(texts, cancel=cancel)

        # 내용 추출 (옵트인 범위의 지원 파일만). 평문은 임베딩 직후 버린다.
        statuses: list[Optional[str]] = [None] * len(chunk)
        cvecs: dict[int, bytes] = {}
        if content:
            ctexts: list[str] = []
            cidx: list[int] = []
            for i, (path, _, _) in enumerate(chunk):
                ext = Path(path).suffix.lstrip(".")
                if not content.covers(path):
                    continue
                if not is_supported(ext):
                    statuses[i] = "unsupported"
                    continue
                if cancel is not None and cancel.is_set():
                    break
                if len(cidx) % 50 == 0:
                    report(f"내용 추출 중: {done + i + 1:,}/{total_pending:,}", done + i, total_pending)
                res = extract_text(path, ext, max_chars=content.max_chars,
                                   max_file_bytes=content.max_file_mb * 1024 * 1024)
                statuses[i] = res.status
                stats.content[res.status] = stats.content.get(res.status, 0) + 1
                if res.ok:
                    ctexts.append(res.text)
                    cidx.append(i)
            if ctexts:
                report(f"내용 임베딩 생성 중: {done + len(chunk):,}/{total_pending:,}", done, total_pending)
                for i, v in zip(cidx, embedder.encode_contents(ctexts, cancel=cancel)):
                    cvecs[i] = v.astype(_EMB_DTYPE).tobytes()

        rows = []
        for i, ((path, size, mtime), text, vec) in enumerate(zip(chunk, texts, vecs)):
            p = Path(path)
            rows.append((path, p.name, p.stem, p.suffix.lstrip(".").lower(), size, mtime, text,
                         vec.astype(_EMB_DTYPE).tobytes(), statuses[i], cvecs.get(i)))
        db.upsert(rows)
        db.commit()
        done += len(chunk)
        report(f"임베딩 생성 중: {done:,}/{total_pending:,}", done, total_pending)

    db.set_meta("last_indexed", str(time.time()))
    stats.total = db.count()
    stats.seconds = time.time() - t0
    report("색인 완료", stats.total, stats.total)
    return stats
