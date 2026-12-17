"""실제 ONNX 모델이 로컬에 있을 때만 실행되는 품질 테스트."""

from pathlib import Path

import numpy as np
import pytest

from semantic_file_search.config import model_dir_candidates
from semantic_file_search.model import Embedder, find_model_dir, get_spec
from semantic_file_search.textnorm import build_index_text

spec = get_spec(None)
mdir = find_model_dir(spec, model_dir_candidates())
pytestmark = pytest.mark.skipif(mdir is None, reason="모델 파일 없음")

FILES = [r"C:\docs\재무\2024_분기보고서_final.pdf", r"C:\docs\회의\팀미팅_회의록_0612.docx",
         r"C:\photos\여행\제주도_해변.jpg", r"C:\docs\hr\employee_vacation_policy.pdf",
         r"C:\dev\scripts\backup_database.ps1", r"C:\down\설치매뉴얼_v2.pdf"]
CASES = [("지난 분기 매출 보고서", "2024_분기보고서_final.pdf"), ("meeting notes", "팀미팅_회의록_0612.docx"),
         ("beach photo", "제주도_해변.jpg"), ("휴가 규정", "employee_vacation_policy.pdf"),
         ("DB 백업 스크립트", "backup_database.ps1"), ("설치 가이드", "설치매뉴얼_v2.pdf")]


def test_cross_lingual_top1():
    emb = Embedder(mdir, spec)
    M = emb.encode_passages([build_index_text(f) for f in FILES])
    assert M.shape == (len(FILES), spec.dim)
    assert np.allclose(np.linalg.norm(M, axis=1), 1.0, atol=1e-3)
    for q, expected in CASES:
        best = int(np.argmax(M @ emb.encode_query(q)))
        assert Path(FILES[best]).name == expected, q
