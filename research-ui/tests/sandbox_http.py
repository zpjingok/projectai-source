"""Loopback-only HTTP servers and project-local temporary directories for tests."""
import errno
from http.server import ThreadingHTTPServer
from pathlib import Path
import tempfile

HOST = "127.0.0.1"
PORTS = range(18780, 18790)
PROJECT_TEST_TMP = Path(__file__).resolve().parents[2] / "runtime" / "tests"


def temporary_directory(**kwargs):
    PROJECT_TEST_TMP.mkdir(parents=True, exist_ok=True)
    return tempfile.TemporaryDirectory(dir=PROJECT_TEST_TMP, **kwargs)


def sandbox_http_server(handler, host=HOST):
    if host != HOST:
        raise ValueError("sandbox HTTP server host must be 127.0.0.1")
    for port in PORTS:
        try:
            # Bind and listen in one operation; the returned server retains its socket.
            return ThreadingHTTPServer((host, port), handler)
        except OSError as exc:
            if exc.errno != errno.EADDRINUSE:
                raise
    raise OSError(errno.EADDRINUSE, "sandbox HTTP ports 18780-18789 are all occupied")
