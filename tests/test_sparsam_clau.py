#!/usr/bin/env python3
"""Sparsam-Einbindung: MCP-Eintrag und Hook-Settings in clau.sh, Preset-Feld sparsam, Entscheidung im Spawn-MCP,
Stillstand in --spawn-list (still_min, --json), Stufenmeldung im Prompt. Wegwerf-HOME, kein Modell.
Aufruf: python3 tests/test_sparsam_clau.py"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = open(os.path.join(REPO, "clau.sh"), encoding="utf-8").read()
sys.path.insert(0, REPO)


def funktion(name):
    m = re.search(r"^%s\(\) \{\n.*?^\}\n" % re.escape(name), SRC, re.S | re.M)
    assert m, name
    return m.group(0)


class Bash(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.mkdtemp(prefix="spclau.")
        self.addCleanup(shutil.rmtree, self.t, ignore_errors=True)
        self.env = {"PATH": os.environ["PATH"], "HOME": self.t, "XDG_CACHE_HOME": self.t + "/cache", "XDG_CONFIG_HOME": self.t + "/cfg"}

    def lauf(self, code, **env):
        skript = "SPARSAM_MCP_SCRIPT=%s\nSPARSAM_HOOK_SCRIPT=%s\n%s\n%s\n%s" % (
            os.path.join(REPO, "sparsam_mcp.py"), os.path.join(REPO, "sparsam_hook.py"),
            funktion("_sparsam_server_json"), funktion("_sparsam_claude_args"), code)
        r = subprocess.run(["bash", "-c", skript], env=dict(self.env, **env), capture_output=True, text=True, timeout=30)
        return r.stdout

    def test_aus_ist_der_standard(self):
        self.assertEqual(self.lauf("_sparsam_server_json; _sparsam_claude_args"), "")
        self.assertEqual(self.lauf("_sparsam_server_json; _sparsam_claude_args", CLAU_SPARSAM="0"), "")

    def test_an_liefert_mcp_und_hook_settings(self):
        j = json.loads(self.lauf("_sparsam_server_json", CLAU_SPARSAM="1"))
        self.assertTrue(j["args"][0].endswith("sparsam_mcp.py"))
        self.assertEqual(j["env"]["CLAU_SPARSAM"], "1")
        a = self.lauf("_sparsam_claude_args", CLAU_SPARSAM="1").splitlines()
        self.assertEqual(a[0], "--settings")
        d = json.load(open(a[1]))
        self.assertIn("PreToolUse", d["hooks"])
        self.assertIn("PostToolUse", d["hooks"])
        self.assertTrue(a[1].startswith(self.t))                       # im Wegwerf-Cache, nicht im echten

    def test_keine_zweite_settings_datei_neben_der_fernsteuerung(self):
        self.assertEqual(self.lauf("_sparsam_claude_args", CLAU_SPARSAM="1", CLAU_API_HOOK_SETTINGS="/x.json"), "")

    def test_quelltext_haengt_alles_ein(self):
        self.assertIn('srv["sparsam"] = json.loads(sys.argv[8])', SRC)
        self.assertIn('srv["sparsam"] = json.loads(sys.argv[4])', SRC)
        self.assertEqual(SRC.count("_api_claude_args interactive; _sparsam_claude_args"), 3)
        self.assertIn("_api_claude_args headless; _sparsam_claude_args", SRC)
        self.assertIn("export CLAU_SPARSAM=1 CLAU_SPARSAM_FENSTER=", SRC)
        self.assertIn("--sparsam) sparsam=1", SRC)

    def test_prompttext_stufenmeldung(self):
        r = subprocess.run([sys.executable, os.path.join(REPO, "sparsam_mcp.py"), "text"], capture_output=True, text=True)
        self.assertIn("STUFE X FERTIG", r.stdout)
        self.assertIn("lese(datei, von, bis)", r.stdout)
        self.assertIn("Kontext 60 %", r.stdout)


class Presets(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.mkdtemp(prefix="sppre.")
        self.addCleanup(shutil.rmtree, self.t, ignore_errors=True)
        self.env = dict(os.environ, HOME=self.t, XDG_CONFIG_HOME=self.t + "/cfg", XDG_CACHE_HOME=self.t + "/cache")

    def rollen(self, *a):
        return subprocess.run([sys.executable, os.path.join(REPO, "rollen.py"), *a], env=self.env, capture_output=True, text=True, timeout=30)

    def test_preset_feld(self):
        r = self.rollen("preset", "klein", "harness=pi", "modell=owl:129", "sparsam=ja")
        self.assertEqual(r.returncode, 0, r.stderr + r.stdout)
        d = json.loads(self.rollen("presets-json").stdout)
        self.assertEqual(d["klein"]["sparsam"], "ja")
        self.assertNotEqual(self.rollen("preset", "klein", "sparsam=vielleicht").returncode, 0)
        self.rollen("preset", "klein", "sparsam=auto")
        self.assertNotIn("sparsam", json.loads(self.rollen("presets-json").stdout)["klein"])


class Entscheidung(unittest.TestCase):
    """_sparsam_fenster im Spawn-MCP: ja/nein/auto nach Kontextgröße, globaler Schalter."""

    @classmethod
    def setUpClass(cls):
        cls.t = tempfile.mkdtemp(prefix="spent.")
        os.makedirs(cls.t + "/clau")
        json.dump({"data": [{"id": 129, "numerical_id": 129, "context_window": 99328},
                            {"id": 142, "numerical_id": 142, "context_window": 262144}]}, open(cls.t + "/clau/owl_models.json", "w"))
        os.environ["XDG_CACHE_HOME"] = cls.t
        os.environ.pop("CLAU_SPARSAM", None)
        quelle = open(os.path.join(REPO, "clau_spawn_mcp.py"), encoding="utf-8").read().split("for line in sys.stdin:")[0]
        cls.ns = {"__file__": os.path.join(REPO, "clau_spawn_mcp.py"), "__name__": "spawn_t"}
        exec(compile(quelle, "clau_spawn_mcp.py", "exec"), cls.ns)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.t, ignore_errors=True)

    def f(self, p, m, g=None):
        if g is None:
            os.environ.pop("CLAU_SPARSAM", None)
        else:
            os.environ["CLAU_SPARSAM"] = g
        try:
            return self.ns["_sparsam_fenster"](p, m)
        finally:
            os.environ.pop("CLAU_SPARSAM", None)

    def test_auto_nur_bei_kleinem_kontext(self):
        self.assertEqual(self.f({}, "owl:129"), 99328)
        self.assertEqual(self.f({}, "owl:141"), 97000)
        self.assertEqual(self.f({}, "owl:142"), 0)
        self.assertEqual(self.f({}, "sonnet"), 0)
        self.assertEqual(self.f({}, "owl:9999"), 0)            # unbekannt: aus

    def test_preset_und_global(self):
        self.assertEqual(self.f({"sparsam": "nein"}, "owl:129"), 0)
        self.assertEqual(self.f({"sparsam": "ja"}, "owl:142"), 262144)
        self.assertEqual(self.f({"sparsam": "ja"}, "sonnet"), 1000000)      # ja gilt auch bei großem Kontext (Fenster = echtes)
        self.assertEqual(self.f({"sparsam": "ja"}, "owl:9999"), 97000)
        self.assertEqual(self.f({"sparsam": "ja"}, "owl:129", "0"), 0)
        self.assertEqual(self.f({}, "owl:129", "0"), 0)
        self.assertEqual(self.f({}, "owl:9999", "1"), 97000)


class Stillstand(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.mkdtemp(prefix="spstill.")
        self.addCleanup(shutil.rmtree, self.t, ignore_errors=True)
        self.env = dict(os.environ, HOME=self.t, XDG_CACHE_HOME=self.t + "/cache", XDG_CONFIG_HOME=self.t + "/cfg")
        os.makedirs(self.t + "/cache/clau/sparsam")

    def fort(self, *a, eingabe=None):
        r = subprocess.run([sys.executable, os.path.join(REPO, "clau_fortschritt.py"), *a], env=self.env, input=eingabe,
                           capture_output=True, text=True, timeout=30)
        return r.stdout.strip()

    def stempel(self, sid, vor_min):
        json.dump({"t": int(time.time()) - vor_min * 60}, open("%s/cache/clau/sparsam/%s.json" % (self.t, sid), "w"))

    def test_still_min_aus_stempel(self):
        self.stempel("abcd1234-0000-0000-0000-000000000000", 45)
        m = int(self.fort("still", "clau-abcd1234"))
        self.assertIn(m, (45, 46))
        self.assertEqual(self.fort("still", "clau-ffffffff"), "")        # unbekannt (auch kein tmux-Eintrag)

    def test_lesen_zeigt_steht_seit_ab_schwelle(self):
        self.stempel("abcd1234-0000-0000-0000-000000000000", 45)
        self.assertIn("steht seit 4", self.fort("lesen", "clau-abcd1234"))
        self.stempel("abcd1234-0000-0000-0000-000000000000", 5)
        self.assertNotIn("steht seit", self.fort("lesen", "clau-abcd1234"))

    def test_schwelle_aus_sparsam_json(self):
        os.makedirs(self.t + "/cfg/clau")
        json.dump({"still_min": 2}, open(self.t + "/cfg/clau/sparsam.json", "w"))
        self.stempel("abcd1234-0000-0000-0000-000000000000", 5)
        self.assertIn("steht seit 5", self.fort("lesen", "clau-abcd1234"))

    def test_spawnjson_hat_still_min(self):
        self.stempel("abcd1234-0000-0000-0000-000000000000", 61)
        a = json.loads(self.fort("spawnjson", eingabe="clau-abcd1234\tlaeuft\tbau\n"))
        self.assertEqual(a[0]["tmux"], "clau-abcd1234")
        self.assertEqual(a[0]["name"], "bau")
        self.assertIn(a[0]["still_min"], (61, 62))
        self.assertIn("fortschritt", a[0])


if __name__ == "__main__":
    unittest.main(verbosity=1)
