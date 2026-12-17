"""정확 일치 · 키워드 일치 · 의미 유사 검색."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Optional, Sequence

import numpy as np

from .indexer import IndexSnapshot
from .model import Embedder
from .textnorm import normalize_query, split_tokens

_YEAR_RE = re.compile(r"^(19|20)\d{2}$")
_NUM_RE = re.compile(r"^\d+$")
# 숫자·명사 뒤에 붙는 1글자 한글 접미사: 키워드 일치에서 필수 토큰으로 보지 않는다 (예: 2024년, 3월, 보고용)
_OPTIONAL_SUFFIX = {"년", "월", "일", "분", "차", "회", "건", "용", "판", "본", "별", "용", "분기", "호"}
# 어휘 보정 가중치 (의미 점수가 주, 보정은 ±LEX_CAP 이내)
LEX_YEAR_HIT = 0.03
LEX_YEAR_MISS = -0.02
LEX_NUM_HIT = 0.02
LEX_WORD_IN_NAME = 0.015
LEX_CAP = 0.06


def _query_parts(tokens: Sequence[str]) -> tuple[set[str], set[str], list[str]]:
    years = {t for t in tokens if _YEAR_RE.match(t)}
    nums = {t for t in tokens if _NUM_RE.match(t) and t not in years}
    words = [t for t in tokens if not _NUM_RE.match(t) and len(t) >= 2 and t not in _OPTIONAL_SUFFIX]
    return years, nums, words


def lexical_adjust(path_lower: str, name_lower: str, years: set[str], nums: set[str], words: Sequence[str]) -> float:
    """임베딩이 구분하지 못하는 연도·숫자와 파일명 내 단어 포함 여부로 의미 점수를 소폭 보정한다."""
    adj = 0.0
    ptoks = set(split_tokens(path_lower))
    if years:
        hit = years & ptoks
        if hit:
            adj += LEX_YEAR_HIT * len(hit)
        elif any(_YEAR_RE.match(t) for t in ptoks):
            adj += LEX_YEAR_MISS  # 질의 연도는 없고 다른 연도만 있는 경로
    if nums:
        adj += LEX_NUM_HIT * len(nums & ptoks)
    if words:
        adj += LEX_WORD_IN_NAME * sum(1 for w in words if w in name_lower) / len(words)
    return max(-LEX_CAP, min(LEX_CAP, adj))


@dataclass
class Hit:
    index: int
    path: str
    name: str
    score: float
    size: int
    mtime: float
    kind: str  # exact | keyword | semantic
    basis: str = "name"  # name | content  (의미 검색에서 어느 벡터가 더 유사했는지)
    content_status: Optional[str] = None  # ok | empty | encrypted | denied | unreadable | unsupported | too_large | None
    # 진단용: 의미 검색의 구성 요소
    name_sim: float = 0.0
    content_sim: float = 0.0
    lex_adjust: float = 0.0


@dataclass
class SearchResults:
    query: str
    exact: list[Hit]
    keyword: list[Hit]
    semantic: list[Hit]


def _hit(snap: IndexSnapshot, i: int, score: float, kind: str, basis: str = "name") -> Hit:
    cs = snap.content_status[i] if snap.content_status else None
    return Hit(i, snap.paths[i], snap.names[i], float(score), int(snap.sizes[i]), float(snap.mtimes[i]), kind,
               basis, cs)


def _ext_mask(snap: IndexSnapshot, exts: Optional[Sequence[str]]) -> Optional[np.ndarray]:
    if not exts:
        return None
    wanted = {e.lower().lstrip(".") for e in exts if e.strip()}
    if not wanted:
        return None
    return np.fromiter((e in wanted for e in snap.exts), dtype=bool, count=len(snap.exts))


def search_exact(snap: IndexSnapshot, query: str, mask: Optional[np.ndarray] = None) -> list[Hit]:
    q = query.lower()
    hits = []
    for i, (n, s) in enumerate(zip(snap.lower_names, snap.lower_stems)):
        if mask is not None and not mask[i]:
            continue
        if n == q:
            hits.append(_hit(snap, i, 1.0, "exact"))
        elif s == q:
            hits.append(_hit(snap, i, 0.99, "exact"))
    hits.sort(key=lambda h: (-h.score, len(h.path)))
    return hits


def search_keyword(snap: IndexSnapshot, query: str, limit: int, mask: Optional[np.ndarray] = None,
                   exclude: Optional[set[int]] = None) -> list[Hit]:
    """필수 쿼리 토큰이 모두 파일명 또는 경로에 부분 문자열로 포함되는 파일.

    '2024년' 의 '년' 처럼 숫자·명사 뒤의 1글자 접미 토큰은 선택 토큰으로 취급한다.
    점수: 파일명에 포함된 토큰 비율(0~1)을 우선, 경로에만 있는 토큰은 절반 가중치.
    """
    q = query.lower()
    tokens = list(dict.fromkeys(split_tokens(query))) or [q]
    required = [t for t in tokens if t not in _OPTIONAL_SUFFIX] or tokens
    scored: list[tuple[float, int, int]] = []
    for i, (n, p) in enumerate(zip(snap.lower_names, snap.lower_paths)):
        if mask is not None and not mask[i]:
            continue
        if exclude and i in exclude:
            continue
        in_name = 0
        in_path = 0
        for t in required:
            if t in n:
                in_name += 1
            elif t in p:
                in_path += 1
        if in_name + in_path < len(required):
            continue
        score = (in_name + 0.5 * in_path) / len(required)
        if q in n:
            score = min(1.0, score + 0.25)
        scored.append((score, -len(n), i))
    scored.sort(key=lambda x: (-x[0], -x[1]))
    return [_hit(snap, i, s, "keyword") for s, _, i in scored[:limit]]


def search_semantic(snap: IndexSnapshot, embedder: Embedder, query: str, limit: int,
                    mask: Optional[np.ndarray] = None, exclude: Optional[set[int]] = None,
                    use_content: bool = True, lexical: bool = True) -> list[Hit]:
    """파일명 벡터 유사도와 (있으면) 내용 벡터 유사도 중 큰 값을 의미 점수로 쓰고,
    상위 후보에 연도·숫자·단어 포함 여부에 따른 어휘 보정을 더해 순위를 매긴다."""
    if len(snap) == 0 or embedder is None:
        return []
    qv = embedder.encode_query(query)
    name_sims = snap.emb @ qv
    sims = name_sims.copy()
    content_sims = np.full(len(sims), np.nan, dtype=np.float32)
    basis_content = np.zeros(len(sims), dtype=bool)
    if use_content and len(snap.cemb_rows):
        csims = snap.cemb @ qv
        rows = snap.cemb_rows
        content_sims[rows] = csims
        better = csims > sims[rows]
        sims[rows] = np.maximum(sims[rows], csims)
        basis_content[rows[better]] = True
    if mask is not None:
        sims = np.where(mask, sims, -np.inf)
    if exclude:
        sims[list(exclude)] = -np.inf
    if limit <= 0:
        return []
    # 보정은 상위 후보군(limit 의 5배)에서만 계산해 비용을 제한
    pool = min(max(limit * 5, 50), len(sims))
    cand = np.argpartition(-sims, pool - 1)[:pool]
    cand = cand[np.isfinite(sims[cand])]
    adj = np.zeros(len(cand), dtype=np.float32)
    if lexical:
        years, nums, words = _query_parts(split_tokens(query))
        if years or nums or words:
            for j, i in enumerate(cand):
                adj[j] = lexical_adjust(snap.lower_paths[i], snap.lower_names[i], years, nums, words)
    final = sims[cand] + adj
    order = np.argsort(-final)[:limit]
    hits = []
    for j in order:
        i = int(cand[j])
        h = _hit(snap, i, final[j], "semantic", "content" if basis_content[i] else "name")
        h.name_sim = float(name_sims[i])
        h.content_sim = float(content_sims[i]) if np.isfinite(content_sims[i]) else 0.0
        h.lex_adjust = float(adj[j])
        hits.append(h)
    return hits


def search(snap: IndexSnapshot, embedder: Optional[Embedder], query: str, top_k: int = 30,
           exts: Optional[Sequence[str]] = None, use_content: bool = True, lexical: bool = True) -> SearchResults:
    query = normalize_query(query)
    if not query:
        return SearchResults(query, [], [], [])
    mask = _ext_mask(snap, exts)
    exact = search_exact(snap, query, mask)
    exact_idx = {h.index for h in exact}
    keyword = search_keyword(snap, query, top_k, mask, exclude=exact_idx)
    semantic = (search_semantic(snap, embedder, query, top_k, mask, exclude=exact_idx, use_content=use_content,
                                lexical=lexical)
                if embedder else [])
    return SearchResults(query, exact, keyword, semantic)
