from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_health_returns_ok() -> None:
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_static_kherson_mount_accessible() -> None:
    response = client.get("/static/kherson/.gitkeep")
    assert response.status_code == 200
