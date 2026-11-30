"""RAG 검색(generate()·retrieve_context())이 search()와 같은 hybrid()를 쓰는지, 그리고 폴백 동작."""
from __future__ import annotations

import importlib
from unittest.mock import MagicMock, patch

import pytest

from docpilot.exceptions import SearchError
from docpilot.mapping import rag
from docpilot.mapping.base import TemplateSection
from docpilot.search.models import SearchResult

# docpilot.search 패키지가 hybrid 함수를 다시 내보내서 "docpilot.search.hybrid" 경로는 함수로 풀린다 —
# rag._retrieve가 import하는 모듈 객체를 직접 패치한다.
_hybrid_mod = importlib.import_module("docpilot.search.hybrid")


def _r(chunk_id: int) -> SearchResult:
    return SearchResult(chunk_id=chunk_id, document_id=1, source="f.txt", content=f"내용{chunk_id}", score=0.5)


class TestHybridMorphemeFailure:
    def test_vector_only_when_query_has_no_morphemes(self):
        from docpilot.search.hybrid import hybrid
        embed_fn = MagicMock(return_value=[0.1] * 4)
        with (
            patch("docpilot.search.hybrid.morpheme.search",
                  side_effect=SearchError("No morphemes extracted from query")),
            patch("docpilot.search.embedding.search", return_value=[_r(7)]),
        ):
            results = hybrid("the", embed_fn=embed_fn, top_k=5)
        assert [r.chunk_id for r in results] == [7]

    def test_missing_kiwipiepy_still_raises(self):
        """DocPilot.search()가 exact 검색으로 대체할 수 있도록 kiwipiepy 미설치는 그대로 올린다."""
        from docpilot.search.hybrid import hybrid
        err = SearchError("kiwipiepy is required: pip install kiwipiepy")
        err.__cause__ = ImportError("kiwipiepy")
        with (
            patch("docpilot.search.hybrid.morpheme.search", side_effect=err),
            pytest.raises(SearchError, match="kiwipiepy"),
        ):
            hybrid("테스트", embed_fn=MagicMock(return_value=[0.1] * 4), top_k=5)


class TestRagRetrieve:
    def test_uses_hybrid_with_given_weights(self, monkeypatch):
        calls: dict = {}

        def fake_hybrid(query, **kwargs):
            calls.update(kwargs)
            return [_r(1), _r(2)]

        monkeypatch.setattr(_hybrid_mod, "hybrid", fake_hybrid)
        results = rag._retrieve(
            [TemplateSection(name="개요")], embed_fn=None, top_k=1, use_reranker=False,
            filters=None, bm25_weight=2.0, vec_weight=0.5,
        )
        assert calls["bm25_weight"] == 2.0 and calls["vec_weight"] == 0.5
        assert calls["or_fallback"] is False  # 섹션 이름을 이어 붙인 질의라 먼저 AND로
        assert [r.chunk_id for r in results] == [1]  # top_k로 자름

    def test_falls_back_to_morpheme_or_when_nothing_found(self, monkeypatch):
        monkeypatch.setattr(_hybrid_mod, "hybrid", lambda query, **kw: [])
        monkeypatch.setattr(
            "docpilot.search.morpheme.search",
            lambda query, top_k, or_fallback, filters: [_r(9)] if or_fallback else [],
        )
        results = rag._retrieve(
            [TemplateSection(name="개요")], embed_fn=None, top_k=3, use_reranker=False, filters=None,
        )
        assert [r.chunk_id for r in results] == [9]

    def test_vector_only_when_morpheme_search_unavailable(self, monkeypatch):
        def broken_hybrid(query, **kw):
            raise SearchError("kiwipiepy is required")

        monkeypatch.setattr(_hybrid_mod, "hybrid", broken_hybrid)
        monkeypatch.setattr("docpilot.search.embedding.search", lambda q, fn, top_k, filters: [_r(5)])
        results = rag._retrieve(
            [TemplateSection(name="개요")], embed_fn=lambda t: [0.1], top_k=3,
            use_reranker=False, filters=None,
        )
        assert [r.chunk_id for r in results] == [5]
