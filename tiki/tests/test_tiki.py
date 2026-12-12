"""tiki without a network: fake Open WebUI responses, temporary config folder."""
import io
import json
import os
import stat
import sys
import urllib.error
from pathlib import Path

import pytest

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tiki_cli import client, config  # noqa: E402

SETTINGS = config.Settings(url="https://webui.example", api_key="sk-test")


class FakeOpener:
    """Records requests and replies with scripted (status, body) pairs."""

    def __init__(self, *replies):
        self.replies, self.requests = list(replies), []

    def __call__(self, req, timeout):
        self.requests.append((req, json.loads(req.data) if req.data else None, timeout))
        status, body = self.replies.pop(0)
        if isinstance(body, Exception):
            raise body
        if status >= 400:
            raise urllib.error.HTTPError(req.full_url, status, "err", {}, io.BytesIO(json.dumps(body).encode()))
        return io.BytesIO(json.dumps(body).encode())


def completion(text):
    return {"choices": [{"message": {"role": "assistant", "content": text}}]}


def test_ask_sends_model_history_and_key():
    opener = FakeOpener((200, completion("Mañana tienes dentista.")), (200, completion("El martes, nada.")))
    s = client.Session(SETTINGS, opener=opener)
    assert s.ask("¿qué tengo mañana?") == "Mañana tienes dentista."
    assert s.ask("¿y el martes?") == "El martes, nada."
    req, body, _ = opener.requests[1]
    assert req.full_url == "https://webui.example/api/chat/completions" and req.get_method() == "POST"
    assert req.get_header("Authorization") == "Bearer sk-test"
    assert body["model"] == "familia" and body["stream"] is False
    assert [m["role"] for m in body["messages"]] == ["user", "assistant", "user"]


def test_history_is_bounded():
    opener = FakeOpener(*[(200, completion(f"r{i}")) for i in range(12)])
    s = client.Session(SETTINGS, opener=opener)
    for i in range(12):
        s.ask(f"q{i}")
    assert len(opener.requests[-1][1]["messages"]) == client.MAX_HISTORY + 1


def test_errors_are_explained():
    with pytest.raises(client.TikiError, match="API key"):
        client.Session(SETTINGS, opener=FakeOpener((401, {"detail": "no"}))).ask("x")
    with pytest.raises(client.TikiError, match="HTTP 500: boom"):
        client.Session(SETTINGS, opener=FakeOpener((500, {"detail": "boom"}))).ask("x")
    with pytest.raises(client.TikiError, match="Tailscale"):
        client.Session(SETTINGS, opener=FakeOpener((0, urllib.error.URLError("unreachable")))).ask("x")
    with pytest.raises(client.TikiError, match="empty"):
        client.Session(SETTINGS, opener=FakeOpener((200, completion("  ")))).ask("x")
    with pytest.raises(client.TikiError, match="does not understand"):
        client.Session(SETTINGS, opener=FakeOpener((200, {"oops": 1}))).ask("x")


def test_models():
    opener = FakeOpener((200, {"data": [{"id": "familia"}, {"id": "otro"}]}))
    assert client.Session(SETTINGS, opener=opener).models() == ["familia", "otro"]
    assert opener.requests[0][0].full_url == "https://webui.example/api/models"


def test_config_roundtrip_permissions_and_git_guard(tmp_path, monkeypatch):
    d = tmp_path / "tiki"
    monkeypatch.setenv("TIKI_CONFIG_DIR", str(d))
    monkeypatch.setattr(config, "_inside_git", lambda p: False)
    with pytest.raises(config.ConfigError, match="tiki setup"):
        config.load()
    path = config.save(SETTINGS)
    assert stat.S_IMODE(path.stat().st_mode) == 0o600 and stat.S_IMODE(d.stat().st_mode) == 0o700
    assert config.load() == SETTINGS and config.permission_problems() == []
    os.chmod(path, 0o644)
    assert config.permission_problems()
    monkeypatch.setattr(config, "_inside_git", lambda p: True)
    with pytest.raises(config.ConfigError, match="git repository"):
        config.load()
    with pytest.raises(config.ConfigError, match="https://"):
        config.Settings(url="webui.example", api_key="k")
