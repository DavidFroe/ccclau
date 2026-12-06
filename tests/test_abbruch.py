#!/usr/bin/env python3
"""Bricht der Client (Esc in Claude Code) mitten im Stream ab, darf der Zustand nicht auf "rechnet" stehen bleiben.

Aufruf: python3 tests/test_abbruch.py     Echter owl_proxy.py gegen einen Attrappen-Server, der langsam streamt.
"""
import json
import os
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class Langsam(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b'{"data":[]}')

    def do_POST(self):
        self.rfile.read(int(self.headers["Content-Length"]))
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        try:
            for _ in range(40):
                self.wfile.write(b"data: " + json.dumps({"choices": [{"delta": {"content": "wort "}}]}).encode() + b"\n\n")
                self.wfile.flush()
                time.sleep(0.15)
            self.wfile.write(b"data: [DONE]\n\n")
        except OSError:
            pass


class Abbruch(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = ThreadingHTTPServer(("127.0.0.1", 0), Langsam)
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()

    def lauf(self, hart):
        s = socket.socket()
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
        s.close()
        t = tempfile.mkdtemp(prefix="clau-abbruch.")
        status = t + "/st.json"
        env = {"PATH": os.environ["PATH"], "HOME": t, "OWL_MODEL": "137", "OWL_STATUS_FILE": status,
               "OWL_BASE_URL": "http://127.0.0.1:%d/v1" % self.srv.server_port}
        p = subprocess.Popen([sys.executable, REPO + "/owl_proxy.py", str(port)], env=env, stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL)
        self.addCleanup(lambda: (p.kill(), p.wait()))
        for _ in range(100):
            try:
                socket.create_connection(("127.0.0.1", port), timeout=1).close()
                break
            except OSError:
                time.sleep(0.1)
        body = json.dumps({"model": "m", "stream": True, "max_tokens": 50,
                           "messages": [{"role": "user", "content": "hi"}]}).encode()
        c = socket.create_connection(("127.0.0.1", port), timeout=20)
        c.sendall(b"POST /v1/messages HTTP/1.1\r\nHost: x\r\nContent-Type: application/json\r\nContent-Length: %d\r\n\r\n" % len(body) + body)
        gelesen = b""
        while gelesen.count(b"content_block_delta") < 2:
            teil = c.recv(4096)
            self.assertTrue(teil, "Proxy hat keinen Stream geliefert")
            gelesen += teil
        self.assertIn(self.zustand(status), ("rechnet", "streamt"))   # streamt: Proxy meldet jetzt die Phase
        if hart:                                           # RST statt FIN, wie bei abgewürgter Verbindung
            c.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0))
        c.close()
        for _ in range(60):
            if self.zustand(status) not in ("rechnet", "streamt", "denkt"):
                break
            time.sleep(0.1)
        return self.zustand(status)

    def zustand(self, pfad):
        try:
            with open(pfad, encoding="utf-8") as f:
                return json.load(f)["zustand"]
        except (OSError, ValueError):
            return None

    def test_normales_schliessen(self):
        self.assertEqual(self.lauf(False), "ruht")

    def test_reset_der_verbindung(self):
        self.assertEqual(self.lauf(True), "ruht")


if __name__ == "__main__":
    unittest.main(verbosity=2)
