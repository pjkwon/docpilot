"""DB 연결 관리.

연결(엔진·세션 팩토리)은 ``Database`` 객체 하나에 담기고, ``DocPilot`` 인스턴스마다 자기 ``Database``를
가진다. indexer·search·template_store 등은 ``session()``/``is_sqlite()``로 "지금 활성인 DB"를 쓰는데,
활성 DB는 다음 순서로 정해진다:

1. ``use(db)`` 블록 안이면 그 DB — DocPilot 메서드는 항상 자기 DB로 이 블록을 연다
2. 그 밖이면 기본 DB — 마지막 ``init()`` 호출로 만든 연결 (indexer·search 함수를 직접 부를 때)

그래서 서로 다른 DB를 쓰는 DocPilot 인스턴스를 한 프로세스에서 같이 써도 서로의 DB를 건드리지 않는다.
"""
from __future__ import annotations

import re
from collections.abc import Generator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass

from sqlalchemy import create_engine, event, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from docpilot._env import getenv
from docpilot.db.schema import Base, EMBEDDING_DIM
from docpilot.exceptions import SearchError


@dataclass(frozen=True)
class Database:
    """DB 연결 하나 — 엔진, 세션 팩토리, 백엔드 종류("sqlite" | "postgresql")."""
    url: str
    engine: Engine
    session_factory: sessionmaker
    backend: str


# 기본 DB — 마지막 init()으로 정해진다
_default: Database | None = None
# use() 블록이 지정한 DB — 없으면 기본 DB를 쓴다
_current: ContextVar[Database | None] = ContextVar("docpilot_db", default=None)

# 하위 호환 — 예전엔 아래 세 전역이 유일한 연결이었다. 지금은 기본 DB를 가리킨다.
_engine: Engine | None = None
_SessionLocal: sessionmaker | None = None
_backend: str = "sqlite"


def _default_sqlite_url() -> str:
    from pathlib import Path
    return "sqlite:///" + str(Path.home() / "docpilot.db")


def _on_sqlite_connect(dbapi_connection, _) -> None:
    # SQLite는 기본적으로 외래키 제약을 비활성화함.
    # ON DELETE CASCADE가 실제로 동작하려면 연결마다 활성화 필요.
    dbapi_connection.execute("PRAGMA foreign_keys = ON")
    try:
        import sqlite_vec
        dbapi_connection.enable_load_extension(True)
        sqlite_vec.load(dbapi_connection)
        dbapi_connection.enable_load_extension(False)
    except ImportError:
        pass  # sqlite-vec not installed; vector search unavailable


def connect(database_url: str | None = None) -> Database:
    """새 DB 연결을 만든다. 기본 DB는 바꾸지 않는다.

    Defaults to ~/docpilot.db (absolute path) when no URL is provided.
    Pass a PostgreSQL URL or set DOCPILOT_DATABASE_URL to use PostgreSQL + pgvector.
    """
    url = database_url or getenv("DOCPILOT_DATABASE_URL") or _default_sqlite_url()
    backend = "sqlite" if url.startswith("sqlite") else "postgresql"
    engine = create_engine(url, pool_pre_ping=(backend != "sqlite"))
    if backend == "sqlite":
        event.listen(engine, "connect", _on_sqlite_connect)
    factory = sessionmaker(bind=engine, autocommit=False, autoflush=False, expire_on_commit=False)
    return Database(url=url, engine=engine, session_factory=factory, backend=backend)


def init(database_url: str | None = None) -> Database:
    """새 DB 연결을 만들고 기본 DB로 지정한다 (connect() 참고)."""
    global _default, _engine, _SessionLocal, _backend
    db = connect(database_url)
    _default = db
    _engine, _SessionLocal, _backend = db.engine, db.session_factory, db.backend
    return db


@contextmanager
def use(db: Database) -> Generator[Database, None, None]:
    """이 블록 안의 DB 작업(session·create_tables·is_sqlite 등)을 *db*에서 실행한다. 기본 DB는 그대로."""
    token = _current.set(db)
    try:
        yield db
    finally:
        _current.reset(token)


def _active() -> Database:
    db = _current.get() or _default
    if db is None:
        raise SearchError("DB not initialized — call client.init() first")
    return db


_VEC_DIM_RE = re.compile(r"float\[(\d+)\]")


def create_tables(embedding_dim: int | None = None) -> None:
    """Create all tables in the active DB. Sets up sqlite-vec virtual table or pgvector DDL.

    embedding_dim: 벡터 테이블 차원 — 인덱싱·검색에 쓰는 embed_fn의 출력 차원과 같아야 한다.
        None이면 SQLite는 기존 벡터 테이블의 차원을 그대로 쓰고, 새 DB면 EMBEDDING_DIM으로 만든다.
        값을 주면 새 DB는 그 차원으로 만들고, 기존 SQLite DB의 차원과 다르면 SearchError를 던진다.
        PostgreSQL은 기존 embedding 컬럼을 바꾸지 않는다 — 차원이 다르면 첫 삽입 때 pgvector가
        에러를 낸다.
    """
    db = _active()
    engine = db.engine
    Base.metadata.create_all(engine)

    if db.backend == "sqlite":
        with engine.begin() as conn:
            existing_dim = _sqlite_vec_dim(conn, "vec_chunks")
        if embedding_dim is not None and existing_dim is not None and existing_dim != embedding_dim:
            raise SearchError(
                f"임베딩 차원 불일치: DB의 벡터 테이블은 {existing_dim}차원인데 "
                f"현재 임베딩 함수는 {embedding_dim}차원입니다",
                detail=(
                    "임베딩 모델이 바뀌면 기존 벡터와 비교할 수 없습니다. 다른 DB 파일을 지정하거나"
                    "(DocPilot(database_url=...) 또는 DOCPILOT_DATABASE_URL) 기존 DB를 지우고 "
                    "다시 인덱싱하세요."
                ),
            )
        dim = embedding_dim or existing_dim or EMBEDDING_DIM

        with engine.begin() as conn:
            existing = {
                row[1]
                for row in conn.execute(text("PRAGMA table_info(documents)"))
            }
            if "file_hash" not in existing:
                conn.execute(text("ALTER TABLE documents ADD COLUMN file_hash TEXT"))
            if "collection" not in existing:
                conn.execute(text("ALTER TABLE documents ADD COLUMN collection TEXT"))
        with engine.begin() as conn:
            conn.execute(text(
                "CREATE INDEX IF NOT EXISTS ix_documents_collection ON documents(collection)"
            ))
        with engine.begin() as conn:
            conn.execute(text(
                f"CREATE VIRTUAL TABLE IF NOT EXISTS vec_chunks "
                f"USING vec0(chunk_id INTEGER PRIMARY KEY, embedding float[{dim}])"
            ))
            # vec_chunks는 가상 테이블이라 FK CASCADE가 적용되지 않음.
            # chunks 행 삭제 시 대응하는 vec_chunks 행을 트리거로 제거.
            conn.execute(text("""
                CREATE TRIGGER IF NOT EXISTS trg_delete_vec_on_chunk_delete
                AFTER DELETE ON chunks
                BEGIN
                    DELETE FROM vec_chunks WHERE chunk_id = OLD.id;
                END
            """))
            conn.execute(text(
                "CREATE VIRTUAL TABLE IF NOT EXISTS fts_chunks "
                "USING fts5(morphemes, tokenize='unicode61')"
            ))
            conn.execute(text("""
                CREATE TRIGGER IF NOT EXISTS trg_delete_fts_on_chunk_delete
                AFTER DELETE ON chunks
                BEGIN
                    DELETE FROM fts_chunks WHERE rowid = OLD.id;
                END
            """))
            conn.execute(text(
                f"CREATE VIRTUAL TABLE IF NOT EXISTS vec_templates "
                f"USING vec0(template_id INTEGER PRIMARY KEY, embedding float[{dim}])"
            ))
            conn.execute(text(
                "CREATE VIRTUAL TABLE IF NOT EXISTS fts_templates "
                "USING fts5(morphemes, tokenize='unicode61')"
            ))
            conn.execute(text("""
                CREATE TRIGGER IF NOT EXISTS trg_delete_vec_on_template_delete
                AFTER DELETE ON template_records
                BEGIN
                    DELETE FROM vec_templates WHERE template_id = OLD.id;
                END
            """))
            conn.execute(text("""
                CREATE TRIGGER IF NOT EXISTS trg_delete_fts_on_template_delete
                AFTER DELETE ON template_records
                BEGIN
                    DELETE FROM fts_templates WHERE rowid = OLD.id;
                END
            """))
    else:
        with engine.begin() as conn:
            conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
        with engine.begin() as conn:
            dim = embedding_dim or EMBEDDING_DIM
            conn.execute(text(
                f"ALTER TABLE chunks ADD COLUMN IF NOT EXISTS embedding vector({dim})"
            ))
            # 템플릿 설명 임베딩 (template_store가 저장·검색) — 청크와 같은 embed_fn이라 차원도 같다
            conn.execute(text(
                f"ALTER TABLE template_records ADD COLUMN IF NOT EXISTS embedding vector({dim})"
            ))
            conn.execute(text(
                "ALTER TABLE documents ADD COLUMN IF NOT EXISTS file_hash VARCHAR(64)"
            ))
            conn.execute(text(
                "ALTER TABLE documents ADD COLUMN IF NOT EXISTS collection VARCHAR(256)"
            ))
            conn.execute(text(
                "CREATE INDEX IF NOT EXISTS ix_documents_collection ON documents(collection)"
            ))


def _sqlite_vec_dim(conn, table: str) -> int | None:
    """sqlite-vec 가상 테이블의 벡터 차원 — 테이블이 없으면 None."""
    row = conn.execute(
        text("SELECT sql FROM sqlite_master WHERE type = 'table' AND name = :name"), {"name": table}
    ).fetchone()
    if row is None or row[0] is None:
        return None
    match = _VEC_DIM_RE.search(row[0])
    return int(match.group(1)) if match else None


def is_sqlite() -> bool:
    db = _current.get() or _default
    return db is None or db.backend == "sqlite"  # 초기화 전엔 예전처럼 sqlite로 간주


@contextmanager
def session() -> Generator[Session, None, None]:
    """Provide a transactional session scope on the active DB."""
    factory = _get_session_factory()
    db = factory()
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def _get_engine() -> Engine:
    return _active().engine


def _get_session_factory() -> sessionmaker:
    return _active().session_factory
