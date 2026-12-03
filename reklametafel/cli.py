"""Befehle direkt auf dem Pi (nach der Installation als ``sudo reklametafel …``).

    reklametafel passwort              Passwort setzen oder ändern
    reklametafel passwort --entfernen  Passwortschutz abschalten
    reklametafel hinzufuegen bild.jpg --dauer 15
    reklametafel liste
"""

from __future__ import annotations

import argparse
import getpass
import sys
from pathlib import Path

from .auth import Auth
from .storage import DEFAULT_DURATION, MediaError, Storage


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="reklametafel")
    sub = parser.add_subparsers(dest="cmd", required=True)

    add = sub.add_parser("hinzufuegen", help="Bild oder einseitige PDF hinzufügen")
    add.add_argument("datei", type=Path)
    add.add_argument("--dauer", type=int, default=DEFAULT_DURATION, help="Anzeigedauer in Sekunden")

    sub.add_parser("liste", help="Playlist anzeigen")

    pw = sub.add_parser("passwort", help="Passwort der Steuerung setzen, ändern oder entfernen")
    pw.add_argument("--entfernen", action="store_true", help="Passwortschutz abschalten")

    args = parser.parse_args(argv)
    store = Storage()

    if args.cmd == "hinzufuegen":
        if not args.datei.is_file():
            print(f"Datei nicht gefunden: {args.datei}", file=sys.stderr)
            return 1
        try:
            item = store.add_file(args.datei, args.datei.name, args.dauer)
        except MediaError as exc:
            print(f"Fehler: {exc}", file=sys.stderr)
            return 1
        print(f"Hinzugefügt: {item['name']} ({item['duration']} s)")
        return 0

    if args.cmd == "passwort":
        return set_password(Auth(store.base), args.entfernen)

    if args.cmd == "liste":
        items = store.load()["items"]
        if not items:
            print("Die Playlist ist leer.")
        for n, i in enumerate(items, 1):
            state = "" if i.get("enabled", True) else " [pausiert]"
            print(f"{n:>2}. {i['name']} – {i['duration']} s{state}")
        return 0
    return 1


def set_password(auth: Auth, remove: bool) -> int:
    if remove:
        auth.set_password(None)
        print("Passwortschutz entfernt. Die Steuerung ist jetzt ohne Anmeldung erreichbar.")
        return 0
    print("Neues Passwort für die Steuerung (leer lassen = abbrechen).")
    first = getpass.getpass("Passwort: ")
    if not first:
        print("Abgebrochen, nichts geändert.")
        return 1
    if getpass.getpass("Wiederholen: ") != first:
        print("Die Eingaben stimmen nicht überein, nichts geändert.", file=sys.stderr)
        return 1
    try:
        auth.set_password(first)
    except ValueError as exc:
        print(f"Fehler: {exc}", file=sys.stderr)
        return 1
    print("Passwort gespeichert. Bestehende Anmeldungen sind damit abgemeldet.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
