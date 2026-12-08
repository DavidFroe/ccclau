#!/usr/bin/env python3
"""Dauerhafter Aktivzustand (AKTIV in der Plugin-conf) schaltet MCP-Server frei,
Umgebung/.clau.conf übersteuert. Alles in Wegwerf-Ordnern (XDG_CONFIG_HOME, CLAU_PLUGINS_USER)."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)


class AktivDauerhaft(unittest.TestCase):
    # plugins liest CLAU_PLUGINS_USER beim Import → ein Ordner für die ganze Klasse
    @classmethod
    def setUpClass(cls):
        cls.t = tempfile.mkdtemp(prefix="clau-aktiv.")
        cls.alt = {k: os.environ.get(k) for k in ("XDG_CONFIG_HOME", "CLAU_PLUGINS_USER")}
        os.environ["CLAU_PLUGINS_USER"] = os.path.join(cls.t, "pl")
        d = os.path.join(cls.t, "pl", "dauer")
        os.makedirs(d)
        with open(os.path.join(d, "plugin.json"), "w") as f:
            json.dump({"name": "dauer", "titel": "T", "schalter": "CLAU_DAUER", "standard": "0",
                       "mcp": "m.py", "konfig": ["CLAU_DAUER_DIR"]}, f)
        open(os.path.join(d, "m.py"), "w").close()
        import plugins
        cls.plugins = plugins

    @classmethod
    def tearDownClass(cls):
        for k, v in cls.alt.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        shutil.rmtree(cls.t, ignore_errors=True)

    def setUp(self):
        # frische Plugin-conf je Test
        os.environ["XDG_CONFIG_HOME"] = tempfile.mkdtemp(prefix="cfg.", dir=self.t)

    def namen(self, pairs):
        return [n for n, _ in self.plugins.aktive_plugins(pairs)]

    def test_standard_aus(self):
        self.assertNotIn("dauer", self.namen([]))

    def test_aktiv_aus_conf(self):
        self.plugins._conf_schreiben("dauer", {"AKTIV": "1", "CLAU_DAUER_DIR": "/x"})
        eintraege = dict(self.plugins.aktive_plugins([]))
        self.assertIn("dauer", eintraege)
        self.assertEqual(eintraege["dauer"]["env"].get("CLAU_DAUER_DIR"), "/x")

    def test_umgebung_uebersteuert(self):
        self.plugins._conf_schreiben("dauer", {"AKTIV": "1"})
        self.assertNotIn("dauer", self.namen(["CLAU_DAUER=0"]))
        self.plugins._conf_schreiben("dauer", {"AKTIV": "0"})
        self.assertIn("dauer", self.namen(["CLAU_DAUER=1"]))

    def test_clau_plugin_on_off_und_liste(self):
        env = dict(os.environ, HOME=self.t, CLAU_OFFLINE="1")
        env.pop("CLAU_DAUER", None)

        def clau(*arg):
            return subprocess.run(["bash", os.path.join(REPO, "clau.sh"), *arg], env=env,
                                  stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=60)

        def liste():
            r = subprocess.run([sys.executable, os.path.join(REPO, "plugins.py"), "repo-list"],
                               env=env, capture_output=True, text=True, timeout=60)
            return [z for z in r.stdout.splitlines() if z.startswith("dauer ")][0]

        r = clau("--plugin-on", "dauer")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(liste().rstrip().endswith("an"))
        self.assertIn("dauer", self.namen([]))
        r = clau("--plugin-off", "dauer")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(liste().rstrip().endswith("aus"))
        r = clau("--plugin-on", "gibtsnicht")
        self.assertEqual(r.returncode, 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
