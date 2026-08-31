"""
SQLAlchemy engine and session management.

One engine per process, one session per request. We use the standard
FastAPI dependency pattern (get_db) so every route gets a fresh session
that is always closed, even if the request raises an exception.
"""

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, declarative_base

from app.core.config import get_settings

settings = get_settings()

# pool_pre_ping avoids "server closed the connection unexpectedly" errors
# after Postgres has been idle -- worth the tiny overhead in a project
# that talks to a containerized DB that may restart.
engine = create_engine(settings.database_url, pool_pre_ping=True)

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

Base = declarative_base()


def get_db():
    """
    FastAPI dependency: yields a DB session and guarantees it's closed
    after the request, regardless of success or failure.
    """
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()