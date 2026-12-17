import pytest
from pydantic import ValidationError

from studiohub_assistant.config import Settings, is_inside


@pytest.mark.parametrize(
    "url",
    ["http://127.0.0.1:11434", "http://192.168.1.50:11434", "http://10.0.0.5", "http://model:11434", "http://[::1]:1"],
)
def test_an_address_inside_the_studio_is_accepted(url):
    assert is_inside(url)


@pytest.mark.parametrize(
    "url",
    [
        "https://ollama.com",
        "https://api.example.com/v1",
        "http://8.8.8.8",
        "http://127.0.0.1.example.com",
        "http://2130706433",
        "http://0x7f000001",
        "http://0.0.0.0:11434",
        "http://169.254.169.254",
        "http://user:secret@127.0.0.1",
        "file:///etc/passwd",
        "http://",
        "model:11434",
    ],
)
def test_any_other_address_is_refused(url):
    assert not is_inside(url)
    with pytest.raises(ValidationError):
        Settings(model_url=url)


@pytest.mark.parametrize("model", ["gpt-oss:20b-cloud", "qwen3:cloud", "Big:CLOUD", "registry.example.com/x/y", ""])
def test_a_model_that_would_run_elsewhere_is_refused(model):
    with pytest.raises(ValidationError):
        Settings(model=model)


def test_the_environment_is_read(monkeypatch):
    monkeypatch.setenv("ASSISTANT_MODEL_URL", "http://model:11434/")
    assert Settings().model_url == "http://model:11434"
    monkeypatch.setenv("ASSISTANT_MODEL_URL", "https://ollama.com")
    with pytest.raises(ValidationError):
        Settings()


@pytest.mark.parametrize("people", ["ana", "ana@example.test bo@example.test", "everyone,ana@example.test", "@", "*"])
def test_a_list_of_people_that_cannot_be_read_stops_the_start(people):
    with pytest.raises(ValidationError):
        Settings(people=people)
