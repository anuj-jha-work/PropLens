from collections.abc import Generator
from importlib import import_module
from typing import Any, cast

from pgvector.psycopg import register_vector
from psycopg import Connection
from sqlalchemy import create_engine, event, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import get_settings


class Base(DeclarativeBase):
    pass


def create_database_engine() -> Engine:
    return create_engine(
        get_settings().database_url,
        pool_pre_ping=True,
        connect_args={"prepare_threshold": 0},
    )


engine = create_database_engine()
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


@event.listens_for(engine, "connect")
def _register_vector_type(connection, _connection_record) -> None:
    with connection.cursor() as cursor:
        cursor.execute("SELECT EXISTS (SELECT 1 FROM pg_extension WHERE extname = 'vector')")
        if cursor.fetchone()[0]:
            register_vector(connection)


def get_db() -> Generator[Session, None, None]:
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()


def initialize_database() -> None:
    # Import registers mapped tables before SQLAlchemy creates their metadata.
    import_module("app.models")

    with engine.begin() as connection:
        connection.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
        register_vector(cast(Connection[Any], connection.connection.driver_connection))
        Base.metadata.create_all(bind=connection)
