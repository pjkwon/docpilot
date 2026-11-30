"""로컬 임베딩 모델은 (모델, 장치)별로 프로세스 안에서 한 번만 로드해 공유한다."""
from __future__ import annotations

import numpy as np

from docpilot.search import embedding


class _FakeSentenceTransformer:
    loads: list[tuple[str, str]] = []

    def __init__(self, name: str, device: str = "cpu") -> None:
        type(self).loads.append((name, device))

    def get_sentence_embedding_dimension(self) -> int:
        return 3

    def encode(self, text):
        return np.zeros((len(text), 3)) if isinstance(text, list) else np.zeros(3)


def _patch(monkeypatch):
    _FakeSentenceTransformer.loads = []
    monkeypatch.setattr("sentence_transformers.SentenceTransformer", _FakeSentenceTransformer)
    monkeypatch.setattr(embedding, "_MODEL_CACHE", {})


def test_same_model_and_device_loads_once(monkeypatch):
    _patch(monkeypatch)
    embedding.sentence_embed_fn("m1")
    embedding.sentence_embed_fn("m1")
    embedding.sentence_embed_fn("m2")
    embedding.sentence_embed_fn("m1", device="cuda")

    assert _FakeSentenceTransformer.loads == [("m1", "cpu"), ("m2", "cpu"), ("m1", "cuda")]


def test_default_embed_fn_instances_share_one_model(monkeypatch):
    _patch(monkeypatch)
    first, second = embedding.default_embed_fn(), embedding.default_embed_fn()
    first("가")
    second("나")
    embedding.sentence_embed_fn(embedding._DEFAULT_MODEL)  # 같은 모델·장치면 기본 함수와도 공유

    assert _FakeSentenceTransformer.loads == [(embedding._DEFAULT_MODEL, "cpu")]
