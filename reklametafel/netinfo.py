"""Ermittelt die IP-Adresse des Pi im lokalen Netz."""

from __future__ import annotations

import socket


def local_ip() -> str | None:
    """IP-Adresse der Schnittstelle, über die das lokale Netz erreicht wird.

    Es wird kein Paket verschickt: connect() auf einem UDP-Socket wählt nur
    die passende Schnittstelle aus.
    """
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.connect(("10.255.255.255", 1))
        ip = sock.getsockname()[0]
    except OSError:
        return None
    finally:
        sock.close()
    if ip.startswith("127."):
        return None
    return ip
