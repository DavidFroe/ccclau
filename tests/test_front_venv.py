#!/usr/bin/env python3
"""front_instanz.venv_anlegen: normaler Weg, Rückfall auf uv, saubere Aufgabe. Aufruf: python3 tests/test_front_venv.py"""
import os, sys, tempfile, shutil, unittest
from unittest import mock
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import front_instanz as F


class R:
    def __init__(self, rc): self.returncode = rc


class Venv(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(prefix="fv.")
        self.addCleanup(shutil.rmtree, self.d, ignore_errors=True)
        self.v = os.path.join(self.d, "venv")

    def pip(self):
        os.makedirs(os.path.join(self.v, "bin"), exist_ok=True)
        open(os.path.join(self.v, "bin", "pip"), "w").close()

    def test_normaler_weg(self):
        aufrufe = []
        def run(c, *a, **k):
            aufrufe.append(c); self.pip(); return R(0)
        with mock.patch.object(F.subprocess, "run", run):
            self.assertTrue(F.venv_anlegen(self.v))
        self.assertEqual(len(aufrufe), 1)

    def test_rueckfall_uv_wenn_venv_paket_fehlt(self):
        aufrufe = []
        def run(c, *a, **k):
            aufrufe.append(c)
            if c[0] == "/x/uv": self.pip(); return R(0)
            os.makedirs(self.v, exist_ok=True); return R(1)       # halbes venv ohne pip
        with mock.patch.object(F.subprocess, "run", run), mock.patch.object(F.shutil, "which", lambda n: "/x/uv"):
            self.assertTrue(F.venv_anlegen(self.v))
        self.assertIn("--seed", aufrufe[-1])
        self.assertTrue(os.path.isfile(os.path.join(self.v, "bin", "pip")))

    def test_ohne_uv_false_und_aufgeraeumt(self):
        def run(c, *a, **k):
            os.makedirs(self.v, exist_ok=True); return R(1)
        with mock.patch.object(F.subprocess, "run", run), mock.patch.object(F.shutil, "which", lambda n: None):
            self.assertFalse(F.venv_anlegen(self.v))
        self.assertFalse(os.path.exists(self.v))

    def test_uv_scheitert_false_und_aufgeraeumt(self):
        def run(c, *a, **k):
            os.makedirs(self.v, exist_ok=True); return R(1)
        with mock.patch.object(F.subprocess, "run", run), mock.patch.object(F.shutil, "which", lambda n: "/x/uv"):
            self.assertFalse(F.venv_anlegen(self.v))
        self.assertFalse(os.path.exists(self.v))


if __name__ == "__main__":
    unittest.main()
