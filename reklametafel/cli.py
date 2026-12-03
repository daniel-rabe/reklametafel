"""Befehle direkt auf dem Pi, z. B. zum Testen ohne Weboberfläche.

    python -m reklametafel.cli hinzufuegen bild.jpg --dauer 15
    python -m reklametafel.cli liste
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .storage import DEFAULT_DURATION, MediaError, Storage


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="reklametafel")
    sub = parser.add_subparsers(dest="cmd", required=True)

    add = sub.add_parser("hinzufuegen", help="Bild oder einseitige PDF hinzufügen")
    add.add_argument("datei", type=Path)
    add.add_argument("--dauer", type=int, default=DEFAULT_DURATION, help="Anzeigedauer in Sekunden")

    sub.add_parser("liste", help="Playlist anzeigen")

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

    if args.cmd == "liste":
        items = store.load()["items"]
        if not items:
            print("Die Playlist ist leer.")
        for n, i in enumerate(items, 1):
            state = "" if i.get("enabled", True) else " [pausiert]"
            print(f"{n:>2}. {i['name']} – {i['duration']} s{state}")
        return 0
    return 1


if __name__ == "__main__":
    sys.exit(main())
