#!/usr/bin/env python3
"""Fremde MCP-Server (Repo ohne plugin.json): erkennen, installieren, Startbefehl, Update nur mit Bestätigung.
Aufruf: python3 tests/test_mcp_extern.py"""
import json
import os
import subprocess
import sys
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)
import plugins  # noqa: E402

PYPROJECT = '[project]\nname = "demo-mcp"\nversion = "0.1"\n[project.scripts]\ndemo-mcp = "demo.__main__:main"\n'


def git(ordner, *a):
    subprocess.run(["git", "-C", ordner, "-c", "user.email=t@t", "-c", "user.name=t", *a],
                   check=True, capture_output=True)


class Extern(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.mkdtemp(prefix="clau-extern.")
        self.quelle = os.path.join(self.t, "demo-mcp")
        os.makedirs(self.quelle)
        with open(os.path.join(self.quelle, "pyproject.toml"), "w") as f:
            f.write(PYPROJECT)
        with open(os.path.join(self.quelle, "README.md"), "w") as f:
            f.write("Start: `demo-mcp stdio`\n")
        git(self.quelle, "init", "-q")
        git(self.quelle, "add", "-A")
        git(self.quelle, "commit", "-qm", "init")
        self.alt = (plugins.PLUGINS_USER, plugins._conf_dir)
        plugins.PLUGINS_USER = os.path.join(self.t, "user")
        plugins._conf_dir = lambda: os.path.join(self.t, "conf")

    def tearDown(self):
        plugins.PLUGINS_USER, plugins._conf_dir = self.alt

    def installieren(self, **kw):
        return plugins.add(self.quelle, kw.pop("name", None), True, **kw)

    def test_erkennt_start_und_stdio(self):
        self.assertEqual(plugins._start_erkennen(self.quelle), "uvx --from {ordner} demo-mcp stdio")

    def test_installiert_und_liefert_server(self):
        self.assertEqual(self.installieren(), 0)
        p = [x for x in plugins.finden() if x["name"] == "demo-mcp"][0]
        self.assertEqual(p["schalter"], "CLAU_DEMO_MCP")
        e = plugins._server_eintrag(p, {"CLAU_DEMO_MCP": "1"})
        self.assertEqual(e["command"], "uvx")
        self.assertEqual(e["args"], ["--from", p["ordner"], "demo-mcp", "stdio"])
        self.assertIsNone(plugins._server_eintrag(p, {}), "Standard ist aus")

    def test_plugin_json_stoert_pull_nicht(self):
        self.installieren()
        ziel = os.path.join(plugins.PLUGINS_USER, "demo-mcp")
        st = subprocess.run(["git", "-C", ziel, "status", "--porcelain"], capture_output=True, text=True).stdout
        self.assertNotIn("plugin.json", st)

    def test_befehl_nur_erlaubte_programme(self):
        self.assertEqual(self.installieren(befehl="bash -c evil"), 1)
        self.assertFalse(os.path.exists(os.path.join(plugins.PLUGINS_USER, "demo-mcp")))
        self.assertIsNone(plugins._befehl_zerlegen("rm -rf /"))
        self.assertEqual(plugins._befehl_zerlegen("npx -y foo"), {"command": "npx", "args": ["-y", "foo"]})

    def test_ohne_erkennung_kein_install(self):
        os.remove(os.path.join(self.quelle, "pyproject.toml"))
        git(self.quelle, "add", "-A")
        git(self.quelle, "commit", "-qm", "ohne")
        self.assertEqual(self.installieren(), 1)

    def test_update_nur_mit_bestaetigung(self):
        self.installieren()
        with open(os.path.join(self.quelle, "neu.txt"), "w") as f:
            f.write("x")
        git(self.quelle, "add", "-A")
        git(self.quelle, "commit", "-qm", "neu")
        ziel = os.path.join(plugins.PLUGINS_USER, "demo-mcp")
        vorher = plugins._git_head(ziel)
        self.assertEqual(plugins.update("demo-mcp", False), 0)   # ohne Terminal/--yes: nicht übernommen
        self.assertEqual(plugins._git_head(ziel), vorher)
        self.assertEqual(plugins.update("demo-mcp", True), 0)
        self.assertNotEqual(plugins._git_head(ziel), vorher)

    def test_katalog_excel(self):
        self.assertIn("excel", plugins.KATALOG)
        self.assertIn("{ordner}", plugins.KATALOG_BEFEHL["excel"])
        self.assertEqual(plugins._befehl_zerlegen(plugins.KATALOG_BEFEHL["excel"])["command"], "uvx")


if __name__ == "__main__":
    unittest.main()
