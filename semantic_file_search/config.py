"""경로 및 설정 관리.

배포 형태:
- 일반 모드: 데이터/모델/설정은 %LOCALAPPDATA%\\SemanticFileSearch 에 저장
- 포터블 모드: 실행 파일 옆에 ``portable.txt`` 가 있으면 실행 폴더 하위 ``data`` 에 저장
- 모델은 실행 폴더의 ``models`` 폴더가 있으면 그것을 우선 사용(사전 번들 배포용)
"""

from __future__ import annotations

import json
import os
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Optional

from . import APP_NAME

DEFAULT_EXCLUDE_DIRS = [
    "$RECYCLE.BIN",
    "System Volume Information",
    "Windows",
    "Program Files",
    "Program Files (x86)",
    "ProgramData",
    "AppData",
    "node_modules",
    ".git",
    ".svn",
    ".hg",
    "__pycache__",
    ".venv",
    "venv",
    ".idea",
    ".vs",
]


DEFAULT_EXCLUDE_EXTS = [
    "exe", "dll", "sys", "drv", "ocx", "msi", "msp", "cab", "tmp", "temp", "pyc", "pyd", "obj", "lib", "pdb",
    "o", "a", "class", "lock", "etl", "dmp",
]


def is_frozen() -> bool:
    return getattr(sys, "frozen", False)


def app_dir() -> Path:
    if is_frozen():
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


ENV_DATA_DIR = "SFS_DATA_DIR"
REDIRECT_FILE = "datadir.txt"
_override: Optional[Path] = None


def set_data_dir_override(path: Optional[str]) -> None:
    """``--data-dir`` 처럼 이번 실행에만 적용할 데이터 폴더."""
    global _override
    _override = Path(path).expanduser().resolve() if path else None


def default_data_dir() -> Path:
    local = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    return Path(local) / APP_NAME


def redirect_path() -> Path:
    return default_data_dir() / REDIRECT_FILE


def _read_pointer(p: Path) -> str:
    try:
        return p.read_text(encoding="utf-8-sig").strip().strip('"')
    except OSError:
        return ""


def resolve_data_dir() -> tuple[Path, str]:
    """(데이터 폴더, 결정 근거). 우선순위:
    --data-dir > 환경변수 SFS_DATA_DIR > portable.txt(내용이 경로면 그 경로, 아니면 실행폴더\\data)
    > 기본 위치의 datadir.txt 리다이렉트 > %LOCALAPPDATA%\\SemanticFileSearch
    """
    if _override:
        return _override, "--data-dir"
    env = os.environ.get(ENV_DATA_DIR, "").strip()
    if env:
        return Path(env).expanduser().resolve(), f"환경변수 {ENV_DATA_DIR}"
    base = app_dir()
    portable = base / "portable.txt"
    if portable.exists():
        content = _read_pointer(portable)
        if content and (os.path.isabs(content) or content.startswith(".")):
            return (base / content).resolve(), "portable.txt (경로 지정)"
        return base / "data", "portable.txt"
    redirect = _read_pointer(redirect_path()) if redirect_path().exists() else ""
    if redirect:
        return Path(redirect).expanduser().resolve(), f"리다이렉트 {redirect_path()}"
    return default_data_dir(), "기본 위치"


def data_dir() -> Path:
    d, _ = resolve_data_dir()
    d.mkdir(parents=True, exist_ok=True)
    return d


def set_redirect(target: Optional[str]) -> None:
    """기본 위치에 리다이렉트 파일을 기록(또는 제거)한다. target 이 None 이면 기본 위치로 복귀."""
    rp = redirect_path()
    rp.parent.mkdir(parents=True, exist_ok=True)
    if target is None:
        rp.unlink(missing_ok=True)
        return
    rp.write_text(str(Path(target).expanduser().resolve()), encoding="utf-8")


DATA_FILES = ("settings.json", "index.sqlite3", "index.sqlite3-wal", "index.sqlite3-shm")


def move_data(src: Path, dst: Path, include_models: bool = True) -> list[str]:
    """설정·색인(및 모델 캐시)을 src → dst 로 옮긴다. 옮긴 항목 이름을 반환."""
    import shutil
    src, dst = Path(src), Path(dst)
    if src.resolve() == dst.resolve():
        return []
    dst.mkdir(parents=True, exist_ok=True)
    moved = []
    for name in DATA_FILES:
        p = src / name
        if p.exists():
            shutil.move(str(p), str(dst / name))
            moved.append(name)
    if include_models and (src / "models").is_dir() and not (dst / "models").exists():
        shutil.move(str(src / "models"), str(dst / "models"))
        moved.append("models")
    return moved


def model_dir_candidates() -> list[Path]:
    return [app_dir() / "models", data_dir() / "models"]


def db_path() -> Path:
    return data_dir() / "index.sqlite3"


def settings_path() -> Path:
    return data_dir() / "settings.json"


@dataclass
class Settings:
    roots: list[str] = field(default_factory=list)
    exclude_dirs: list[str] = field(default_factory=lambda: list(DEFAULT_EXCLUDE_DIRS))
    exclude_exts: list[str] = field(default_factory=lambda: list(DEFAULT_EXCLUDE_EXTS))
    include_hidden: bool = False
    top_k: int = 30
    auto_index_on_start: bool = True
    max_file_count: int = 2_000_000
    model: str = "multilingual-e5-small"
    # 파일 내용 색인 (옵트인). content_roots 가 비어 있으면 roots 전체에 적용.
    content_index: bool = False
    content_roots: list[str] = field(default_factory=list)
    content_max_chars: int = 1500
    content_max_file_mb: int = 512
    # 결과 목록 행 높이 배율 (1.0 = 글꼴 줄 간격 기준 자동 계산값)
    row_height_scale: float = 1.0

    def content_scope(self) -> list[str]:
        if not self.content_index:
            return []
        return list(self.content_roots) if self.content_roots else list(self.roots)

    @classmethod
    def load(cls) -> "Settings":
        p = settings_path()
        if not p.exists():
            s = cls()
            s.roots = [str(Path.home() / name) for name in ("Documents", "Desktop", "Downloads")
                       if (Path.home() / name).exists()]
            return s
        try:
            raw = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return cls()
        s = cls()
        for k, v in raw.items():
            if hasattr(s, k):
                setattr(s, k, v)
        return s

    def save(self) -> None:
        settings_path().write_text(json.dumps(asdict(self), ensure_ascii=False, indent=2), encoding="utf-8")
