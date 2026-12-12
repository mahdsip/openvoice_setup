"""Private configuration of tiki: Open WebUI address, API key and model.

Lives in a Private_Config_Dir outside any git repository (default
~/.config/tiki, or $TIKI_CONFIG_DIR): directory 700, credentials.env 600.
Nothing of it is ever printed. The household backup should include it.
"""
from __future__ import annotations

import os
import stat
import subprocess
from dataclasses import dataclass
from pathlib import Path

CREDENTIALS_FILE = "credentials.env"
DEFAULT_MODEL = "familia"


class ConfigError(Exception):
    pass


def config_dir() -> Path:
    return Path(os.environ.get("TIKI_CONFIG_DIR") or Path.home() / ".config" / "tiki").expanduser()


def _inside_git(path: Path) -> bool:
    probe = path if path.exists() else path.parent
    try:
        out = subprocess.run(["git", "-C", str(probe), "rev-parse", "--is-inside-work-tree"],
                             capture_output=True, text=True, timeout=5)
    except (OSError, subprocess.SubprocessError):
        return False
    return out.returncode == 0 and out.stdout.strip() == "true"


def check_location(path: Path) -> None:
    if _inside_git(path):
        raise ConfigError(f"{path} is inside a git repository; use a private folder (TIKI_CONFIG_DIR).")


def load_env(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        values[key.strip()] = value.strip().strip("'\"")
    return values


@dataclass(frozen=True)
class Settings:
    url: str          # Open WebUI base URL, e.g. https://<host>
    api_key: str
    model: str = DEFAULT_MODEL

    def __post_init__(self):
        if not self.url.startswith(("https://", "http://")):
            raise ConfigError("The Open WebUI address must start with https:// (or http:// on the LAN).")


def load() -> Settings:
    d = config_dir()
    path = d / CREDENTIALS_FILE
    if not path.is_file():
        raise ConfigError(f"No configuration in {path}: run 'tiki setup'.")
    check_location(d)
    env = load_env(path)
    missing = [k for k in ("TIKI_URL", "TIKI_API_KEY") if not env.get(k)]
    if missing:
        raise ConfigError(f"{path} lacks {', '.join(missing)}: run 'tiki setup'.")
    return Settings(url=env["TIKI_URL"].rstrip("/"), api_key=env["TIKI_API_KEY"],
                    model=env.get("TIKI_MODEL") or DEFAULT_MODEL)


def save(settings: Settings) -> Path:
    d = config_dir()
    check_location(d)
    d.mkdir(parents=True, exist_ok=True)
    os.chmod(d, 0o700)
    path = d / CREDENTIALS_FILE
    body = f"TIKI_URL={settings.url}\nTIKI_API_KEY={settings.api_key}\nTIKI_MODEL={settings.model}\n"
    tmp = path.with_suffix(".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(body)
    os.replace(tmp, path)
    return path


def permission_problems() -> list[str]:
    d = config_dir()
    problems = []
    for p, want in ((d, 0o700), (d / CREDENTIALS_FILE, 0o600)):
        if p.exists() and stat.S_IMODE(p.stat().st_mode) & ~want:
            problems.append(f"{p} should be {oct(want)[2:]} (chmod {oct(want)[2:]} {p})")
    return problems
