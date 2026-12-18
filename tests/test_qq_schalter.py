#!/usr/bin/env python3
"""QuiteQue-Schalter für Subagenten: Preset-Felder kompakt/forge, Proxy setzt compact/forge nur gegen QuiteQue,
pi bekommt einen Modelleintrag mit Suffix (:forge:cc), nur für owl:<Zahl>.  Aufruf: python3 tests/test_qq_schalter.py"""
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
bodies = []


class Backend(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b'{"data":[]}')

    def do_POST(self):
        bodies.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        self.wfile.write(b"data: " + json.dumps({"choices": [{"delta": {"content": "ok"}}]}).encode() + b"\n\n")
        self.wfile.write(b"data: " + json.dumps({"choices": [{"delta": {}, "finish_reason": "stop"}]}).encode() + b"\n\n")
        self.wfile.write(b"data: " + json.dumps({"choices": [], "usage": {"prompt_tokens": 5, "completion_tokens": 1}}).encode() + b"\n\n")
        self.wfile.write(b"data: [DONE]\n\n")


class Proxy(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = ThreadingHTTPServer(("127.0.0.1", 0), Backend)
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()

    def anfrage(self, **umgebung):
        bodies.clear()
        s = socket.socket()
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
        s.close()
        env = {"PATH": os.environ["PATH"], "HOME": tempfile.gettempdir(), "OWL_MODEL": "129",
               "OWL_BASE_URL": "http://127.0.0.1:%d/v1" % self.srv.server_port}
        env.update(umgebung)
        p = subprocess.Popen([sys.executable, REPO + "/owl_proxy.py", str(port)], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.addCleanup(lambda: (p.kill(), p.wait()))
        for _ in range(100):
            try:
                urllib.request.urlopen("http://127.0.0.1:%d/health" % port, timeout=1)
                break
            except Exception:
                time.sleep(0.1)
        req = urllib.request.Request("http://127.0.0.1:%d/v1/messages" % port, json.dumps({
            "model": "m", "stream": True, "max_tokens": 20, "messages": [{"role": "user", "content": "hi"}]}).encode())
        urllib.request.urlopen(req, timeout=30).read()
        return bodies[0]

    def test_standard_ohne_schalter(self):
        b = self.anfrage()
        self.assertNotIn("forge", b)
        self.assertNotIn("compact", b)

    def test_forge_und_compact_gegen_quiteque(self):
        b = self.anfrage(OWL_FORGE="1", OWL_CLAW_COMPACT="1")
        self.assertIs(b["forge"], True)
        self.assertIs(b["compact"], True)
        b = self.anfrage(OWL_FORGE="1")
        self.assertIs(b["forge"], True)
        self.assertNotIn("compact", b)


class Quelltext(unittest.TestCase):
    def test_clau_sh_verdrahtet(self):
        s = open(REPO + "/clau.sh", encoding="utf-8").read()
        self.assertIn('OWL_FORGE="$([[ "${CLAU_FORGE:-0}" == "1" ]] && echo 1 || echo 0)"', s)
        self.assertIn('"${CLAU_KOMPAKT:-0}" != "1" ]] && echo 0 || echo 1', s)
        self.assertIn("--kompakt) kompakt=1", s)
        self.assertIn("--forge) forge=1", s)
        self.assertIn('if [[ "${mdl:-$model}" == owl:* ]]; then _KOMPAKT="$kompakt"; _FORGE="$forge"; fi', s)
        self.assertIn("export CLAU_KOMPAKT=1", s)
        self.assertIn("export CLAU_FORGE=1", s)


class Presets(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.mkdtemp(prefix="qqs.")
        self.addCleanup(shutil.rmtree, self.t, ignore_errors=True)
        self.env = dict(os.environ, HOME=self.t, XDG_CONFIG_HOME=self.t + "/cfg", XDG_CACHE_HOME=self.t + "/cache")

    def rollen(self, *a):
        return subprocess.run([sys.executable, REPO + "/rollen.py", *a], env=self.env, capture_output=True, text=True, timeout=30)

    def test_felder(self):
        self.assertEqual(self.rollen("preset", "q", "harness=pi", "modell=owl:129", "kompakt=ja", "forge=ja").returncode, 0)
        d = json.loads(self.rollen("presets-json").stdout)["q"]
        self.assertEqual((d["kompakt"], d["forge"]), ("ja", "ja"))
        self.assertNotEqual(self.rollen("preset", "q", "forge=vielleicht").returncode, 0)
        self.rollen("preset", "q", "kompakt=nein")
        d = json.loads(self.rollen("presets-json").stdout)["q"]
        self.assertNotIn("kompakt", d)
        self.assertEqual(d["forge"], "ja")


class Spawn(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        quelle = open(REPO + "/clau_spawn_mcp.py", encoding="utf-8").read().split("for line in sys.stdin:")[0]
        cls.ns = {"__file__": REPO + "/clau_spawn_mcp.py", "__name__": "spawn_t"}
        exec(compile(quelle, "clau_spawn_mcp.py", "exec"), cls.ns)

    def test_nur_quiteque_modelle(self):
        f = self.ns["_qq_flags"]
        self.assertEqual(f({"kompakt": "ja", "forge": "ja"}, "owl:129"), (True, True))
        self.assertEqual(f({"kompakt": "ja"}, "owl:129"), (True, False))
        self.assertEqual(f({}, "owl:129"), (False, False))
        for fremd in ("sonnet", "owl:d137", "owl:qp-x", "owl:claude-sonnet-5-5", "", None):
            self.assertEqual(f({"kompakt": "ja", "forge": "ja"}, fremd), (False, False), fremd)


if __name__ == "__main__":
    unittest.main(verbosity=1)
