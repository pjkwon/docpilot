"""DocPilot 인스턴스마다 자기 DB를 쓴다 — 다른 DB로 DocPilot을 새로 만들어도 기존 인스턴스는 영향 없음."""
from __future__ import annotations

from pathlib import Path

import pytest

from docpilot import DocPilot
from docpilot.db import client


def _fixed_embed(dim: int):
    """모델 로딩 없이 고정 벡터를 반환하는 embed_fn."""
    def _embed(text):
        vec = [0.1] * dim
        return [vec for _ in text] if isinstance(text, list) else vec
    _embed.dim = dim
    return _embed


@pytest.fixture()
def data_folder(tmp_path: Path) -> Path:
    folder = tmp_path / "data"
    folder.mkdir()
    (folder / "a.txt").write_text("에코플라스틱 공급망 보고서 본문입니다.", encoding="utf-8")
    return folder


def _url(tmp_path: Path, name: str) -> str:
    return f"sqlite:///{(tmp_path / name).as_posix()}"


def test_existing_instance_keeps_its_db_after_another_is_created(tmp_path, data_folder):
    a = DocPilot(api_key="sk-test", database_url=_url(tmp_path, "a.db"), embed_fn=_fixed_embed(768))
    a.index(data_folder)

    b = DocPilot(api_key="sk-test", database_url=_url(tmp_path, "b.db"), embed_fn=_fixed_embed(768))

    assert len(a.search("에코플라스틱", mode="exact")) == 1  # 예전엔 B의 빈 DB를 검색해 0건
    assert b.search("에코플라스틱", mode="exact") == []


def test_instances_with_different_embedding_dims_coexist(tmp_path, data_folder):
    """차원이 다른 임베딩 모델은 DB를 따로 써야 한다 — 두 모델을 한 프로세스에서 비교하는 경우."""
    small = DocPilot(api_key="sk-test", database_url=_url(tmp_path, "s.db"), embed_fn=_fixed_embed(384))
    large = DocPilot(api_key="sk-test", database_url=_url(tmp_path, "l.db"), embed_fn=_fixed_embed(1024))
    small.index(data_folder)
    large.index(data_folder)

    assert small.search("공급망", mode="vector")
    assert large.search("공급망", mode="vector")


def test_template_methods_follow_the_calling_instance(tmp_path, data_folder):
    a = DocPilot(api_key="sk-test", database_url=_url(tmp_path, "a.db"), embed_fn=_fixed_embed(768))
    DocPilot(api_key="sk-test", database_url=_url(tmp_path, "b.db"), embed_fn=_fixed_embed(768))

    with client.use(a._db):
        from docpilot.db import template_store
        template_store.save(
            name="a전용", path=str(tmp_path / "x.xml"), description="A DB에만 있는 템플릿",
            sections_meta={},
        )

    assert "a전용" in a.list_templates()           # 인스턴스로 부르면 그 인스턴스의 DB
    assert "a전용" not in DocPilot.list_templates()  # 클래스로 부르면 기본 DB(마지막에 만든 B)


def test_direct_module_calls_use_last_initialized_db(tmp_path):
    """indexer·search를 직접 부르는 기존 코드는 예전처럼 마지막으로 초기화한 DB를 쓴다."""
    DocPilot(api_key="sk-test", database_url=_url(tmp_path, "a.db"), embed_fn=_fixed_embed(768))
    b = DocPilot(api_key="sk-test", database_url=_url(tmp_path, "b.db"), embed_fn=_fixed_embed(768))

    assert client._get_engine() is b._db.engine
    assert client._engine is b._db.engine  # 하위 호환 전역
