#!/usr/bin/env python3
"""Choose or report the production forum's loopback port."""

import errno
import os
from pathlib import Path
import re
import socket
import sys

DEFAULT_PORT = 8000
MAX_PORT = 65535
ASSIGNMENT = re.compile(r"^\s*(?:export\s+)?WEB_PORT\s*=\s*(.*?)\s*$")


def parse_port(value):
    value = value.strip()
    if value[:1] in ("'", '"'):
        quote = value[0]
        end = value.find(quote, 1)
        tail = value[end + 1:].strip() if end >= 0 else ""
        if end < 0 or (tail and not tail.startswith("#")):
            raise ValueError("WEB_PORT must be a port number.")
        value = value[1:end]
    else:
        value = re.split(r"\s+#", value, maxsplit=1)[0].strip()
    if not re.fullmatch(r"[0-9]+", value) or not 1 <= int(value) <= MAX_PORT:
        raise ValueError("WEB_PORT must be an integer from 1 to 65535.")
    return int(value)


def configured_port(text):
    values = []
    for line in text.splitlines():
        match = ASSIGNMENT.match(line)
        if match:
            values.append(match.group(1))
    if len(values) > 1:
        raise ValueError("WEB_PORT is set more than once in .env; correct it before continuing.")
    return parse_port(values[0]) if values else None


def find_free_port(start=DEFAULT_PORT, end=MAX_PORT):
    for port in range(start, end + 1):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
            try:
                listener.bind(("127.0.0.1", port))
            except OSError as exc:
                if exc.errno == errno.EADDRINUSE:
                    continue
                raise
            return port
    raise ValueError(f"No free loopback port found between {start} and {end}.")


def main():
    if len(sys.argv) != 2 or sys.argv[1] not in ("select", "show"):
        raise ValueError("Usage: python3 scripts/web_port.py select|show")
    path = Path(".env")
    text = path.read_text(encoding="utf-8")
    environment = os.environ.get("WEB_PORT")
    if sys.argv[1] == "show":
        if environment is not None:
            return parse_port(environment) if environment else DEFAULT_PORT
        return configured_port(text) or DEFAULT_PORT
    if environment is not None:
        raise ValueError("Unset WEB_PORT in the shell before selecting a persistent port in .env.")
    port = configured_port(text)
    if port is not None:
        print(f"Keeping the existing WEB_PORT={port} in .env.", file=sys.stderr)
        return port
    port = find_free_port()
    with path.open("a", encoding="utf-8", newline="\n") as config:
        config.write(("" if not text or text.endswith("\n") else "\n") + f"WEB_PORT={port}\n")
    print(f"Saved WEB_PORT={port} in .env. Set Apache's proxy port to match.", file=sys.stderr)
    return port


if __name__ == "__main__":
    try:
        print(main())
    except (OSError, ValueError) as exc:
        print(f"Web port error: {exc}", file=sys.stderr)
        sys.exit(1)
