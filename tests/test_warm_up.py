from fastapi.testclient import TestClient

from app import agent
from app.main import app
from app.settings import settings


def configure(monkeypatch, key="k"):
    monkeypatch.setattr(settings, "azure_openai_endpoint", "https://fake.openai.azure.com/")
    monkeypatch.setattr(settings, "azure_openai_api_key", key)
    monkeypatch.setattr(settings, "azure_openai_api_version", "2024-10-21")
    monkeypatch.setattr(agent, "_llm", None)


def test_warm_up_builds_the_client_when_configured(monkeypatch):
    configure(monkeypatch)
    assert agent.warm_up() is True and agent._llm is not None


def test_warm_up_skips_without_azure(monkeypatch):
    configure(monkeypatch, key="")
    assert agent.warm_up() is False and agent._llm is None


def test_warm_up_failure_never_blocks_startup(monkeypatch):
    configure(monkeypatch)

    def boom():
        raise RuntimeError("bad config")
    monkeypatch.setattr(agent, "_structured_llm", boom)
    assert agent.warm_up() is False
    with TestClient(app) as c:  # lifespan runs warm_up
        assert c.get("/health").status_code == 200


def test_temperature_comes_from_settings(monkeypatch):
    configure(monkeypatch)
    monkeypatch.setattr(settings, "agent_temperature", 0.0)
    agent.warm_up()
    assert agent._llm.first.temperature == 0.0
