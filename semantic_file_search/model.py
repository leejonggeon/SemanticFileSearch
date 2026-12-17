"""ONNX Runtime 기반 다국어 문장 임베더 (PyTorch 불필요).

기본 모델: intfloat/multilingual-e5-small 의 ONNX int8 변환본 (Xenova/multilingual-e5-small, 약 118MB).
한국어/영어 등 100개 언어를 동일 벡터 공간에 매핑하며, 파일명 수준의 짧은 텍스트에서
paraphrase-multilingual-MiniLM-L12-v2 보다 한국어 검색 정확도가 높다.
"""

from __future__ import annotations

import os
import threading
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional, Sequence

import numpy as np

MAX_TOKENS = 64
MAX_TOKENS_CONTENT = 256
ProgressCB = Callable[[str, int, int], None]  # (message, done, total)


@dataclass(frozen=True)
class ModelSpec:
    name: str
    repo: str
    dim: int
    query_prefix: str = ""
    passage_prefix: str = ""
    # 로컬 파일명 -> (HF 저장소 내 경로, 대략적 크기 바이트)
    files: dict[str, tuple[str, int]] = field(default_factory=dict)


MODEL_PRESETS: dict[str, ModelSpec] = {
    "multilingual-e5-small": ModelSpec(
        name="multilingual-e5-small",
        repo="Xenova/multilingual-e5-small",
        dim=384,
        query_prefix="query: ",
        passage_prefix="passage: ",
        files={"model.onnx": ("onnx/model_quantized.onnx", 118_308_185),
               "tokenizer.json": ("tokenizer.json", 17_082_730)},
    ),
    "paraphrase-multilingual-MiniLM-L12-v2": ModelSpec(
        name="paraphrase-multilingual-MiniLM-L12-v2",
        repo="Xenova/paraphrase-multilingual-MiniLM-L12-v2",
        dim=384,
        files={"model.onnx": ("onnx/model_quantized.onnx", 118_308_126),
               "tokenizer.json": ("tokenizer.json", 17_082_913)},
    ),
}
DEFAULT_MODEL = "multilingual-e5-small"


def get_spec(name: Optional[str]) -> ModelSpec:
    return MODEL_PRESETS.get(name or DEFAULT_MODEL, MODEL_PRESETS[DEFAULT_MODEL])


def find_model_dir(spec: ModelSpec, candidates: Sequence[Path]) -> Optional[Path]:
    for base in candidates:
        d = base / spec.name
        if all((d / name).is_file() for name in spec.files):
            return d
    return None


def download_model(spec: ModelSpec, base_dir: Path, progress: Optional[ProgressCB] = None,
                   cancel: Optional[threading.Event] = None) -> Path:
    """누락된 모델 파일을 Hugging Face 에서 base_dir/<model name>/ 에 내려받는다."""
    target = base_dir / spec.name
    target.mkdir(parents=True, exist_ok=True)
    for local_name, (remote, approx) in spec.files.items():
        dest = target / local_name
        if dest.is_file():
            continue
        url = f"https://huggingface.co/{spec.repo}/resolve/main/{remote}"
        tmp = dest.with_suffix(dest.suffix + ".part")
        req = urllib.request.Request(url, headers={"User-Agent": "SemanticFileSearch/0.1"})
        with urllib.request.urlopen(req, timeout=60) as resp, open(tmp, "wb") as fh:
            total = int(resp.headers.get("Content-Length") or approx)
            done = 0
            while True:
                if cancel is not None and cancel.is_set():
                    fh.close()
                    tmp.unlink(missing_ok=True)
                    raise InterruptedError("모델 다운로드가 취소되었습니다.")
                chunk = resp.read(1 << 20)
                if not chunk:
                    break
                fh.write(chunk)
                done += len(chunk)
                if progress:
                    progress(f"모델 다운로드 중: {local_name}", done, total)
        os.replace(tmp, dest)
    return target


class Embedder:
    """문장 -> L2 정규화된 float32 벡터."""

    def __init__(self, model_dir: Path, spec: ModelSpec = MODEL_PRESETS[DEFAULT_MODEL], num_threads: int = 0):
        import onnxruntime as ort

        self.spec = spec
        self.model_dir = Path(model_dir)
        tok_path = self.model_dir / "tokenizer.json"
        self.tokenizer = self._load_tokenizer(tok_path, MAX_TOKENS)
        self.tokenizer_long = self._load_tokenizer(tok_path, MAX_TOKENS_CONTENT)

        so = ort.SessionOptions()
        so.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
        if num_threads:
            so.intra_op_num_threads = num_threads
        so.log_severity_level = 3
        self.session = ort.InferenceSession(str(self.model_dir / "model.onnx"), so,
                                            providers=["CPUExecutionProvider"])
        self.input_names = {i.name for i in self.session.get_inputs()}
        self.output_name = self.session.get_outputs()[0].name
        self.dim = spec.dim

    @staticmethod
    def _load_tokenizer(path: Path, max_tokens: int):
        """tokenizers 0.x(enable_* API) 와 1.x(compile API) 모두 지원."""
        from tokenizers import Tokenizer

        tok = Tokenizer.from_file(str(path))
        if hasattr(tok, "enable_truncation"):
            pad_token = next((t for t in ("<pad>", "[PAD]") if tok.token_to_id(t) is not None), None)
            if pad_token is None:
                raise RuntimeError("토크나이저에서 패딩 토큰을 찾을 수 없습니다.")
            tok.enable_truncation(max_length=max_tokens)
            tok.enable_padding(pad_id=tok.token_to_id(pad_token), pad_token=pad_token)
            return tok
        from tokenizers import Padding, Truncation

        tok.truncation = Truncation(max_length=max_tokens)
        if tok.padding is None:
            probe = tok.compile()
            pad_token = next((t for t in ("<pad>", "[PAD]") if probe.token_to_id(t) is not None), None)
            if pad_token is None:
                raise RuntimeError("토크나이저에서 패딩 토큰을 찾을 수 없습니다.")
            tok.padding = Padding(pad_id=probe.token_to_id(pad_token), pad_token=pad_token)
        return tok.compile()

    def _run_batch(self, texts: list[str], long: bool = False) -> np.ndarray:
        encs = (self.tokenizer_long if long else self.tokenizer).encode_batch(texts)
        ids = np.asarray([e.ids for e in encs], dtype=np.int64)
        mask = np.asarray([e.attention_mask for e in encs], dtype=np.int64)
        feeds = {"input_ids": ids, "attention_mask": mask}
        if "token_type_ids" in self.input_names:
            feeds["token_type_ids"] = np.zeros_like(ids)
        feeds = {k: v for k, v in feeds.items() if k in self.input_names}
        hidden = self.session.run([self.output_name], feeds)[0]  # (B, T, H)
        m = mask[..., None].astype(np.float32)
        pooled = (hidden * m).sum(axis=1) / np.maximum(m.sum(axis=1), 1e-9)
        norm = np.linalg.norm(pooled, axis=1, keepdims=True)
        return (pooled / np.maximum(norm, 1e-12)).astype(np.float32)

    def encode(self, texts: Sequence[str], batch_size: int = 64,
               progress: Optional[Callable[[int, int], None]] = None,
               cancel: Optional[threading.Event] = None, prefix: str = "", long: bool = False) -> np.ndarray:
        if not texts:
            return np.zeros((0, self.dim), dtype=np.float32)
        texts = [prefix + t for t in texts] if prefix else list(texts)
        if long:
            batch_size = max(1, batch_size // 4)
        # 길이순 정렬로 패딩 낭비를 줄인 뒤 원래 순서로 복원
        order = sorted(range(len(texts)), key=lambda i: len(texts[i]))
        out = np.empty((len(texts), self.dim), dtype=np.float32)
        for start in range(0, len(order), batch_size):
            if cancel is not None and cancel.is_set():
                raise InterruptedError("임베딩이 취소되었습니다.")
            idx = order[start:start + batch_size]
            out[idx] = self._run_batch([texts[i] for i in idx], long=long)
            if progress:
                progress(min(start + batch_size, len(order)), len(order))
        return out

    def encode_passages(self, texts: Sequence[str], **kw) -> np.ndarray:
        return self.encode(texts, prefix=self.spec.passage_prefix, **kw)

    def encode_contents(self, texts: Sequence[str], **kw) -> np.ndarray:
        """파일 내용 발췌용: 더 긴 토큰 길이로 인코딩."""
        return self.encode(texts, prefix=self.spec.passage_prefix, long=True, **kw)

    def encode_query(self, text: str) -> np.ndarray:
        return self.encode([text], prefix=self.spec.query_prefix)[0]
