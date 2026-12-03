"""Start: python -m reklametafel"""

import os

from waitress import serve

from .app import create_app


def main() -> None:
    host = os.environ.get("REKLAMETAFEL_HOST", "0.0.0.0")
    port = int(os.environ.get("REKLAMETAFEL_PORT", "8080"))
    serve(create_app(), host=host, port=port, threads=4)


if __name__ == "__main__":
    main()
