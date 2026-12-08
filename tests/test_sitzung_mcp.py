#!/usr/bin/env python3
"""plugin.json "sitzung_mcp": zusätzliche MCP-Server nur für Claude-Code-Sitzungen (z. B. Schaltplan-Zeichner).
Vertrag (Pfade im Ordner, Namen), Eintrag in mcp.json mit Plugin-Einstellungen, Anleitung im Sitzungsauftrag.
Wegwerf-Ordner, kein Netz. Aufruf: python3 tests/test_sitzung_mcp.py"""
import json
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)
import plugins  # noqa: E402


class SitzungMcp(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.mkdtemp(prefix="clau-smcp.")
        self.addCleanup(shutil.rmtree, self.t, ignore_errors=True)
        self.pl = os.path.join(self.t, "plugins", "testpl")
        os.makedirs(self.pl)
        for name, inhalt in (("t.py", ""), ("zeichner.sh", "#!/bin/bash\n"), ("zeichnen.md", "## Zeichnen\nNimm extract_circuit.")):
            with open(os.path.join(self.pl, name), "w") as f:
                f.write(inhalt)
        self.json({"sitzung_mcp": [{"name": "zeichner", "skript": "zeichner.sh", "anleitung": "zeichnen.md"}]})
        p = mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": self.t}, clear=False)
        p.start()
        self.addCleanup(p.stop)
        for ziel, wert in (("PLUGINS_USER", os.path.join(self.t, "plugins")), ("PLUGINS", os.path.join(self.t, "leer"))):
            q = mock.patch.object(plugins, ziel, wert)
            q.start()
            self.addCleanup(q.stop)

    def json(self, extra):
        d = {"name": "testpl", "titel": "T", "schalter": "CLAU_TESTPL", "mcp": "t.py",
             "konfig": ["CLAU_TESTPL_DIR"], "einrichtung": [{"key": "CLAU_TESTPL_DIR", "frage": "Ordner", "art": "text", "standard": ""}]}
        d.update(extra)
        with open(os.path.join(self.pl, "plugin.json"), "w") as f:
            json.dump(d, f)

    def test_vertrag(self):
        with open(os.path.join(self.pl, "plugin.json")) as f:
            self.assertEqual(plugins._sitzung_mcp_pruefen(json.load(f), self.pl), [])
        for falsch in ([{"name": "x", "skript": "../aussen.sh"}], [{"name": "x", "skript": "fehlt.sh"}],
                       [{"name": "clau_sitzung", "skript": "zeichner.sh"}], [{"name": "testpl", "skript": "zeichner.sh"}],
                       [{"name": "x", "skript": "zeichner.sh"}, {"name": "x", "skript": "zeichner.sh"}],
                       [{"name": "x", "skript": "zeichner.sh", "anleitung": "/etc/passwd"}], "kein-liste"):
            self.assertTrue(plugins._sitzung_mcp_pruefen({"name": "testpl", "sitzung_mcp": falsch}, self.pl), falsch)

    def test_server_und_anleitung_in_sitzung(self):
        import clau_sitzungen as cs
        plugins._conf_schreiben("testpl", {"CLAU_TESTPL_DIR": "/tmp/kicad"})
        servers = cs.mcp_server_bauen("testpl", "s1")
        self.assertEqual(servers["zeichner"]["command"], "bash")
        self.assertEqual(servers["zeichner"]["args"], [os.path.join(self.pl, "zeichner.sh")])
        self.assertEqual(servers["zeichner"]["env"].get("CLAU_TESTPL_DIR"), "/tmp/kicad")
        with mock.patch.object(cs, "SITZUNGEN_DIR", self.t), mock.patch.object(cs, "sub_presets", return_value=[]), \
                mock.patch.object(cs, "plugin_einstellung", return_value=""):
            with open(cs.agent_md_pfad_bauen("testpl", "s1"), encoding="utf-8") as f:
                self.assertIn("Nimm extract_circuit.", f.read())

    def test_ohne_feld_nichts(self):
        self.json({"sitzung_mcp": None})
        self.assertEqual(plugins.sitzung_mcp("testpl"), [])


if __name__ == "__main__":
    unittest.main()
