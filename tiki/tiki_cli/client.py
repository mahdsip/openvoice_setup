"""Questions to the familIA assistant through Open WebUI's OpenAI-compatible API.

Open WebUI forwards each chat to the familIA proxy on the OVOS Pi, which asks
the familIA backend (documents, conversations) and runs the home MCP tools,
so answers are the same as in the Open WebUI chat. Standard library only.
"""
from __future__ import annotations

import json
import urllib.error
import urllib.request

from .config import Settings

TIMEOUT_S = 150          # familIA with several tool rounds can take a while
MAX_HISTORY = 10         # previous messages sent with each question


class TikiError(Exception):
    pass


def _request(settings: Settings, method: str, path: str, body: dict | None = None,
             timeout: float = TIMEOUT_S, opener=urllib.request.urlopen) -> dict:
    req = urllib.request.Request(
        settings.url + path, method=method,
        data=json.dumps(body).encode("utf-8") if body is not None else None,
        headers={"Authorization": f"Bearer {settings.api_key}", "Content-Type": "application/json",
                 "Accept": "application/json", "User-Agent": "tiki"})
    try:
        with opener(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        if exc.code in (401, 403):
            raise TikiError("Open WebUI rejected the API key: create a new one and run 'tiki setup'.") from exc
        detail = ""
        try:
            detail = json.loads(exc.read().decode("utf-8")).get("detail", "")
        except Exception:
            pass
        raise TikiError(f"Open WebUI returned HTTP {exc.code}{': ' + str(detail) if detail else ''}.") from exc
    except urllib.error.URLError as exc:
        raise TikiError(f"Cannot reach Open WebUI at {settings.url} ({exc.reason}). "
                        "Outside home, is Tailscale connected?") from exc
    except TimeoutError as exc:
        raise TikiError(f"No answer after {timeout:.0f} s.") from exc
    except ValueError as exc:
        raise TikiError("Open WebUI returned something that is not JSON.") from exc


class Session:
    """A conversation: keeps the recent turns so follow-up questions have context."""

    def __init__(self, settings: Settings, opener=urllib.request.urlopen):
        self.settings = settings
        self.history: list[dict[str, str]] = []
        self._opener = opener

    def models(self) -> list[str]:
        data = _request(self.settings, "GET", "/api/models", timeout=20, opener=self._opener)
        return [m.get("id", "") for m in data.get("data", []) if isinstance(m, dict)]

    def ask(self, text: str) -> str:
        messages = self.history[-MAX_HISTORY:] + [{"role": "user", "content": text}]
        data = _request(self.settings, "POST", "/api/chat/completions",
                        {"model": self.settings.model, "messages": messages, "stream": False},
                        opener=self._opener)
        try:
            answer = (data["choices"][0]["message"]["content"] or "").strip()
        except (KeyError, IndexError, TypeError) as exc:
            raise TikiError("Open WebUI returned an answer tiki does not understand.") from exc
        if not answer:
            raise TikiError("familIA returned an empty answer.")
        self.history += [{"role": "user", "content": text}, {"role": "assistant", "content": answer}]
        return answer
