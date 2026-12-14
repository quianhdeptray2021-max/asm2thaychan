import os
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import declarative_base, sessionmaker
from sqlalchemy.pool import NullPool

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")

DATABASE_URL = os.getenv("DATABASE_URL")
if not DATABASE_URL:
    DATABASE_URL = f"sqlite:///{(BASE_DIR / 'orders.db').as_posix()}"
elif DATABASE_URL.startswith("postgres://"):
    DATABASE_URL = DATABASE_URL.replace("postgres://", "postgresql://", 1)

engine_options = {"poolclass": NullPool}
if DATABASE_URL.startswith("sqlite:"):
    engine_options["connect_args"] = {"check_same_thread": False}

engine = create_engine(DATABASE_URL, **engine_options)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()


def initialize_database():
    import models

    Base.metadata.create_all(bind=engine)
    if "product_description" not in {
        column["name"] for column in inspect(engine).get_columns("orders")
    }:
        with engine.begin() as connection:
            connection.execute(
                text("ALTER TABLE orders ADD COLUMN product_description TEXT")
            )


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
