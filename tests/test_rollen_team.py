#!/usr/bin/env python3
"""plugin.json "rollen": Fachrollen für die Unteragenten einer Plugin-Sitzung – Vertrag, erzeugte Einstellungsfelder
(Harness/Modell/Prompt je Rolle), Auflösung (Einstellung > Plugin-Vorgabe > automatisch), Weitergabe an pi_sub/clau_spawn,
Team im Sitzungsauftrag. Wegwerf-Ordner, kein Netz. Aufruf: python3 tests/test_rollen_team.py"""
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)
import plugins  # noqa: E402
import clau_sitzungen as cs  # noqa: E402

ROLLEN = [
    {"name": "entwickler", "titel": "Entwickler", "beschreibung": "Rechnet Schaltungen aus.", "prompt": "rollen/e.md"},
    {"name": "pruefer", "titel": "Prüfer", "beschreibung": "Prüft nur.", "prompt": "rollen/p.md", "nur_lesen": True,
     "harness": "pi", "modell": "owl:270"},
]


class Basis(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.mkdtemp(prefix="clau-rollen.")
        self.addCleanup(shutil.rmtree, self.t, ignore_errors=True)
        self.pl = os.path.join(self.t, "plugins", "testpl")
        os.makedirs(os.path.join(self.pl, "rollen"))
        for n, inhalt in (("t.py", ""), ("rollen/e.md", "Rechne sauber."), ("rollen/p.md", "Nur lesen.")):
            with open(os.path.join(self.pl, n), "w", encoding="utf-8") as f:
                f.write(inhalt)
        self.json({})
        p = mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": self.t}, clear=False)
        p.start()
        self.addCleanup(p.stop)
        for ziel, wert in (("PLUGINS_USER", os.path.join(self.t, "plugins")), ("PLUGINS", os.path.join(self.t, "leer"))):
            q = mock.patch.object(plugins, ziel, wert)
            q.start()
            self.addCleanup(q.stop)
        cs._ABO_MERKER.clear()

    def json(self, extra):
        d = {"name": "testpl", "titel": "T", "schalter": "CLAU_TESTPL", "mcp": "t.py", "konfig": [],
             "rollen": ROLLEN}
        d.update(extra)
        with open(os.path.join(self.pl, "plugin.json"), "w", encoding="utf-8") as f:
            json.dump(d, f)

    def rollen(self, abo, pi_modell="owl:278"):
        with mock.patch.object(cs, "abo_claude_da", return_value=abo), \
                mock.patch.object(cs, "standard_team_modell_pi", return_value=pi_modell):
            return {r["name"]: r for r in cs.rollen_laden("testpl")}


class Vertrag(Basis):
    def test_felder_werden_erzeugt(self):
        d, fehler = plugins.vertrag_pruefen(self.pl)
        self.assertEqual([f for f in fehler if "mcp" not in f.lower()], [], fehler)
        for k in ("CLAU_TESTPL_ROLLE_ENTWICKLER_HARNESS", "CLAU_TESTPL_ROLLE_ENTWICKLER_MODELL", "CLAU_TESTPL_ROLLE_PRUEFER_PROMPT"):
            self.assertIn(k, d["konfig"])
            self.assertIn(k, [e["key"] for e in d["einrichtung"]])
        self.assertEqual(len([k for k in d["konfig"] if "_ROLLE_" in k]), 6)
        p = [x for x in plugins.finden() if x["name"] == "testpl"][0]
        self.assertIn("CLAU_TESTPL_ROLLE_PRUEFER_MODELL", p["konfig"])

    def test_fehler(self):
        for falsch in ("keine liste", [{"name": "A B", "beschreibung": "x", "prompt": "rollen/e.md"}],
                       [{"name": "a", "prompt": "rollen/e.md"}], [{"name": "a", "beschreibung": "x", "prompt": "../aussen.md"}],
                       [{"name": "a", "beschreibung": "x", "prompt": "rollen/fehlt.md"}],
                       [{"name": "a", "beschreibung": "x", "prompt": "rollen/e.md", "harness": "gpt"}],
                       [{"name": "a", "beschreibung": "x", "prompt": "rollen/e.md"}, {"name": "a", "beschreibung": "x", "prompt": "rollen/e.md"}],
                       [{"name": "a", "beschreibung": "x", "prompt": "rollen/e.md", "nur_lesen": "ja"}]):
            self.assertTrue(plugins._rollen_pruefen({"name": "testpl", "rollen": falsch}, self.pl), falsch)
        with open(os.path.join(self.pl, "rollen", "e.md"), "w") as f:
            f.write("x" * 4001)
        self.assertTrue(any("zu lang" in x for x in plugins._rollen_pruefen({"rollen": ROLLEN}, self.pl)))


class Aufloesung(Basis):
    def test_automatik_mit_abo(self):
        r = self.rollen(abo=True)
        self.assertEqual((r["entwickler"]["harness"], r["entwickler"]["modell"]), ("claude", "sonnet"))
        self.assertEqual((r["pruefer"]["harness"], r["pruefer"]["modell"]), ("pi", "owl:270"))   # Vorgabe im Plugin
        self.assertEqual(r["entwickler"]["prompt"], "Rechne sauber.")
        self.assertTrue(r["pruefer"]["nur_lesen"])

    def test_automatik_ohne_abo_nimmt_pi_mit_standardmodell(self):
        r = self.rollen(abo=False)
        self.assertEqual((r["entwickler"]["harness"], r["entwickler"]["modell"]), ("pi", "owl:278"))

    def test_nichts_da_rolle_entfaellt(self):
        r = self.rollen(abo=False, pi_modell="")
        self.assertNotIn("entwickler", r)
        self.assertIn("pruefer", r)                      # hat ein festes Modell

    def test_einstellung_geht_vor(self):
        plugins._conf_schreiben("testpl", {"CLAU_TESTPL_ROLLE_ENTWICKLER_HARNESS": "pi",
                                           "CLAU_TESTPL_ROLLE_ENTWICKLER_MODELL": "owl:270",
                                           "CLAU_TESTPL_ROLLE_PRUEFER_MODELL": "owl:279"})
        eigen = os.path.join(self.t, "mein.md")
        with open(eigen, "w", encoding="utf-8") as f:
            f.write("Eigener Prompt.")
        plugins._conf_schreiben("testpl", {"CLAU_TESTPL_ROLLE_ENTWICKLER_PROMPT": eigen})
        r = self.rollen(abo=True)
        self.assertEqual((r["entwickler"]["harness"], r["entwickler"]["modell"]), ("pi", "owl:270"))
        self.assertEqual(r["entwickler"]["prompt"], "Eigener Prompt.")
        self.assertEqual(r["pruefer"]["modell"], "owl:279")

    def test_claude_ohne_modell_ohne_abo_faellt_auf_standardmodell(self):
        plugins._conf_schreiben("testpl", {"CLAU_TESTPL_ROLLE_ENTWICKLER_HARNESS": "claude"})
        r = self.rollen(abo=False)
        self.assertEqual(r["entwickler"]["modell"], "owl:278")


class Weitergabe(Basis):
    def test_presets_und_server(self):
        with mock.patch.object(cs, "abo_claude_da", return_value=True), \
                mock.patch.object(cs, "standard_team_modell_pi", return_value="owl:278"):
            namen = [p["name"] for p in cs.sub_presets("testpl")]
            self.assertEqual(namen, ["entwickler", "pruefer"])
            sp = cs.spawn_server("testpl")
            presets = json.loads(sp["env"]["CLAU_SPAWN_PRESETS_JSON"])
            # spawn bekommt alle Presets (pi+claude) — spawn.starten startet beide
            self.assertEqual(set(presets), {"entwickler", "pruefer"})
            self.assertEqual(presets["entwickler"]["prompt"], "Rechne sauber.")
            gesehen = {}

            def lauf(cmd, env=None, **k):
                gesehen.update(env)
                return subprocess.CompletedProcess(cmd, 0, stdout='{"command": "x", "env": {"A": "1"}}\n', stderr="")
            with mock.patch.object(cs.subprocess, "run", side_effect=lauf):
                pi = cs.pi_sub_server("testpl")
            self.assertEqual(pi["env"]["A"], "1")
            self.assertEqual(json.loads(pi["env"]["CLAU_PI_SUB_PROMPTS_JSON"]), {"pruefer": "Nur lesen."})
            self.assertEqual(pi["env"]["CLAU_PI_SUB_NUR_LESEN"], "pruefer")
            self.assertEqual(gesehen["CLAU_PI_SUB_PRESETS"], "pruefer=owl:270")

    def test_team_im_sitzungsauftrag(self):
        with mock.patch.object(cs, "abo_claude_da", return_value=True), mock.patch.object(cs, "standard_team_modell_pi", return_value="owl:278"), \
                mock.patch.object(cs, "SITZUNGEN_DIR", self.t), mock.patch.object(cs, "plugin_einstellung", return_value=""):
            with open(cs.agent_md_pfad_bauen("testpl", "s1"), encoding="utf-8") as f:
                text = f.read()
        self.assertIn("Dein Team", text)
        # einheitlicher Weg: spawn.starten für alle Presets (pi und claude)
        self.assertIn('starten(preset="pruefer"', text)
        self.assertIn('starten(preset="entwickler"', text)
        self.assertIn("nur lesen", text)


class Unteragenten(Basis):
    def _pi(self, preset, nur_lesen=False):
        fake = os.path.join(self.t, "pi")
        with open(fake, "w") as f:
            f.write("#!/bin/sh\nfor a in \"$@\"; do echo \"ARG:$a\"; done\n")
        os.chmod(fake, os.stat(fake).st_mode | stat.S_IEXEC)
        env = dict(os.environ, CLAU_PI_BIN=fake, CLAU_PI_SUB_PRESETS_JSON=json.dumps({"pruefer": {"model": "owl/270"}, "entwickler": {"model": "owl/278"}}),
                   CLAU_PI_SUB_PROMPTS_JSON=json.dumps({"pruefer": "Nur lesen.", "entwickler": "Rechne sauber."}),
                   CLAU_PI_SUB_NUR_LESEN="pruefer", CLAU_PI_SUB_LOG_DIR=os.path.join(self.t, "log"))
        zeilen = [{"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "pi_agent_starten",
                  "arguments": {"auftrag": "Prüfe X", "preset": preset, "nur_lesen": nur_lesen} if preset else {"auftrag": "Prüfe X"}}},
                  {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "pi_agent_abwarten", "arguments": {}}}]
        r = subprocess.run([sys.executable, os.path.join(REPO, "pi_sub_mcp.py")], input="".join(json.dumps(z) + "\n" for z in zeilen),
                           capture_output=True, text=True, timeout=60, env=env)
        antworten = {d["id"]: d["result"] for d in map(json.loads, [l for l in r.stdout.splitlines() if l.startswith("{")]) if "result" in d}
        return antworten[2]["content"][0]["text"]

    def test_rollenprompt_und_nur_lesen(self):
        out = self._pi("pruefer")
        self.assertIn("Nur lesen.", out)
        self.assertIn("ARG:read,bash,grep,find,ls", out)            # Rolle ist schreibgeschützt, auch ohne nur_lesen
        out = self._pi("entwickler")
        self.assertIn("Rechne sauber.", out)
        self.assertIn("read,bash,edit,write", out)
        out = self._pi(None)
        # Preset-Vorgabe: ohne Angabe nimmt er das erste Preset (pruefer) samt Rolle
        self.assertIn("Nur lesen.", out)
        self.assertIn("owl/270", out)

    def test_spawn_prompt_gehoert_zum_preset(self):
        # clau_spawn_mcp.py liest beim Import stdin (Server-Schleife): nur den Teil davor laden
        with open(os.path.join(REPO, "clau_spawn_mcp.py"), encoding="utf-8") as f:
            quelltext = f.read().split("for line in sys.stdin:")[0]
        env = {"CLAU_SPAWN_PRESETS_JSON": json.dumps({"entwickler": {"modell": "sonnet", "prompt": "Rechne sauber."}})}
        with mock.patch.dict(os.environ, env):
            ns = {"__file__": os.path.join(REPO, "clau_spawn_mcp.py"), "__name__": "spawn_test"}
            exec(compile(quelltext, "clau_spawn_mcp.py", "exec"), ns)
        aufrufe = []
        ns["_clau"] = lambda *a, cwd=None: (aufrufe.append(a) or ("ok", False))
        ns["run"]("starten", {"auftrag": "Mach X", "preset": "entwickler"})
        ns["run"]("starten", {"auftrag": "Mach Y"})
        self.assertIn("## Deine Rolle\nRechne sauber.", aufrufe[0][aufrufe[0].index("-p") + 1])
        # Auch ohne ausdrückliche Wahl gilt das (einzige/erste) Preset samt Rollen-Prompt
        self.assertIn("## Deine Rolle\nRechne sauber.", aufrufe[1][aufrufe[1].index("-p") + 1])
        self.assertIn("Mach Y", aufrufe[1][aufrufe[1].index("-p") + 1])


if __name__ == "__main__":
    unittest.main()
