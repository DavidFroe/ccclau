#!/usr/bin/env python3
"""A2A in clau.sh: Schalter CLAU_A2A (auto/1/0), MCP-Eintrag, Sitzungsname, --a2a-list. Wegwerf-HOME.
Aufruf: python3 tests/test_a2a_clau.py"""
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = open(os.path.join(REPO, "clau.sh"), encoding="utf-8").read()


def funktion(name):
    m = re.search(r"^%s\(\) \{\n.*?^\}\n" % re.escape(name), SRC, re.S | re.M)
    assert m, name
    return m.group(0)


def json_fuer(**env):
    skript = "A2A_MCP_SCRIPT=%s\n%s\n%s\n_a2a_server_json" % (
        os.path.join(REPO, "a2a_mcp.py"), funktion("_a2a_aktiv"), funktion("_a2a_server_json"))
    e = {"PATH": os.environ["PATH"], "HOME": tempfile.gettempdir()}
    e.update(env)
    r = subprocess.run(["bash", "-c", skript], env=e, capture_output=True, text=True, timeout=30)
    return json.loads(r.stdout) if r.stdout.strip() else None


class T(unittest.TestCase):
    def test_auto_folgt_spawn(self):
        self.assertIsNone(json_fuer(CLAU_SPAWN_MCP="0"))
        self.assertIsNone(json_fuer())
        self.assertIsNotNone(json_fuer(CLAU_SPAWN_MCP="1"))

    def test_ausdruecklich(self):
        self.assertIsNone(json_fuer(CLAU_A2A="0", CLAU_SPAWN_MCP="1"))
        self.assertIsNotNone(json_fuer(CLAU_A2A="1", CLAU_SPAWN_MCP="0"))

    def test_eintrag(self):
        j = json_fuer(CLAU_A2A="1")
        self.assertEqual(j["type"], "stdio")
        self.assertTrue(j["args"][0].endswith("a2a_mcp.py"))
        self.assertEqual(j["env"]["CLAU_A2A_NAME"], "master")
        j = json_fuer(CLAU_A2A="1", CLAU_A2A_NAME="bau", CLAU_A2A_MODELL="owl:141", TMUX_PANE="%3")
        self.assertEqual(j["env"]["CLAU_A2A_NAME"], "bau")
        self.assertEqual(j["env"]["CLAU_A2A_MODELL"], "owl:141")
        self.assertEqual(j["env"]["TMUX_PANE"], "%3")

    def test_verdrahtung(self):
        # beide Konfigurationspfade (owl und Claude-Abo) nehmen a2a auf; Spawn gibt den Namen weiter
        self.assertIn('srv["a2a"]', SRC)
        self.assertEqual(SRC.count('srv["a2a"] = json.loads('), 2)
        self.assertIn("export CLAU_A2A_NAME=%q", SRC)
        self.assertIn("CLAU_SPAWN_MCP CLAU_A2A CLAU_WEBUI CLAU_WEBUI_PORT CLAU_LIST_MAX", SRC)   # wird in die Konfiguration gespeichert

    def test_a2a_list(self):
        with tempfile.TemporaryDirectory() as t:
            env = {"PATH": os.environ["PATH"], "HOME": t, "CLAU_A2A_DIR": os.path.join(t, "a2a"), "CLAU_OFFLINE": "1"}
            sys.path.insert(0, REPO)
            os.environ["CLAU_A2A_DIR"] = env["CLAU_A2A_DIR"]
            import a2a_store as st
            st.anmelden("bau", "x", "ausfuehrer", "owl:141")
            r = subprocess.run(["bash", os.path.join(REPO, "clau.sh"), "--a2a-list"], env=env, capture_output=True,
                               text=True, timeout=60)
            self.assertIn("bau", r.stdout, r.stderr[-400:])
            self.assertIn("ausfuehrer", r.stdout)


if __name__ == "__main__":
    unittest.main(verbosity=1)
