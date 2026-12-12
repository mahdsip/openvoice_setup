"""Punto de entrada CLI de tiki.

Uso:
    tiki                      conversación interactiva (salir: Ctrl-D, Ctrl-C o "salir")
    tiki "<pregunta>"         una pregunta, imprime la respuesta y sale
    tiki setup                guarda la dirección de Open WebUI y la clave de API
    tiki doctor               comprueba configuración, permisos, conexión y modelo

Habla con el asistente familIA a través de Open WebUI: documentos, conversaciones,
días pasados y las herramientas de casa (luces, agenda, Plex, fotos…).
"""
from __future__ import annotations

import argparse
import getpass
import sys

from rich.console import Console
from rich.markdown import Markdown

from . import __version__, config
from .client import Session, TikiError

console = Console()
EXIT_WORDS = {"salir", "exit", "quit", "adiós", "adios"}


def _answer(session: Session, text: str) -> None:
    with console.status("pensando…"):
        answer = session.ask(text)
    console.print("[bold cyan]tiki>[/]", Markdown(answer))


def cmd_ask(text: str) -> int:
    _answer(Session(config.load()), text)
    return 0


def cmd_chat() -> int:
    session = Session(config.load())
    console.print(f"[dim]tiki {__version__} · familIA. Escribe tu pregunta (Ctrl-D para salir).[/]")
    while True:
        try:
            text = console.input("[bold green]tú>[/] ").strip()
        except (EOFError, KeyboardInterrupt):
            console.print()
            return 0
        if not text:
            continue
        if text.lower() in EXIT_WORDS:
            return 0
        try:
            _answer(session, text)
        except TikiError as exc:
            console.print(f"[red]{exc}[/]")


def cmd_setup() -> int:
    try:
        current = config.load()
    except config.ConfigError:
        current = None
    console.print("Dirección de Open WebUI (p. ej. https://<equipo>.<tailnet>.ts.net) y una clave de API\n"
                  "(Open WebUI → Ajustes → Cuenta → Claves de API).")
    url = input(f"Dirección [{current.url if current else ''}]: ").strip() or (current.url if current else "")
    key = getpass.getpass("Clave de API (oculta, Enter = mantener): ").strip() or (current.api_key if current else "")
    model = input(f"Modelo [{current.model if current else config.DEFAULT_MODEL}]: ").strip() \
        or (current.model if current else config.DEFAULT_MODEL)
    if not url or not key:
        console.print("[red]Hacen falta la dirección y la clave de API.[/]")
        return 1
    path = config.save(config.Settings(url=url.rstrip("/"), api_key=key, model=model))
    console.print(f"Guardado en {path} (600). Prueba con: tiki doctor")
    return 0


def cmd_doctor() -> int:
    ok = True

    def check(name: str, passed: bool, fix: str = "") -> None:
        nonlocal ok
        ok &= passed
        console.print(f"[{'green' if passed else 'red'}]{'PASS' if passed else 'FAIL'}[/] {name}")
        if not passed and fix:
            console.print(f"       fix: {fix}")

    try:
        settings = config.load()
        check("configuración", True)
    except config.ConfigError as exc:
        check("configuración", False, str(exc))
        return 1
    problems = config.permission_problems()
    check("permisos de la configuración", not problems, "; ".join(problems))
    try:
        models = Session(settings).models()
        check("conexión con Open WebUI y clave de API", True)
    except TikiError as exc:
        check("conexión con Open WebUI y clave de API", False, str(exc))
        return 1
    check(f"modelo '{settings.model}' disponible", settings.model in models,
          f"modelos visibles: {', '.join(models) or 'ninguno'}; cámbialo con 'tiki setup'")
    return 0 if ok else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="tiki", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("question", nargs="*", help="pregunta (sin ella, modo interactivo)")
    parser.add_argument("--version", action="version", version=f"tiki {__version__}")
    words = parser.parse_args(argv).question
    try:
        if words == ["setup"]:
            return cmd_setup()
        if words == ["doctor"]:
            return cmd_doctor()
        return cmd_ask(" ".join(words)) if words else cmd_chat()
    except (config.ConfigError, TikiError) as exc:
        console.print(f"[red]tiki: {exc}[/]")
        return 1


if __name__ == "__main__":
    sys.exit(main())
