#!/usr/bin/env python3
"""Qode-Statusleiste zeigt den Sitzungsnamen in der Lücke zwischen Modus und Zustand.   Aufruf: python3 tests/test_fussleiste.py
Braucht die venv von Qode (~/.local/share/clau/nano-venv) oder CLAU_NANO_PYTHON; sonst übersprungen."""
import os
import subprocess
import sys
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PY = os.environ.get("CLAU_NANO_PYTHON") or os.path.expanduser("~/.local/share/clau/nano-venv/bin/python")

SKRIPT = r'''
import io, os, re, sys
sys.path.insert(0, sys.argv[1] + "/vendor/nano")
from nano_claude_code import screen as S
def leiste(cols, name):
    sc = S.Screen(); sc.active = True; sc.cols = cols; sc.rows = 30; sc.real = io.StringIO()
    sc.info = {"model": "owl:137", "api": "QuiteQue 192.0.2.13:7077", "effort": "auto", "mode": "accept all"}
    sc.ctx_used = lambda: 34000; sc.ctx_max = 99000
    os.environ["NANO_SESSION_NAME"] = name
    sc.draw_status()
    t = re.sub(r"\x1b\[[0-9;?]*[A-Za-z]|\x1b[78]", "", sc.real.getvalue()).replace("\r", "")
    assert S.vlen(t) <= cols - 1, (cols, S.vlen(t))
    return t
print(leiste(int(sys.argv[2]), sys.argv[3]))
'''


@unittest.skipUnless(os.path.exists(PY), "Qode-venv fehlt")
class Fussleiste(unittest.TestCase):
    def leiste(self, cols, name):
        r = subprocess.run([PY, "-I", "-c", SKRIPT, REPO, str(cols), name], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout.rstrip("\n")

    def test_name_zwischen_modus_und_zustand(self):
        t = self.leiste(160, "worker-status-dashboard")
        self.assertRegex(t, r"accept all\s+worker-status-dashboard\s+● idle")

    def test_mittig(self):
        t = self.leiste(160, "mitte")
        l, r = t.split("mitte")
        self.assertLessEqual(abs((len(l) - len(l.rstrip())) - (len(r) - len(r.lstrip()))), 1)

    def test_lang_wird_gekuerzt_und_passt(self):
        t = self.leiste(140, "x" * 80)
        self.assertIn("…", t)
        self.assertIn("accept all", t)

    def test_ohne_platz_oder_ohne_name_unveraendert(self):
        self.assertNotIn("dashboard", self.leiste(100, "worker-status-dashboard"))
        self.assertRegex(self.leiste(150, ""), r"accept all\s+● idle")

    def test_zeilenumbruch_im_namen(self):
        self.assertIn("mit Umbruch", self.leiste(150, "Spiel\tmit\nUmbruch"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
