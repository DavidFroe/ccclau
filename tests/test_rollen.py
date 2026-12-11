#!/usr/bin/env python3
"""Modelle je Rolle (rollen.py): agent / subagent / nanobot – Speichern, Prüfen, Wirkung an allen drei Stellen.
Wegwerf-HOME (XDG_CONFIG_HOME), kein Netz.
Aufruf: python3 tests/test_rollen.py
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)


class Rollen(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.mkdtemp(prefix="clau-rollen.")
        self.addCleanup(shutil.rmtree, self.t, ignore_errors=True)
        self.alt = os.environ.get("XDG_CONFIG_HOME")
        os.environ["XDG_CONFIG_HOME"] = self.t
        self.addCleanup(self.zurueck)
        self.env = dict(os.environ, XDG_CONFIG_HOME=self.t, HOME=self.t)

    def zurueck(self):
        if self.alt is None:
            os.environ.pop("XDG_CONFIG_HOME", None)
        else:
            os.environ["XDG_CONFIG_HOME"] = self.alt

    def r(self, *a):
        return subprocess.run([sys.executable, os.path.join(REPO, "rollen.py"), *a], env=self.env,
                              capture_output=True, text=True, timeout=30)

    def test_setzen_lesen_zuruecksetzen(self):
        self.assertEqual(self.r("wert", "agent", "modell").stdout, "\n")
        r = self.r("setze", "agent", "modell=owl:141", "harness=pi", "effort=low")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.r("wert", "agent", "harness").stdout.strip(), "pi")
        with open(os.path.join(self.t, "clau", "rollen.json")) as f:
            self.assertEqual(json.load(f)["agent"], {"modell": "owl:141", "harness": "pi", "effort": "low"})
        self.assertEqual(oct(os.stat(os.path.join(self.t, "clau", "rollen.json")).st_mode & 0o777), "0o600")
        self.assertEqual(self.r("setze", "agent", "harness=").returncode, 0)    # leer = Standard
        self.assertEqual(self.r("wert", "agent", "harness").stdout.strip(), "")
        self.assertIn("harness=claude (Standard)", self.r("zeigen").stdout)

    def test_ungueltiges_abgelehnt(self):
        for a in (("setze", "agent", "harness=bash"), ("setze", "agent", "effort=riesig"),
                  ("setze", "subagent", "harness=pi"), ("setze", "nanobot", "effort=low"),
                  ("setze", "chef", "modell=x"), ("setze", "agent", "modell=a;rm -rf /"),
                  ("setze", "agent", "modell")):
            r = self.r(*a)
            self.assertNotEqual(r.returncode, 0, a)
        self.assertFalse(os.path.exists(os.path.join(self.t, "clau", "rollen.json")))

    def test_nanobot_bilder(self):
        self.assertEqual(self.r("setze", "nanobot", "bilder=ja").returncode, 0)
        self.assertNotEqual(self.r("setze", "nanobot", "bilder=vielleicht").returncode, 0)
        self.assertNotEqual(self.r("setze", "agent", "bilder=ja").returncode, 0)
        import front_instanz
        with open(front_instanz.__file__, encoding="utf-8") as f:
            q = f.read()
        self.assertIn('preset["supports_images"] = bilder == "ja"', q)
        self.assertIn('"supports_images": rollen.wert("nanobot", "bilder") == "ja"', q)

    def test_nanobot_ohne_owl_praefix(self):
        self.r("setze", "nanobot", "modell=owl:271")
        self.assertEqual(self.r("wert", "nanobot", "modell").stdout.strip(), "271")

    def test_plugin_sitzungen_nehmen_subagent(self):
        import importlib
        import clau_sitzungen
        importlib.reload(clau_sitzungen)
        alt = {k: os.environ.pop(k, None) for k in ("CLAU_SITZUNGEN_MODELL", "CLAU_SITZUNGEN_EFFORT")}
        self.addCleanup(lambda: [os.environ.__setitem__(k, v) for k, v in alt.items() if v is not None])
        self.assertEqual(clau_sitzungen.standard_modell(), "sonnet")
        self.assertEqual(clau_sitzungen.standard_effort(), "medium")
        self.r("setze", "subagent", "modell=owl:45", "effort=low")
        self.assertEqual(clau_sitzungen.standard_modell(), "owl:45")
        self.assertEqual(clau_sitzungen.standard_effort(), "low")
        os.environ["CLAU_SITZUNGEN_MODELL"] = "opus"                          # Umgebung geht vor
        self.assertEqual(clau_sitzungen.standard_modell(), "opus")
        os.environ.pop("CLAU_SITZUNGEN_MODELL")

    def test_presets(self):
        self.assertEqual(self.r("preset", "pi-auto", "harness=pi", "modell=owl:279", "info=Qwen Auto").returncode, 0)
        self.assertEqual(self.r("preset", "cc-141", "harness=claude", "modell=owl:141", "effort=low").returncode, 0)
        self.r("setze", "subagent", "effort=low")                                # Presets bleiben erhalten
        import rollen
        self.assertEqual([p["name"] for p in rollen.presets()], ["pi-auto", "cc-141"])
        self.assertEqual(rollen.preset("cc-141")["effort"], "low")
        # Änderung hält den Listenplatz (Menü-Nummern bleiben stabil), neue ans Ende
        self.r("preset", "pi-auto", "modell=owl:270")
        self.r("preset", "pi-max", "harness=pi", "modell=owl:270")
        self.assertEqual([p["name"] for p in rollen.presets()], ["pi-auto", "cc-141", "pi-max"])
        for falsch in (("preset", "X Y", "harness=pi", "modell=a"), ("preset", "a", "harness=nano", "modell=x"),
                       ("preset", "b", "harness=pi"), ("preset", "c", "harness=pi", "modell=a;rm")):
            self.assertNotEqual(self.r(*falsch).returncode, 0, falsch)
        self.assertEqual(self.r("preset-weg", "pi-auto").returncode, 0)
        self.assertNotEqual(self.r("preset-weg", "pi-auto").returncode, 0)
        self.assertIn("cc-141", self.r("zeigen").stdout)

    def test_plugin_presets_und_bot(self):
        # Wegwerf-Plugin mit …_SUB_PRESETS im Benutzer-Ort (nichts Echtes wird angefasst)
        pl = os.path.join(self.t, "plugins", "testpl")
        os.makedirs(pl)
        with open(os.path.join(pl, "plugin.json"), "w") as f:
            json.dump({"name": "testpl", "titel": "Test", "schalter": "CLAU_TESTPL", "mcp": "t.py",
                       "konfig": ["CLAU_TESTPL_SUB_PRESETS"],
                       "einrichtung": [{"key": "CLAU_TESTPL_SUB_PRESETS", "frage": "Presets", "art": "text", "standard": ""}]}, f)
        open(os.path.join(pl, "t.py"), "w").close()
        self.env["CLAU_PLUGINS_USER"] = os.path.join(self.t, "plugins")
        self.env["CLAU_PLUGINS_DIR"] = os.path.join(self.t, "leer")
        env = dict(self.env, CLAU_BOT_NAME="bot")
        p = subprocess.Popen([sys.executable, os.path.join(REPO, "verwaltung_mcp.py")], stdin=subprocess.PIPE,
                             stdout=subprocess.PIPE, text=True, env=env)
        def ruf(i, name, args):
            return {"jsonrpc": "2.0", "id": i, "method": "tools/call", "params": {"name": name, "arguments": args}}
        anfragen = [
            ruf(1, "preset_setzen", {"name": "pi-auto", "harness": "pi", "modell": "owl:279"}),
            ruf(2, "preset_setzen", {"name": "cc-141", "harness": "claude", "modell": "owl:141", "effort": "low"}),
            ruf(3, "plugin_presets_setzen", {"plugin": "testpl", "presets": "pi-auto, cc-141"}),
            ruf(4, "plugin_presets_setzen", {"plugin": "testpl", "presets": "gibtsnicht"}),
            ruf(5, "preset_entfernen", {"name": "cc-141"}),
            ruf(6, "presets_liste", {}),
            ruf(7, "plugin_presets_setzen", {"plugin": "unbekannt", "presets": ""}),
        ]
        out, _ = p.communicate("".join(json.dumps(a) + "\n" for a in anfragen), timeout=60)
        r = {d["id"]: d["result"] for d in map(json.loads, out.splitlines())}
        for i in (1, 2, 3, 5, 6):
            self.assertFalse(r[i]["isError"], (i, r[i]))
        self.assertTrue(r[4]["isError"])
        self.assertTrue(r[7]["isError"])
        self.assertIn("pi-auto", r[6]["content"][0]["text"])
        self.assertNotIn("cc-141", r[6]["content"][0]["text"])
        with open(os.path.join(self.t, "clau", "plugins", "testpl.conf")) as f:
            self.assertIn("CLAU_TESTPL_SUB_PRESETS=pi-auto,cc-141", f.read())   # 4 hat nichts überschrieben

    def test_clau_sh_rolle(self):
        self.r("setze", "subagent", "modell=haiku")
        skript = ('CLAU_DIR=%s; source <(sed -n "/^_rolle() {/,/^}/p" %s/clau.sh); _rolle subagent modell; '
                  '_rolle agent modell; echo "[ende]"' % (REPO, REPO))
        out = subprocess.run(["bash", "-c", skript], env=self.env, capture_output=True, text=True, timeout=30).stdout
        self.assertEqual(out, "haiku\n\n[ende]\n")

    def test_bot_nimmt_nanobot_modell(self):
        import front_instanz
        cfg = {"tools": {}, "modelPresets": {"qq": {"model": "222"}}}
        self.r("setze", "nanobot", "modell=owl:124")
        # derselbe Block wie in front_instanz.aktualisieren
        import rollen
        m = os.environ.get("CLAU_FRONT_MODELL") or rollen.wert("nanobot", "modell")
        for preset in cfg["modelPresets"].values():
            preset["model"] = m[4:] if m.startswith("owl:") else m
        self.assertEqual(cfg["modelPresets"]["qq"]["model"], "124")
        with open(front_instanz.__file__, encoding="utf-8") as f:
            quelle = f.read()
        self.assertIn('rollen.wert("nanobot", "modell")', quelle)                 # in aktualisieren und anlegen
        self.assertEqual(quelle.count('rollen.wert("nanobot", "modell")'), 2)

    def test_verwaltung_werkzeuge(self):
        env = dict(self.env, CLAU_BOT_NAME="bot")
        p = subprocess.Popen([sys.executable, os.path.join(REPO, "verwaltung_mcp.py")], stdin=subprocess.PIPE,
                             stdout=subprocess.PIPE, text=True, env=env)
        anfragen = [
            {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
             "params": {"name": "modell_fuer_rolle_setzen", "arguments": {"rolle": "agent", "modell": "sonnet"}}},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/call",
             "params": {"name": "modelle_je_rolle", "arguments": {}}},
            {"jsonrpc": "2.0", "id": 3, "method": "tools/call",
             "params": {"name": "modell_fuer_rolle_setzen", "arguments": {"rolle": "agent", "harness": "bash"}}},
        ]
        out, _ = p.communicate("".join(json.dumps(a) + "\n" for a in anfragen), timeout=60)
        antworten = {d["id"]: d["result"] for d in map(json.loads, out.splitlines())}
        self.assertFalse(antworten[1]["isError"])
        self.assertIn("modell=sonnet", antworten[2]["content"][0]["text"])
        self.assertTrue(antworten[3]["isError"])


if __name__ == "__main__":
    unittest.main()
