from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from loguru import logger
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from src.config import get_settings

_engine = None
_session_factory = None


def init_engine() -> None:
    """Initialize the SQLAlchemy async engine with configured DB settings."""
    global _engine, _session_factory
    settings = get_settings()
    db_url = settings.postgres_host
    _engine = create_async_engine(db_url, echo=settings.db_echo)
    _session_factory = async_sessionmaker(bind=_engine, expire_on_commit=False)
    logger.info("Database engine initialized | echo={}", settings.db_echo)


async def close_engine() -> None:
    """Close the SQLAlchemy async engine."""
    global _engine, _session_factory
    if _engine is not None:
        await _engine.dispose()
        _engine = None
        _session_factory = None


@asynccontextmanager
async def get_session() -> AsyncIterator[AsyncSession]:
    """Provide a new SQLAlchemy async session."""
    if _session_factory is None:
        raise RuntimeError("Session factory is not initialized. Call init_engine first.")
    async with _session_factory() as session:
        yield session
