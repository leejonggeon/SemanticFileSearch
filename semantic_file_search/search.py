"""정확 일치 · 키워드 일치 · 의미 유사 검색."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional, Sequence

import numpy as np

from .indexer import IndexSnapshot
from .model import Embedder
from .textnorm import normalize_query, split_tokens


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
    """모든 쿼리 토큰이 파일명 또는 경로에 부분 문자열로 포함되는 파일.

    점수: 파일명에 포함된 토큰 비율(0~1)을 우선, 경로에만 있는 토큰은 절반 가중치.
    """
    q = query.lower()
    tokens = list(dict.fromkeys(split_tokens(query))) or [q]
    scored: list[tuple[float, int, int]] = []
    for i, (n, p) in enumerate(zip(snap.lower_names, snap.lower_paths)):
        if mask is not None and not mask[i]:
            continue
        if exclude and i in exclude:
            continue
        in_name = 0
        in_path = 0
        for t in tokens:
            if t in n:
                in_name += 1
            elif t in p:
                in_path += 1
        if in_name + in_path < len(tokens):
            continue
        score = (in_name + 0.5 * in_path) / len(tokens)
        if q in n:
            score = min(1.0, score + 0.25)
        scored.append((score, -len(n), i))
    scored.sort(key=lambda x: (-x[0], -x[1]))
    return [_hit(snap, i, s, "keyword") for s, _, i in scored[:limit]]


def search_semantic(snap: IndexSnapshot, embedder: Embedder, query: str, limit: int,
                    mask: Optional[np.ndarray] = None, exclude: Optional[set[int]] = None,
                    use_content: bool = True) -> list[Hit]:
    """파일명 벡터 유사도와 (있으면) 내용 벡터 유사도 중 큰 값으로 순위를 매긴다."""
    if len(snap) == 0 or embedder is None:
        return []
    qv = embedder.encode_query(query)
    sims = snap.emb @ qv
    basis_content = np.zeros(len(sims), dtype=bool)
    if use_content and len(snap.cemb_rows):
        csims = snap.cemb @ qv
        rows = snap.cemb_rows
        better = csims > sims[rows]
        sims[rows] = np.maximum(sims[rows], csims)
        basis_content[rows[better]] = True
    if mask is not None:
        sims = np.where(mask, sims, -np.inf)
    if exclude:
        sims[list(exclude)] = -np.inf
    k = min(limit, len(sims))
    if k <= 0:
        return []
    top = np.argpartition(-sims, k - 1)[:k]
    top = top[np.argsort(-sims[top])]
    return [_hit(snap, int(i), sims[i], "semantic", "content" if basis_content[i] else "name")
            for i in top if np.isfinite(sims[i])]


def search(snap: IndexSnapshot, embedder: Optional[Embedder], query: str, top_k: int = 30,
           exts: Optional[Sequence[str]] = None, use_content: bool = True) -> SearchResults:
    query = normalize_query(query)
    if not query:
        return SearchResults(query, [], [], [])
    mask = _ext_mask(snap, exts)
    exact = search_exact(snap, query, mask)
    exact_idx = {h.index for h in exact}
    keyword = search_keyword(snap, query, top_k, mask, exclude=exact_idx)
    semantic = (search_semantic(snap, embedder, query, top_k, mask, exclude=exact_idx, use_content=use_content)
                if embedder else [])
    return SearchResults(query, exact, keyword, semantic)
