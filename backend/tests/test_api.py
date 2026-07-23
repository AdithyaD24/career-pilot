import os

os.environ["DATABASE_URL"] = "sqlite:///./test_career_pilot.db"

from fastapi.testclient import TestClient

from app.database import Base, engine
from app.main import app


def setup_function():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)


def test_health_check():
    with TestClient(app) as client:
        response = client.get("/health")
        assert response.status_code == 200
        assert response.json() == {"status": "healthy"}


def test_create_and_filter_job():
    payload = {
        "company": "Acme",
        "role": "Python Engineer",
        "location": "Remote",
        "work_mode": "remote",
        "status": "applied",
        "min_ctc": 7,
        "max_ctc": 9,
        "skills": ["Python", "FastAPI", "PostgreSQL"],
    }
    with TestClient(app) as client:
        created = client.post("/api/jobs", json=payload)
        assert created.status_code == 201
        assert created.json()["match_score"] >= 90

        response = client.get("/api/jobs", params={"status": "applied", "search": "python"})
        assert response.status_code == 200
        assert any(job["company"] == "Acme" for job in response.json())

