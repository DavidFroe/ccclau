#!/usr/bin/env python3
"""Rechner-Plugin: ccclau kennt nur den Kurznamen, der Code lebt im eigenen Repo (ohne Netz)."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import plugins  # noqa: E402


class T(unittest.TestCase):
    def test_kurzname(self):
        self.assertEqual(plugins._quelle_aufloesen("rechner"), "https://github.com/DavidFroe/clau-plugin-admin.git")

    def test_eingebautes_admin_bleibt(self):
        self.assertNotIn("admin", plugins.KATALOG)
        self.assertTrue(os.path.isfile(os.path.join(os.path.dirname(plugins.__file__), "plugins", "admin", "plugin.json")))


if __name__ == "__main__":
    unittest.main()
