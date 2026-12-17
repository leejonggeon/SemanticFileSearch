"""파일명/경로를 검색·임베딩용 텍스트로 정규화."""

from __future__ import annotations

import re
from pathlib import PurePath

_SEPARATORS = re.compile(r"[\s_\-\.\(\)\[\]\{\}\+,;~!@#\$%\^&=`'\"<>?/\\|:*]+")
_CAMEL = re.compile(r"(?<=[a-z])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])")
_ALNUM_BOUNDARY = re.compile(r"(?<=[A-Za-z])(?=\d)|(?<=\d)(?=[A-Za-z])")
_HANGUL_LATIN = re.compile(r"(?<=[\uac00-\ud7a3])(?=[A-Za-z0-9])|(?<=[A-Za-z0-9])(?=[\uac00-\ud7a3])")


def split_tokens(text: str) -> list[str]:
    """구분자, camelCase, 문자/숫자, 한글/영문 경계로 토큰을 분리해 소문자로 반환."""
    out: list[str] = []
    for chunk in _SEPARATORS.split(text):
        if not chunk:
            continue
        chunk = _CAMEL.sub(" ", chunk)
        chunk = _ALNUM_BOUNDARY.sub(" ", chunk)
        chunk = _HANGUL_LATIN.sub(" ", chunk)
        out.extend(t.lower() for t in chunk.split() if t)
    return out


def split_name(stem: str) -> str:
    return " ".join(split_tokens(stem))


# 색인 텍스트 생성 규칙 버전. 규칙이 바뀌면 올려서 기존 색인을 자동 재생성하게 한다.
TEXT_VERSION = "2"
PARENT_LEVELS = 4
# 의미 정보가 없어 임베딩에서 제외하는 폴더 이름
_NOISE_PARENTS = {"users", "user", "home", "c", "d", "e"}


def build_index_text(path: str, parent_levels: int = PARENT_LEVELS) -> str:
    """임베딩 입력 텍스트: 파일명 토큰 + 확장자 + 상위 폴더명 토큰(가까운 순, 중복 제거)."""
    p = PurePath(path)
    stem_text = split_name(p.stem) or p.stem
    ext = p.suffix.lstrip(".").lower()
    parents: list[str] = []
    for x in list(p.parents)[:parent_levels]:
        name = x.name
        if not name or ":" in name or name.lower() in _NOISE_PARENTS:
            continue
        text = split_name(name)
        # 'eoscan-main\\eoscan-main' 처럼 연속 중복되는 폴더명은 한 번만
        if text and (not parents or parents[-1] != text):
            parents.append(text)
    parent_text = " ".join(parents)
    parts = [stem_text]
    if ext:
        parts.append(ext)
    if parent_text:
        parts.append("/ " + parent_text)
    return " ".join(parts)


def normalize_query(query: str) -> str:
    return " ".join(query.split()).strip()
