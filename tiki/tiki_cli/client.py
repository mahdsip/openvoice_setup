"""One question to OpenVoiceOS through HiveMind, and the spoken answers back.

The utterance goes to OVOS exactly as a voice satellite would send it
(`recognizer_loop:utterance`), so it runs the same intent pipeline as the
microphone: OVOS skills first, then the familIA persona (RAG + home MCP
tools). Every `speak` addressed to this client is an answer line. A question
is finished when OVOS reports it handled, when no skill matched, or after a
short silence following the last answer.
"""
from __future__ import annotations

import queue
import threading
import time
from typing import Callable, Iterator

from .config import Settings

DONE_TYPES = ("ovos.utterance.handled", "complete_intent_failure")
CONNECT_TIMEOUT_S = 15
FIRST_ANSWER_TIMEOUT_S = 120   # familIA with tools can take a while
QUIET_AFTER_ANSWER_S = 4       # no more speech after this -> done


class TikiError(Exception):
    pass


class Session:
    """A connected HiveMind client. `factory` builds the bus client (tests inject a fake)."""

    def __init__(self, settings: Settings, factory: Callable[..., object] | None = None):
        self.settings = settings
        self._events: queue.Queue = queue.Queue()
        self._factory = factory or _default_factory
        self.node = None

    def connect(self, timeout: float = CONNECT_TIMEOUT_S) -> None:
        s = self.settings
        self.node = self._factory(key=s.key, password=s.password, host=s.url, port=s.port, useragent="tiki")
        for msg_type in ("speak", *DONE_TYPES):
            self.node.on_mycroft(msg_type, lambda m, t=msg_type: self._events.put((t, m)))
        errors: list[BaseException] = []

        def run():
            try:
                self.node.connect(site_id=s.site_id)
            except BaseException as exc:  # reported below
                errors.append(exc)

        worker = threading.Thread(target=run, daemon=True)
        worker.start()
        worker.join(timeout)
        if worker.is_alive():
            raise TikiError(f"No answer from HiveMind at {s.url}:{s.port} after {timeout:.0f} s "
                            "(wrong key or password, or the server is down).")
        if errors:
            raise TikiError(f"Cannot connect to HiveMind at {s.url}:{s.port}: {errors[0]}")

    def ask(self, text: str, first_timeout: float = FIRST_ANSWER_TIMEOUT_S,
            quiet: float = QUIET_AFTER_ANSWER_S) -> Iterator[str]:
        """Send one utterance and yield each spoken answer as it arrives."""
        from ovos_bus_client.message import Message

        while not self._events.empty():  # leftovers of a previous question
            self._events.get_nowait()
        self.node.emit_mycroft(Message("recognizer_loop:utterance",
                                       {"utterances": [text], "lang": "es-ES"},
                                       {"destination": "skills", "source": "tiki"}))
        answered = False
        deadline = time.monotonic() + first_timeout
        while True:
            wait = quiet if answered else max(0.0, deadline - time.monotonic())
            try:
                msg_type, message = self._events.get(timeout=wait)
            except queue.Empty:
                if not answered:
                    raise TikiError(f"No answer after {first_timeout:.0f} s.")
                return
            if msg_type == "speak":
                utterance = (message.data or {}).get("utterance", "").strip()
                if utterance:
                    answered = True
                    yield utterance
            elif msg_type in DONE_TYPES:
                # OVOS may report "handled" just before the last speak arrives.
                quiet = min(quiet, 1.0)
                if not answered and msg_type == "complete_intent_failure":
                    yield "(OVOS no ha sabido responder a eso)"
                    return
                answered = True

    def close(self) -> None:
        if self.node is not None:
            try:
                self.node.close()
            except Exception:
                pass


def _default_factory(**kwargs):
    from hivemind_bus_client import HiveMessageBusClient

    return HiveMessageBusClient(**kwargs)
