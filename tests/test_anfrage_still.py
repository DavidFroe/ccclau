#!/usr/bin/env python3
"""Stillstand bei laufender Anfrage (kein Token seit Minuten) und Token-Anzeige fürs Panel.
Proxy-Status → clau_fortschritt still/lesen/panels/spawnjson; echter Proxy schreibt Token-Zähler.
Aufruf: python3 tests/test_anfrage_still.py"""
import json
import os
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
sys.path.insert(0, REPO)
SID = "abcd1234-0000-0000-0000-000000000000"


class Still(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.mkdtemp(prefix="anfst.")
        self.addCleanup(shutil.rmtree, self.t, ignore_errors=True)
        self.env = dict(os.environ, HOME=self.t, XDG_CACHE_HOME=self.t + "/cache", XDG_CONFIG_HOME=self.t + "/cfg",
                        XDG_DATA_HOME=self.t + "/data")
        self.usage = self.t + "/data/clau/usage"
        os.makedirs(self.usage)

    def status(self, zustand, seit_vor_min, token_vor_min=None, **mehr):
        jetzt = time.time()
        d = {"zustand": zustand, "seit": jetzt - seit_vor_min * 60, "pid": os.getpid(), "modell": "129", "info": ""}
        if token_vor_min is not None:
            d["token"] = jetzt - token_vor_min * 60
        d.update(mehr)
        json.dump(d, open("%s/%s.status.json" % (self.usage, SID), "w"))

    def fort(self, *a, eingabe=None):
        r = subprocess.run([sys.executable, REPO + "/clau_fortschritt.py", *a], env=self.env, input=eingabe, capture_output=True,
                           text=True, timeout=30)
        return r.stdout.strip()

    def test_eine_stunde_in_einer_anfrage_ohne_token(self):
        self.status("rechnet", 60)                     # Anfrage seit 1 h, nie ein Token
        self.assertIn(int(self.fort("still", "clau-abcd1234")), (60, 61))
        z = self.fort("lesen", "clau-abcd1234")
        self.assertIn("steht seit 6", z)
        self.assertIn("Anfrage ohne Token", z)

    def test_token_kommen_noch_dann_kein_stillstand(self):
        self.status("streamt", 60, token_vor_min=0)    # Anfrage seit 1 h, aber gerade kam ein Token
        self.assertEqual(int(self.fort("still", "clau-abcd1234")), 0)
        self.assertNotIn("steht seit", self.fort("lesen", "clau-abcd1234"))

    def test_stream_blieb_stehen(self):
        self.status("streamt", 90, token_vor_min=45)   # wurde gestreamt, dann seit 45 min nichts mehr
        self.assertIn("steht seit 4", self.fort("lesen", "clau-abcd1234"))

    def test_schwelle_fuer_anfragen_20_minuten(self):
        self.status("denkt", 19, token_vor_min=19)
        self.assertNotIn("steht seit", self.fort("lesen", "clau-abcd1234"))
        self.status("denkt", 21, token_vor_min=21)
        self.assertIn("steht seit 2", self.fort("lesen", "clau-abcd1234"))
        os.makedirs(self.t + "/cfg/clau")
        json.dump({"anfrage_still_min": 5}, open(self.t + "/cfg/clau/sparsam.json", "w"))
        self.status("denkt", 6, token_vor_min=6)
        self.assertIn("steht seit 6", self.fort("lesen", "clau-abcd1234"))

    def test_ruhende_sitzung_nutzt_weiter_die_werkzeugzeit(self):
        self.status("ruht", 5)
        os.makedirs(self.t + "/cache/clau/sparsam")
        json.dump({"t": int(time.time()) - 45 * 60}, open("%s/cache/clau/sparsam/%s.json" % (self.t, SID), "w"))
        z = self.fort("lesen", "clau-abcd1234")
        self.assertIn("steht seit 4", z)
        self.assertNotIn("Anfrage ohne Token", z)

    def test_json_nennt_den_grund(self):
        self.status("rechnet", 40)
        a = json.loads(self.fort("spawnjson", eingabe="clau-abcd1234\tlaeuft\tmakler\n"))[0]
        self.assertEqual(a["still_grund"], "anfrage")
        self.assertIn(a["still_min"], (40, 41))

    def test_panel_zeigt_token_und_tempo(self):
        jetzt = time.time()
        self.status("streamt", 1, token_vor_min=0, tokens=340, t0=jetzt - 20)
        zeile = self.fort("panels", "clau-abcd1234")
        self.assertIn("streamt 340T 17/s", zeile)
        self.status("denkt", 1, token_vor_min=0, tokens=1500, t0=jetzt - 60)
        self.assertIn("denkt 1.5kT 25/s", self.fort("panels", "clau-abcd1234"))
        self.status("ruht", 1)
        self.assertNotIn("T ", self.fort("panels", "clau-abcd1234").split("|")[1])

    def test_tempo_funktionen(self):
        import clau_phase
        self.assertEqual(clau_phase.tempo({"zustand": "streamt", "tokens": 100, "t0": 10, "token": 20}), (100, 10.0))
        self.assertEqual(clau_phase.tempo({"zustand": "streamt", "tokens": 3, "t0": 10, "token": 10.5})[1], 0.0)   # zu kurz für eine Rate
        self.assertEqual(clau_phase.tempo({"zustand": "ruht", "tokens": 50, "t0": 1, "token": 9}), (0, 0.0))
        self.assertEqual(clau_phase.tempo_text(0, 0), "")
        self.assertEqual(clau_phase.tempo_text(12, 0), " 12T")


class Backend(BaseHTTPRequestHandler):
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
        for i in range(60):
            self.wfile.write(b"data: " + json.dumps({"choices": [{"delta": {"content": "wort%d " % i}}]}).encode() + b"\n\n")
            self.wfile.flush()
            time.sleep(0.1)
        self.wfile.write(b"data: " + json.dumps({"choices": [{"delta": {}, "finish_reason": "stop"}]}).encode() + b"\n\n")
        self.wfile.write(b"data: [DONE]\n\n")


class Proxy(unittest.TestCase):
    def test_proxy_schreibt_token_zaehler(self):
        srv = ThreadingHTTPServer(("127.0.0.1", 0), Backend)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.shutdown)
        t = tempfile.mkdtemp(prefix="anfpx.")
        self.addCleanup(shutil.rmtree, t, ignore_errors=True)
        s = socket.socket()
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
        s.close()
        statusdatei = t + "/s.status.json"
        env = {"PATH": os.environ["PATH"], "HOME": t, "OWL_MODEL": "129", "OWL_STATUS_FILE": statusdatei,
               "OWL_BASE_URL": "http://127.0.0.1:%d/v1" % srv.server_port}
        p = subprocess.Popen([sys.executable, REPO + "/owl_proxy.py", str(port)], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.addCleanup(lambda: (p.kill(), p.wait()))
        for _ in range(100):
            try:
                urllib.request.urlopen("http://127.0.0.1:%d/health" % port, timeout=1)
                break
            except Exception:
                time.sleep(0.1)
        gesehen = []

        def lauf():
            req = urllib.request.Request("http://127.0.0.1:%d/v1/messages" % port, json.dumps({
                "model": "m", "stream": True, "max_tokens": 50, "messages": [{"role": "user", "content": "hi"}]}).encode())
            urllib.request.urlopen(req, timeout=30).read()
        th = threading.Thread(target=lauf)
        th.start()
        ende = time.time() + 10
        while th.is_alive() and time.time() < ende:
            try:
                d = json.load(open(statusdatei))
                if d.get("tokens"):
                    gesehen.append(d)
            except (OSError, ValueError):
                pass
            time.sleep(0.2)
        th.join()
        self.assertTrue(gesehen, "kein Token-Zähler im Status")
        d = max(gesehen, key=lambda x: x["tokens"])
        self.assertEqual(d["zustand"], "streamt")
        self.assertGreaterEqual(d["tokens"], 5)
        self.assertGreater(d["token"], d["t0"] - 1)


if __name__ == "__main__":
    unittest.main(verbosity=1)
