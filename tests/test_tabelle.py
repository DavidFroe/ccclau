#!/usr/bin/env python3
"""Die Session-Tabelle richtet sich nach der Terminalbreite.   Aufruf: python3 tests/test_tabelle.py"""
import os
import re
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_namen import Basis  # noqa: E402

LANG = "KatzenspielWorkerVorarbeiter"


class Tabelle(Basis):
    def liste(self, cols):
        self.env["COLUMNS"] = str(cols)
        aus = self.clau(b"m\n0\nq\n")
        t = aus.split("Sessions — Seite")[1].split("Auswahl [Nr, n=weiter")[0]
        return [z for z in t.splitlines() if z.strip()]

    def setUp(self):
        super().setUp()
        self.clau(("n\n%s\nq\n" % LANG).encode())
        self.clau(b"n\nkurz\nq\n")

    def test_breit_zeigt_den_ganzen_namen(self):
        z = self.liste(160)
        self.assertTrue(any(LANG in l for l in z), z)
        self.assertTrue(all(len(l) <= 159 for l in z), [len(l) for l in z])

    def test_schmal_kuerzt_mit_punkten_wie_bisher(self):
        z = self.liste(80)
        zeile = [l for l in z if "KatzenspielWorker" in l][0]
        self.assertIn("…", zeile)
        self.assertNotIn(LANG, zeile)

    def test_spalten_bleiben_untereinander(self):
        for cols in (80, 110, 140, 200):
            z = self.liste(cols)
            kopf = z[1]
            pos = kopf.index("Harness")
            for l in z[2:]:
                if re.match(r"^\s*\d+\)", l):
                    self.assertEqual(l.index("Claude") if "Claude" in l else pos, pos, (cols, l))

    def test_ordner_bekommt_den_rest(self):
        z = self.liste(120)
        zeile = [l for l in z if LANG in l][0]
        self.assertRegex(zeile, r"\S+\s*$")


if __name__ == "__main__":
    unittest.main(verbosity=2)
