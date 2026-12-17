import httpx
import pytest
from starlette.testclient import TestClient

from studiohub_assistant.app import create_app
from studiohub_assistant.config import Settings
from studiohub_assistant.model import ModelClient


@pytest.mark.parametrize(("models", "code"), [([{"name": "qwen3.5:9b"}], 200), ([], 503)])
def test_health(models, code):
    transport = httpx.MockTransport(lambda request: httpx.Response(200, json={"models": models}))
    model = ModelClient(Settings(model="qwen3.5:9b"), transport=transport)
    with TestClient(create_app(model=model)) as client:
        assert client.get("/assistant/v1/health/live").status_code == 200
        answer = client.get("/assistant/v1/health/ready")
        assert answer.status_code == code
        assert "qwen" not in answer.text
        assert client.get("/docs").status_code == 404
