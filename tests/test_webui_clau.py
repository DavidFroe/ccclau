#!/usr/bin/env python3
"""clau --webui: Standard aus, on/off/start/stop/status, Port wählbar. Wegwerf-HOME. Aufruf: python3 tests/test_webui_clau.py"""
import os
import socket
import subprocess
import tempfile
import time
import unittest
import urllib.request

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def frei():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


class T(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.mkdtemp(prefix="webuiclau-")
        self.env = {"PATH": os.environ["PATH"], "HOME": self.t, "CLAU_OFFLINE": "1", "CLAU_WEBUI_STATE": os.path.join(self.t, "st"),
                    "XDG_CONFIG_HOME": os.path.join(self.t, "cfg"), "XDG_DATA_HOME": os.path.join(self.t, "data"),
                    "XDG_STATE_HOME": os.path.join(self.t, "state"), "XDG_CACHE_HOME": os.path.join(self.t, "cache")}
        self.addCleanup(lambda: self.clau("--webui", "stop"))

    def clau(self, *a):
        # Arbeitsordner = Wegwerf-Ordner: save_config schreibt sonst die .clau.conf des aktuellen Ordners
        return subprocess.run(["bash", os.path.join(REPO, "clau.sh")] + list(a), env=self.env, capture_output=True, text=True,
                              timeout=120, cwd=self.t)

    def test_standard_aus(self):
        r = self.clau("--webui", "start")
        self.assertEqual(r.returncode, 1)
        self.assertIn("ausgeschaltet", r.stderr)

    def test_belegter_port_warnt_und_bleibt_aus(self):
        import socket
        sk = socket.socket(); sk.bind(("127.0.0.1", 0)); sk.listen(1)
        self.addCleanup(sk.close)
        r = self.clau("--webui", "on", "--port", str(sk.getsockname()[1]))
        self.assertEqual(r.returncode, 1)
        self.assertIn("Warnung", r.stderr)
        self.assertIn("AUS", r.stderr)
        conf = os.path.join(self.t, ".clau.conf")
        self.assertNotIn("CLAU_WEBUI=1", open(conf).read() if os.path.exists(conf) else "")
        self.assertEqual(self.clau("--webui", "start").returncode, 1)         # bleibt ausgeschaltet
        self.assertEqual(self.clau("--webui", "on", "--port", str(frei())).returncode, 0)   # freier Port geht

    def test_ablauf_mit_eigenem_port(self):
        port = str(frei())
        r = self.clau("--webui", "on", "--port", port)
        self.assertEqual(r.returncode, 0, r.stderr[-500:])
        self.assertIn("CLAU_WEBUI=", open(os.path.join(self.t, ".clau.conf")).read())
        r = self.clau("--webui", "start")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr[-500:])
        self.assertIn(port, r.stdout)
        with urllib.request.urlopen("http://127.0.0.1:%s/api/status" % port, timeout=10) as x:
            self.assertEqual(x.status, 200)
        self.assertEqual(self.clau("--webui", "status").returncode, 0)
        self.assertEqual(self.clau("--webui", "off").returncode, 0)
        time.sleep(0.5)
        self.assertEqual(self.clau("--webui", "status").returncode, 1)
        self.assertEqual(self.clau("--webui", "start").returncode, 1)       # wieder aus

    def test_eingaben(self):
        self.assertEqual(self.clau("--webui", "on", "--port", "abc").returncode, 1)
        self.assertEqual(self.clau("--webui", "unsinn").returncode, 1)
        self.assertEqual(self.clau("--webui", "status", "--zufall").returncode, 1)


if __name__ == "__main__":
    unittest.main(verbosity=1)
