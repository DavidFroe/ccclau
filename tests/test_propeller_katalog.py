#!/usr/bin/env python3
"""Propeller-Plugin in ccclau: Kurzname im Katalog, Menühinweis, 129/142 in der Schnellstartliste (ohne Netz)."""
import os
import re
import sys
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)
import plugins  # noqa: E402


class T(unittest.TestCase):
    def test_katalog(self):
        self.assertIn("propeller", plugins.KATALOG)
        self.assertTrue(plugins.KATALOG["propeller"].startswith("https://github.com/"))
        self.assertNotRegex(plugins.KATALOG["propeller"], r"\d+\.\d+\.\d+\.\d+")

    def test_menuehinweis_und_favoriten(self):
        s = open(os.path.join(REPO, "clau.sh"), encoding="utf-8").read()
        for text in ("Propeller-Plugin: AN", "Propeller-Plugin: aus", "clau --plugin-add propeller"):
            self.assertIn(text, s)
        m = re.search(r'^CLAU_MODEL_FAVS_STANDARD="([^"]+)"', s, re.M)
        favs = m.group(1).split()
        self.assertIn("129", favs)
        self.assertIn("142", favs)
        self.assertIn("141", favs)
        self.assertIn("137", favs)
        self.assertNotIn("120", favs)
        # 129 darf nicht aus der Portfolio-Liste gefiltert werden, sonst fehlt sie im Menü
        zeile = next(z for z in s.splitlines() if '"$id" == "121"' in z and "continue" in z)
        self.assertNotIn('"129"', zeile)
        self.assertNotIn('"141"', zeile)
        self.assertNotIn('"137"', zeile)


class MatlabKatalog(unittest.TestCase):
    """MATLAB lebt im privaten Plugin-Repo; ccclau kennt nur den Kurznamen."""

    def test_kurzname(self):
        self.assertTrue(plugins.KATALOG["matlab"].startswith("https://github.com/"))
        self.assertNotRegex(plugins.KATALOG["matlab"], r"\d+\.\d+\.\d+\.\d+")

    def test_nichts_eingebautes(self):
        self.assertFalse(os.path.exists(os.path.join(os.path.dirname(plugins.__file__), "plugins", "matlab")))


if __name__ == "__main__":
    unittest.main()
