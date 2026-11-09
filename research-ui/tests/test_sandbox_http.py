import errno
from http.server import BaseHTTPRequestHandler
import socket
import unittest
from unittest.mock import patch

from sandbox_http import HOST, PORTS, sandbox_http_server


class SandboxHTTPTests(unittest.TestCase):
    def test_occupied_first_port_falls_back_with_live_socket(self):
        blocker = socket.socket()
        # Earlier HTTP tests can leave this port in TIME_WAIT; without SO_REUSEADDR the
        # blocker would fail to bind while the server (which sets it) still could.
        blocker.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            try:
                blocker.bind((HOST, PORTS.start))
                blocker.listen()
            except OSError as exc:
                if exc.errno != errno.EADDRINUSE:
                    raise
            httpd = sandbox_http_server(BaseHTTPRequestHandler)
            try:
                self.assertIn(httpd.server_port, range(PORTS.start + 1, PORTS.stop))
                self.assertEqual(httpd.server_address[0], HOST)
                self.assertNotEqual(httpd.socket.fileno(), -1)
            finally:
                httpd.server_close()
        finally:
            blocker.close()

    def test_exhaustion_never_falls_back(self):
        occupied = []
        try:
            for port in PORTS:
                sock = socket.socket()
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                try:
                    sock.bind((HOST, port))
                    sock.listen()
                    occupied.append(sock)
                except OSError as exc:
                    sock.close()
                    if exc.errno != errno.EADDRINUSE:
                        raise
            with self.assertRaisesRegex(OSError, "18780-18789 are all occupied"):
                sandbox_http_server(BaseHTTPRequestHandler)
        finally:
            for sock in occupied:
                sock.close()

    def test_rejects_external_host_before_binding(self):
        with patch("sandbox_http.ThreadingHTTPServer") as factory:
            with self.assertRaisesRegex(ValueError, "127.0.0.1"):
                sandbox_http_server(BaseHTTPRequestHandler, host="0.0.0.0")
            factory.assert_not_called()

    def test_other_bind_errors_propagate(self):
        error = OSError(errno.EACCES, "denied")
        with patch("sandbox_http.ThreadingHTTPServer", side_effect=error) as factory:
            with self.assertRaises(OSError) as caught:
                sandbox_http_server(BaseHTTPRequestHandler)
            self.assertIs(caught.exception, error)
            self.assertEqual(factory.call_count, 1)
