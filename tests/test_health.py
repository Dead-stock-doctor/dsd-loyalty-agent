import json
from pathlib import Path

from fastapi.testclient import TestClient

from app import agent
from app.main import app
from app.settings import settings

client = TestClient(app)


def test_health():
    assert client.get("/health").json() == {"service": "loyalty_agent", "status": "ok"}


def test_a2a_task_without_azure_answers_with_the_fallback_offer(monkeypatch):
    monkeypatch.setattr(settings, "azure_openai_api_key", "")
    body = json.loads((Path(__file__).parent / "fixtures" / "task_milk.json").read_text())
    r = client.post("/a2a/tasks", json=body)
    assert r.status_code == 200 and r.json()["action"] == "offer"
    assert r.json()["confidence"] == agent.FALLBACK_CONFIDENCE


def test_settings_load():
    assert settings.env == "dev" and settings.log_level


def test_metrics_endpoint():
    """D61: every service serves Prometheus metrics at /metrics."""
    from fastapi.testclient import TestClient as _Client

    r = _Client(app).get("/metrics")
    assert r.status_code == 200 and "dsd_llm_calls_total" in r.text
