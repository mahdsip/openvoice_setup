"""tiki without a network: fake HiveMind node, temporary config folder."""
import os
import stat
import sys
import threading
import types
from pathlib import Path

import pytest

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tiki_cli import client, config  # noqa: E402

SETTINGS = config.Settings(host="openvoice.local", port=5678, key="k", password="p")


class Msg:
    def __init__(self, data=None):
        self.data = data or {}


class FakeNode:
    """Replies to each utterance with a script of (msg_type, data) events."""

    def __init__(self, script=(), hang=False, fail=None, **kwargs):
        self.kwargs, self.script, self.hang, self.fail = kwargs, list(script), hang, fail
        self.handlers, self.sent, self.closed = {}, [], False

    def on_mycroft(self, msg_type, func):
        self.handlers[msg_type] = func

    def connect(self, site_id=None):
        self.site_id = site_id
        if self.fail:
            raise self.fail
        if self.hang:
            threading.Event().wait(60)

    def emit_mycroft(self, message):
        self.sent.append(message)

        def play():
            for msg_type, data in self.script:
                self.handlers[msg_type](Msg(data))

        threading.Thread(target=play, daemon=True).start()

    def close(self):
        self.closed = True


def session_with(**node_kw):
    nodes = []

    def factory(**kwargs):
        nodes.append(FakeNode(**node_kw, **kwargs))
        return nodes[-1]

    s = client.Session(SETTINGS, factory=factory)
    s.connect(timeout=1)
    return s, nodes[0]


@pytest.fixture(autouse=True)
def fake_ovos_message(monkeypatch):
    mod = types.ModuleType("ovos_bus_client.message")

    class Message:
        def __init__(self, msg_type, data=None, context=None):
            self.msg_type, self.data, self.context = msg_type, data, context

    mod.Message = Message
    monkeypatch.setitem(sys.modules, "ovos_bus_client", types.ModuleType("ovos_bus_client"))
    monkeypatch.setitem(sys.modules, "ovos_bus_client.message", mod)


def test_answers_until_handled():
    s, node = session_with(script=[("speak", {"utterance": "Hola."}), ("speak", {"utterance": "Mañana dentista."}),
                                   ("ovos.utterance.handled", {})])
    assert list(s.ask("¿qué tengo mañana?", quiet=5)) == ["Hola.", "Mañana dentista."]
    sent = node.sent[0]
    assert sent.msg_type == "recognizer_loop:utterance" and sent.data["utterances"] == ["¿qué tengo mañana?"]
    assert node.kwargs["host"] == "ws://openvoice.local" and node.kwargs["useragent"] == "tiki"
    assert node.site_id == "tiki"


def test_quiet_period_ends_without_handled_and_no_match():
    s, _ = session_with(script=[("speak", {"utterance": "Vale."})])
    assert list(s.ask("x", quiet=0.2)) == ["Vale."]
    s2, _ = session_with(script=[("complete_intent_failure", {})])
    assert list(s2.ask("x")) == ["(OVOS no ha sabido responder a eso)"]


def test_timeouts_and_connection_errors():
    s, _ = session_with(script=[])
    with pytest.raises(client.TikiError, match="No answer"):
        list(s.ask("x", first_timeout=0.2))
    with pytest.raises(client.TikiError, match="wrong key"):
        session_with(hang=True)
    with pytest.raises(client.TikiError, match="Cannot connect"):
        session_with(fail=ConnectionRefusedError("refused"))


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
