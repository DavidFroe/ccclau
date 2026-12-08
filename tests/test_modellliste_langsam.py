#!/usr/bin/env python3
"""Modellmenü: Ist QuiteQue nur langsam (/v1/models > 4 s), zeigt clau die zwischengespeicherte Liste
statt gar keiner. Ist QuiteQue weg oder der Zwischenspeicher alt, keine veralteten Zeilen.
Wegwerf-HOME, lokaler Attrappen-Server. Aufruf: python3 tests/test_modellliste_langsam.py"""
import http.server
import json
import os
import shutil
import subprocess
import tempfile
import threading
import time
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MODELLE = {"data": [{"numerical_id": 270, "status": "OK", "owned_by": "qwenplan", "context_window": 1000000,
                     "pricing": {"input_per_mtok": 1.5, "output_per_mtok": 4.5}, "name": "Qwen4 Max (Abo)"}]}


class Langsam(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        if self.path.startswith("/v1/models"):
            time.sleep(6)
        body = json.dumps(MODELLE).encode()
        try:
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass


class ModelllisteLangsam(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.mkdtemp(prefix="clau-langsam.")
        self.addCleanup(shutil.rmtree, self.t, ignore_errors=True)
        self.srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Langsam)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.addCleanup(self.srv.shutdown)
        self.cache = os.path.join(self.t, "cache", "clau", "owl_models.json")
        os.makedirs(os.path.dirname(self.cache))
        with open(self.cache, "w") as f:
            json.dump(MODELLE, f)

    def liste(self, url):
        skript = ('source <(sed -e "s#\\${BASH_SOURCE\\[0\\]}#%s/clau.sh#g" -e "/^load_config\\$/,\\$d" %s/clau.sh) '
                  '2>/dev/null; set +e; OWL_BASE_URL=%s; _owl_models_tsv; echo "rc=$?"' % (REPO, REPO, url))
        env = dict(os.environ, HOME=self.t, XDG_CACHE_HOME=os.path.join(self.t, "cache"),
                   XDG_CONFIG_HOME=os.path.join(self.t, "config"))
        return subprocess.run(["bash", "-c", skript], capture_output=True, text=True, env=env, timeout=60).stdout

    def test_langsam_nimmt_zwischenspeicher(self):
        out = self.liste("http://127.0.0.1:%d" % self.srv.server_port)
        self.assertIn("270\tOK\tqwenplan", out)

    def test_weg_keine_alten_zeilen(self):
        self.assertNotIn("270\t", self.liste("http://127.0.0.1:9"))          # nichts hört zu

    def test_alter_zwischenspeicher_nicht(self):
        alt = time.time() - 7 * 3600
        os.utime(self.cache, (alt, alt))
        self.assertNotIn("270\t", self.liste("http://127.0.0.1:%d" % self.srv.server_port))


if __name__ == "__main__":
    unittest.main()
