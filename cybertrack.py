import os
from pathlib import Path
import sys
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

# Ensure backend/ is on sys.path
BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core.config import settings
from app.core.database import Base, get_db
from app.main import app
from app.services.ioc_engine import seed_synthetic_iocs


@pytest.fixture()
def test_client(tmp_path, monkeypatch):
    db_file = tmp_path / "test_cyber_triage.db"
    originals_dir = tmp_path / "storage" / "originals"
    working_dir = tmp_path / "storage" / "working"
    reports_dir = tmp_path / "reports"
    originals_dir.mkdir(parents=True, exist_ok=True)
    working_dir.mkdir(parents=True, exist_ok=True)
    reports_dir.mkdir(parents=True, exist_ok=True)

    monkeypatch.setattr(settings, "ORIGINALS_DIR", originals_dir)
    monkeypatch.setattr(settings, "WORKING_DIR", working_dir)
    monkeypatch.setattr(settings, "REPORTS_DIR", reports_dir)

    test_engine = create_engine(
        f"sqlite:///{db_file.as_posix()}",
        connect_args={"check_same_thread": False},
        future=True,
    )

    @event.listens_for(test_engine, "connect")
    def _pragma(dbapi_conn, _):
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA foreign_keys=ON")
        cur.close()

    TestingSessionLocal = sessionmaker(
        autocommit=False, autoflush=False, bind=test_engine, future=True
    )
    Base.metadata.create_all(bind=test_engine)

    seed_db = TestingSessionLocal()
    try:
        seed_synthetic_iocs(seed_db)
    finally:
        seed_db.close()

    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as client:
        yield client, tmp_path, TestingSessionLocal
    app.dependency_overrides.clear()
    test_engine.dispose()
