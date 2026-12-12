"""Punto de entrada CLI de tiki.

Uso:
    tiki                      conversación interactiva (salir: Ctrl-D, Ctrl-C o "salir")
    tiki "<pregunta>"         una pregunta, imprime la respuesta y sale
    tiki setup                guarda servidor, clave y contraseña del cliente HiveMind
    tiki doctor               comprueba configuración, permisos, red y conexión

Habla con OpenVoiceOS igual que el micrófono: primero las skills de OVOS y, si
ninguna encaja, la persona familIA (documentos, conversaciones y herramientas
de casa).
"""
from __future__ import annotations

import argparse
import getpass
import logging
import os
import socket
import sys

from rich.console import Console

from . import __version__, config
from .client import Session, TikiError

console = Console()
EXIT_WORDS = {"salir", "exit", "quit", "adiós", "adios"}


def _quiet_libraries() -> None:
    logging.disable(logging.CRITICAL)  # HiveMind and OVOS log every frame by default
    os.environ.setdefault("OVOS_DEFAULT_LOG_LEVEL", "ERROR")


def _session() -> Session:
    s = Session(config.load())
    with console.status("conectando con OVOS…"):
        s.connect()
    return s


def _answer(session: Session, text: str) -> None:
    with console.status("pensando…") as status:
        for line in session.ask(text):
            status.stop()
            console.print(f"[bold cyan]tiki>[/] {line}")


def cmd_ask(text: str) -> int:
    session = _session()
    try:
        _answer(session, text)
    finally:
        session.close()
    return 0


def cmd_chat() -> int:
    session = _session()
    console.print(f"[dim]tiki {__version__} · conectado. Escribe tu pregunta (Ctrl-D para salir).[/]")
    try:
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
    finally:
        session.close()


def cmd_setup() -> int:
    try:
        current = config.load()
    except config.ConfigError:
        current = None
    console.print("Datos del cliente HiveMind de tiki (los da 'hivemind-core add-client' en openvoice).")
    host = input(f"Servidor [{current.host if current else 'openvoice.local'}]: ").strip() \
        or (current.host if current else "openvoice.local")
    port = input(f"Puerto [{current.port if current else config.DEFAULT_PORT}]: ").strip() \
        or str(current.port if current else config.DEFAULT_PORT)
    key = getpass.getpass("Access key (oculta, Enter = mantener): ").strip() or (current.key if current else "")
    password = getpass.getpass("Password (oculta, Enter = mantener): ").strip() or (current.password if current else "")
    if not key or not password:
        console.print("[red]Hacen falta la access key y la password.[/]")
        return 1
    path = config.save(config.Settings(host=host, port=int(port), key=key, password=password))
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
    host = settings.url.split("://", 1)[1]
    try:
        with socket.create_connection((host, settings.port), timeout=5):
            check(f"red: {host}:{settings.port}", True)
    except OSError as exc:
        check(f"red: {host}:{settings.port}", False,
              f"{exc}. HiveMind solo escucha en la LAN de casa.")
        return 1
    session = Session(settings)
    try:
        session.connect()
        check("conexión y saludo con HiveMind", True)
    except TikiError as exc:
        check("conexión y saludo con HiveMind", False, str(exc))
    finally:
        session.close()
    return 0 if ok else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="tiki", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("question", nargs="*", help="pregunta (sin ella, modo interactivo)")
    parser.add_argument("--version", action="version", version=f"tiki {__version__}")
    args = parser.parse_args(argv)
    _quiet_libraries()
    words = args.question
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
