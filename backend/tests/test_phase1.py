import os
import sys
from pathlib import Path

os.environ["DATABASE_URL"] = "sqlite:///./test_phase1.db"
os.environ["DEMO_MODE"] = "true"

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient
from app.main import app
from app.database import Base, engine, SessionLocal
from app.models import Product, Supplier, Alias, User
from app.seed import SAMPLE_INVOICES_DIR


def setup_module():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)


def teardown_module():
    engine.dispose()
    db_file = Path("test_phase1.db")
    if db_file.exists():
        db_file.unlink()


def test_health_and_seed_and_auth():
    with TestClient(app) as client:
        r = client.get("/health")
        assert r.status_code == 200
        assert r.json()["status"] == "ok"
        assert "demo_mode" in r.json()

        db = SessionLocal()
        try:
            assert db.query(User).count() == 2
            assert db.query(Product).count() == 40
            assert db.query(Product).filter(Product.is_loose.is_(True)).count() == 10
            assert db.query(Supplier).count() == 3
            assert db.query(Alias).count() > 40
        finally:
            db.close()

        assert (SAMPLE_INVOICES_DIR / "invoice_murugan_1.png").exists()
        assert (SAMPLE_INVOICES_DIR / "invoice_lakshmi_2.png").exists()

        # Login as Owner
        r_login = client.post("/auth/login", json={"email": "owner@voicestock.in", "password": "owner123"})
        assert r_login.status_code == 200
        token = r_login.json()["access_token"]
        assert r_login.json()["user"]["role"] == "owner"

        # Preferred language persistence
        r_lang = client.patch(
            "/auth/language",
            json={"preferred_language": "ta"},
            headers={"Authorization": f"Bearer {token}"},
        )
        assert r_lang.status_code == 200
        assert r_lang.json()["preferred_language"] == "ta"

        # Dynamic data checks
        r_demo = client.get("/demo-sentences")
        assert r_demo.status_code == 200
        assert isinstance(r_demo.json()["sentences"], list)
