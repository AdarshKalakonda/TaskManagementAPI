"""Database engine, session, and table setup for the Task Management API."""

from typing import Generator

from sqlmodel import Session, SQLModel, create_engine

DATABASE_URL = "sqlite:///data/tasks.db"

engine = create_engine(DATABASE_URL, connect_args={"check_same_thread": False})


def create_db_and_tables() -> None:
    """Create all SQLModel tables in the database."""

    SQLModel.metadata.create_all(engine)


def get_session() -> Generator[Session, None, None]:
    """Yield a database session, closing it when the request finishes."""

    with Session(engine) as session:
        yield session
