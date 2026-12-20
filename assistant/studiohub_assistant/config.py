"""Settings, read from ``ASSISTANT_*`` environment variables. An address outside the studio is refused at start."""

from __future__ import annotations

import ipaddress
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


def is_inside(url: str) -> bool:
    """
    Whether ``url`` names this machine, a private address or a container (a name without a dot).

    A dotted name is refused even when it is an internal one: whether it stays inside depends on DNS,
    which can change. Use the address or the container's name.
    """
    parts = urlsplit(url)
    host = parts.hostname
    if parts.scheme not in {"http", "https"} or not host or parts.username or parts.password:
        return False
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        # "2130706433" and "0x7f000001" are addresses to the resolver, not names.
        return "." not in host and not host[0].isdigit()
    return (address.is_private or address.is_loopback) and not address.is_unspecified and not address.is_link_local


EVERYONE = "everyone"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="ASSISTANT_", extra="ignore", frozen=True)

    model_url: str = "http://127.0.0.1:11434"
    model: str = "qwen3.8:27b"
    # Tokens the model can read at once: instructions, tools, conversation and the data it answers from.
    context_tokens: int = Field(default=8192, ge=2048)
    max_answer_tokens: int = Field(default=800, ge=64)
    # Seconds without a word from the model before giving up (loading it the first time is slow).
    silence_timeout: float = Field(default=60.0, gt=0)
    total_timeout: float = Field(default=180.0, gt=0)
    # Answers made at once, people waiting behind them, and how long they wait.
    max_running: int = Field(default=1, ge=1)
    max_waiting: int = Field(default=8, ge=0)
    wait_timeout: float = Field(default=45.0, gt=0)
    # After this many failures in a row the model is left alone for `pause_seconds`.
    failures_before_pause: int = Field(default=3, ge=1)
    pause_seconds: float = Field(default=20.0, gt=0)
    # Have the model loaded when the service starts, so that the first person does not wait for it.
    warm_up: bool = False

    # Look things up in several steps when one action is not enough (``further.py``). Codes, names, statuses and dates
    # of records reach the local model then, which otherwise sees none. Off until it has been measured.
    look_further: bool = False
    # After this long the next step has to be the last one. With it the slowest answer takes about half a minute on
    # production's card; a slower card needs longer.
    look_further_seconds: float = Field(default=24.0, gt=0)

    # Prepare a change of several steps the same way (``plans.py``). Needs ``look_further``. The person still confirms.
    plan_changes: bool = False

    # Who may use it, on top of StudioHub's permission `assistant.use`: e-mail addresses separated by commas, or the
    # word `everyone`. Empty: nobody, so that a forgotten setting does not open it to the whole studio.
    people: str = ""

    # StudioHub's own address, and the certificate it is checked against when it is https (the internal one).
    api_url: str = "http://127.0.0.1:8000"
    api_ca: str = ""
    # The host name StudioHub is asked under, when it does not accept the one in the address (DJANGO_ALLOWED_HOSTS).
    api_host: str = ""
    api_timeout: float = Field(default=15.0, gt=0)
    # What "today" is for "overdue": the same zone as the backend's TIME_ZONE.
    time_zone: str = "UTC"
    # Conversations: the file they are kept in, and for how long (Q-102-5).
    data_file: str = "assistant.sqlite3"
    keep_days: int = Field(default=30, ge=1)

    @field_validator("model_url", "api_url")
    @classmethod
    def _inside_only(cls, value: str) -> str:
        if not is_inside(value):
            raise ValueError("this must be on this machine, a private address or a container name")
        return value.rstrip("/")

    @field_validator("people")
    @classmethod
    def _addresses(cls, value: str) -> str:
        names = [name.strip().casefold() for name in value.split(",") if name.strip()]
        if names != [EVERYONE] and any("@" not in name.strip("@") or " " in name for name in names):
            raise ValueError(f"give e-mail addresses separated by commas, or only the word {EVERYONE}")
        return ",".join(names)

    def is_for(self, email: str) -> bool:
        return self.people == EVERYONE or (bool(email) and email.strip().casefold() in self.people.split(","))

    @field_validator("time_zone")
    @classmethod
    def _known_zone(cls, value: str) -> str:
        ZoneInfo(value)
        return value

    @field_validator("model")
    @classmethod
    def _local_model(cls, value: str) -> str:
        # Ollama runs a "...-cloud" / "...:cloud" model on ollama.com, through the same local address.
        if not value or value.lower().endswith("cloud") or value.count("/") > 1:
            raise ValueError("name a model that is installed on the model server, not a cloud one")
        return value
