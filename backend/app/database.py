from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from app.config import settings


class Base(DeclarativeBase):
    pass


# A query that runs longer than 30 seconds is stopped, so one slow page cannot block every salon.
_postgres = settings.database_url.startswith("postgresql")
engine = create_engine(settings.database_url, pool_pre_ping=True, **({
    "pool_size": settings.db_pool_size, "max_overflow": 10, "pool_timeout": 10, "pool_recycle": 1800,
    "connect_args": {"connect_timeout": 10, "options": "-c statement_timeout=30000 -c idle_in_transaction_session_timeout=120000"},
} if _postgres else {}))
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

