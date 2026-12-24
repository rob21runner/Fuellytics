from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker, declarative_base
from dotenv import load_dotenv
import os

load_dotenv()
SQLALCHEMY_DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./fuel.db")
if SQLALCHEMY_DATABASE_URL.startswith("postgresql://"):
    SQLALCHEMY_DATABASE_URL = SQLALCHEMY_DATABASE_URL.replace("postgresql://", "postgresql+psycopg://", 1)
if os.getenv("ENVIRONMENT") == "production" and not SQLALCHEMY_DATABASE_URL.startswith("postgresql"):
    raise RuntimeError("Production requires a PostgreSQL DATABASE_URL")

engine = create_engine(
    SQLALCHEMY_DATABASE_URL,
    connect_args={"check_same_thread": False} if SQLALCHEMY_DATABASE_URL.startswith("sqlite") else {"connect_timeout": 5},
    pool_pre_ping=True,
)

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

Base = declarative_base()

# Fuel and OSM jobs can prepare independently. Serialize their DB write phases
# to avoid cross-worker row-lock cycles; ordinary HTTP reads never take this lock.
STATION_WRITE_LOCK = 384759212


def lock_station_writes(connection):
    if connection.dialect.name == "postgresql":
        connection.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": STATION_WRITE_LOCK})

def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
