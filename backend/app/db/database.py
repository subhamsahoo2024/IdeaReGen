from typing import AsyncGenerator
from sqlalchemy import event, text
from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase

from app.core.config import DATABASE_URL


class Base(DeclarativeBase):
    pass


# Async engine configured with aiosqlite
engine = create_async_engine(
    DATABASE_URL,
    echo=False,
    connect_args={"check_same_thread": False},
)

# Enforce foreign key constraints for SQLite
@event.listens_for(engine.sync_engine, "connect")
def set_sqlite_pragma(dbapi_connection, connection_record):
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.close()


# Async session factory
async_session_factory = async_sessionmaker(
    bind=engine,
    class_=AsyncSession,
    expire_on_commit=False,
    autocommit=False,
    autoflush=False,
)


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    """
    FastAPI dependency yielding an async database session.
    """
    async with async_session_factory() as session:
        try:
            yield session
        except Exception:
            await session.rollback()
            raise
        finally:
            await session.close()


async def init_db() -> None:
    """
    Creates all database tables on application startup and ensures schema columns exist.
    """
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

        def _migrate_columns(sync_conn):
            res = sync_conn.execute(text("PRAGMA table_info(project_artifacts);"))
            cols = [row[1] for row in res.fetchall()]
            if "status" not in cols:
                sync_conn.execute(
                    text("ALTER TABLE project_artifacts ADD COLUMN status VARCHAR(20) DEFAULT 'ready';")
                )
            if "summary" not in cols:
                sync_conn.execute(text("ALTER TABLE project_artifacts ADD COLUMN summary TEXT;"))

            # Migrate literature_cache columns if missing
            res_lit = sync_conn.execute(text("PRAGMA table_info(literature_cache);"))
            lit_cols = [row[1] for row in res_lit.fetchall()]
            if lit_cols:
                if "citation_key" not in lit_cols:
                    sync_conn.execute(text("ALTER TABLE literature_cache ADD COLUMN citation_key VARCHAR(100);"))
                if "venue" not in lit_cols:
                    sync_conn.execute(text("ALTER TABLE literature_cache ADD COLUMN venue VARCHAR(255) DEFAULT 'arXiv';"))
                if "relevance_score" not in lit_cols:
                    sync_conn.execute(text("ALTER TABLE literature_cache ADD COLUMN relevance_score FLOAT DEFAULT 0.0;"))
                if "category" not in lit_cols:
                    sync_conn.execute(text("ALTER TABLE literature_cache ADD COLUMN category VARCHAR(50) DEFAULT 'methodology';"))

            # Migrate generated_documents columns if missing
            res_gen = sync_conn.execute(text("PRAGMA table_info(generated_documents);"))
            gen_cols = [row[1] for row in res_gen.fetchall()]
            if gen_cols and "status" not in gen_cols:
                sync_conn.execute(
                    text("ALTER TABLE generated_documents ADD COLUMN status VARCHAR(20) DEFAULT 'ready';")
                )

        await conn.run_sync(_migrate_columns)
