#!/usr/bin/env python3
"""Modelle je Plugin (Sitzungsdienst): SITZUNG_MODELL, SUB_HARNESS=pi, SUB_MODELL, SUB_MODELL_GROSS;
Nutzer/Adresse aus clau.conf; pi-Dienst mit großem Modell. Wegwerf-HOME, kein Netz, kein echtes pi.
Aufruf: python3 tests/test_plugin_modelle.py
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)


class PluginModelle(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.mkdtemp(prefix="clau-plmod.")
        self.addCleanup(shutil.rmtree, self.t, ignore_errors=True)
        os.makedirs(os.path.join(self.t, "clau"))
        with open(os.path.join(self.t, "clau", "clau.conf"), "w") as f:
            f.write('OWL_BASE_URL="http://qq.beispiel:1"\nCLAU_QQ_USER="toni"\n')
        self.env = mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": self.t}, clear=False)
        self.env.start()
        self.addCleanup(self.env.stop)
        for k in ("OWL_BASE_URL", "CLAU_QQ_USER", "CLAU_SITZUNGEN_MODELL"):
            os.environ.pop(k, None)
        import clau_sitzungen
        self.cs = clau_sitzungen
        self.werte = {}
        p = mock.patch.object(self.cs, "plugin_einstellung", side_effect=lambda pl, k: self.werte.get(k, ""))
        p.start()
        self.addCleanup(p.stop)

    def test_global_aus_clau_conf(self):
        self.assertEqual(self.cs._global("CLAU_QQ_USER", "ccclau"), "toni")
        self.assertEqual(self.cs._global("OWL_BASE_URL"), "http://qq.beispiel:1")
        os.environ["CLAU_QQ_USER"] = "anna"                                  # Umgebung geht vor
        self.assertEqual(self.cs._global("CLAU_QQ_USER"), "anna")

    def test_ohne_pi_kein_server(self):
        self.assertIsNone(self.cs.pi_sub_server("kicad"))
        self.werte = {"SUB_HARNESS": "pi"}                                    # ohne Modell auch nicht
        self.assertIsNone(self.cs.pi_sub_server("kicad"))

    def test_pi_server_mit_nutzer_und_gross(self):
        self.werte = {"SUB_HARNESS": "pi", "SUB_MODELL": "owl:278", "SUB_MODELL_GROSS": "owl:270"}
        eintrag = {"type": "stdio", "command": "python3", "args": ["pi_sub_mcp.py"], "env": {}}
        aufrufe = []

        def lauf(cmd, **k):
            aufrufe.append((cmd, k["env"]))
            return subprocess.CompletedProcess(cmd, 0, "Hinweis\n" + json.dumps(eintrag) + "\n", "")
        with mock.patch.object(self.cs.subprocess, "run", side_effect=lauf):
            self.assertEqual(self.cs.pi_sub_server("kicad"), eintrag)
        cmd, env = aufrufe[0]
        self.assertEqual(cmd[-3:], ["--pi-sub-json", "owl:278", "owl:270"])
        self.assertEqual(env["CLAU_QQ_USER"], "toni")                       # Abrechnung unter toni

    def test_anleitung_nennt_unteragenten(self):
        self.werte = {"SUB_HARNESS": "pi", "SUB_MODELL": "owl:278", "SUB_MODELL_GROSS": "owl:270"}
        with mock.patch.object(self.cs, "SITZUNGEN_DIR", self.t), \
                mock.patch.object(self.cs, "_plugin_eintrag", return_value=None):
            pfad = self.cs.agent_md_pfad_bauen("kicad", "s1")
        with open(pfad, encoding="utf-8") as f:
            text = f.read()
        self.assertIn("pi_agent_starten", text)
        self.assertIn("owl:278", text)
        self.assertIn("gross: true", text)

    def test_quelle_sitzungsmodell(self):
        with open(self.cs.__file__, encoding="utf-8") as f:
            q = f.read()
        self.assertIn('modell or plugin_einstellung(plugin, "SITZUNG_MODELL") or standard_modell()', q)
        self.assertIn('_global("CLAU_QQ_USER", "ccclau")', q)


class Presets(unittest.TestCase):
    """Plugin wählt Presets aus der globalen Liste: pi → pi_sub (CLAU_PI_SUB_PRESETS), claude → clau_spawn."""

    def setUp(self):
        self.t = tempfile.mkdtemp(prefix="clau-preset.")
        self.addCleanup(shutil.rmtree, self.t, ignore_errors=True)
        p = mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": self.t, "CLAU_QQ_USER": "toni"})
        p.start()
        self.addCleanup(p.stop)
        import rollen
        rollen.preset_setzen("pi-auto", [("harness", "pi"), ("modell", "owl:279")])
        rollen.preset_setzen("pi-flash", [("harness", "pi"), ("modell", "owl:278")])
        rollen.preset_setzen("cc-141", [("harness", "claude"), ("modell", "owl:141"), ("effort", "low")])
        import clau_sitzungen
        self.cs = clau_sitzungen
        q = mock.patch.object(self.cs, "plugin_einstellung",
                              side_effect=lambda pl, k: "pi-auto, cc-141, gibtsnicht" if k == "SUB_PRESETS" else "")
        q.start()
        self.addCleanup(q.stop)

    def test_auswahl(self):
        self.assertEqual([p["name"] for p in self.cs.sub_presets("kicad")], ["pi-auto", "cc-141"])

    def test_pi_bekommt_nur_erlaubte(self):
        aufrufe = []

        def lauf(cmd, **k):
            aufrufe.append((cmd, k["env"]))
            return subprocess.CompletedProcess(cmd, 0, '{"type": "stdio"}\n', "")
        with mock.patch.object(self.cs.subprocess, "run", side_effect=lauf):
            self.assertEqual(self.cs.pi_sub_server("kicad"), {"type": "stdio"})
        cmd, env = aufrufe[0]
        self.assertEqual(cmd[-2:], ["owl:279", ""])
        self.assertEqual(env["CLAU_PI_SUB_PRESETS"], "pi-auto=owl:279")          # pi-flash nicht erlaubt

    def test_spawn_mit_presets(self):
        s = self.cs.spawn_server("kicad")
        self.assertEqual(json.loads(s["env"]["CLAU_SPAWN_PRESETS_JSON"]), {"cc-141": {"harness": "claude", "modell": "owl:141", "effort": "low"},
                          "pi-auto": {"harness": "pi", "modell": "owl:279"}})     # spawn bekommt alle Presets (pi + claude)
        self.assertEqual(s["env"]["CLAU_QQ_USER"], "toni")

    def test_anleitung(self):
        with mock.patch.object(self.cs, "SITZUNGEN_DIR", self.t), \
                mock.patch.object(self.cs, "_plugin_eintrag", return_value=None):
            with open(self.cs.agent_md_pfad_bauen("kicad", "s1"), encoding="utf-8") as f:
                text = f.read()
        self.assertIn("pi-auto: pi + owl:279", text)
        self.assertIn("cc-141: claude + owl:141", text)
        self.assertNotIn("pi-flash", text)


class SpawnPresets(unittest.TestCase):
    def test_starten_nimmt_preset_modell(self):
        env = dict(os.environ, CLAU_SPAWN_PRESETS_JSON=json.dumps({"cc-141": {"modell": "owl:141", "effort": "low"}}))
        code = ("import sys, json; sys.argv=['x']; sys.stdin=open('/dev/null'); import runpy; "
                "g=runpy.run_path(%r); aufrufe=[]; g['run'].__globals__['_clau']=lambda *a, **k: (aufrufe.append(a) or ('ok', False)); "
                "print(json.dumps([g['run']('starten', {'auftrag': 'x', 'modell': 'opus'}), aufrufe, "
                "g['run']('starten', {'preset': 'nix'})]))" % os.path.join(REPO, "clau_spawn_mcp.py"))
        out = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True, timeout=30)
        erg, aufrufe, falsch = json.loads(out.stdout.strip().splitlines()[-1])
        self.assertIn("owl:141", aufrufe[0])                                   # opus wird überstimmt
        self.assertIn("low", aufrufe[0])
        self.assertTrue(falsch[1])


class EinrichtungsSchluessel(unittest.TestCase):
    """plugin_einstellung findet CLAU_<PLUGIN>_SITZUNG_MODELL usw. über die Endung (echtes plugins-Modul)."""

    def test_endung(self):
        import clau_sitzungen as cs
        defs = [{"key": "CLAU_KICAD_SUB_MODELL_GROSS", "standard": "owl:270"},
                {"key": "CLAU_KICAD_SUB_MODELL", "standard": "owl:278"},
                {"key": "CLAU_KICAD_SITZUNG_MODELL", "standard": ""}]
        import plugins
        with mock.patch.object(plugins, "_einrichtung_defs", return_value=defs), \
                mock.patch.object(plugins, "_conf_laden", return_value={"CLAU_KICAD_SITZUNG_MODELL": "owl:270"}):
            self.assertEqual(cs.plugin_einstellung("kicad", "SUB_MODELL"), "owl:278")
            self.assertEqual(cs.plugin_einstellung("kicad", "SUB_MODELL_GROSS"), "owl:270")
            self.assertEqual(cs.plugin_einstellung("kicad", "SITZUNG_MODELL"), "owl:270")
            self.assertEqual(cs.plugin_einstellung("kicad", "SUB_HARNESS"), "")


class PiSubGross(unittest.TestCase):
    def antworten(self, env):
        p = subprocess.Popen([sys.executable, os.path.join(REPO, "pi_sub_mcp.py")], stdin=subprocess.PIPE,
                             stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
                             env=dict(os.environ, CLAU_PI_BIN="/bin/false", **env))
        out, _ = p.communicate(json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/list"}) + "\n", timeout=30)
        return json.loads(out.splitlines()[0])["result"]["tools"]

    def test_gross_nur_wenn_eingestellt(self):
        props = self.antworten({"CLAU_PI_SUB_MODEL": "x/278", "CLAU_PI_SUB_LABEL": "owl:278"})[0]["inputSchema"]["properties"]
        self.assertNotIn("gross", props)
        props = self.antworten({"CLAU_PI_SUB_MODEL": "x/278", "CLAU_PI_SUB_LABEL": "owl:278",
                                "CLAU_PI_SUB_GROSS_MODEL": "x/270", "CLAU_PI_SUB_GROSS_LABEL": "owl:270"}
                               )[0]["inputSchema"]["properties"]
        self.assertIn("gross", props)
        self.assertIn("owl:270", props["gross"]["description"])

    def test_pi_presets(self):
        env = {"CLAU_PI_SUB_MODEL": "", "CLAU_PI_SUB_PRESETS_JSON":
               json.dumps({"pi-auto": {"model": "owl/279", "label": "owl:279"}, "pi-flash": {"model": "owl/278", "label": "owl:278"}})}
        props = self.antworten(env)[0]["inputSchema"]["properties"]
        self.assertEqual(props["preset"]["enum"], ["pi-auto", "pi-flash"])
        with mock.patch.dict(os.environ, env):
            import importlib
            import pi_sub_mcp
            importlib.reload(pi_sub_mcp)
            self.assertEqual(pi_sub_mcp.Job("p1", "a", False).modell, "owl/279")      # erstes = Standard
            self.assertEqual(pi_sub_mcp.Job("p2", "a", False, preset="pi-flash").modell, "owl/278")
            self.assertTrue(pi_sub_mcp.starten({"auftrag": "x", "preset": "gibtsnicht"})[1])

    def test_auftrag_nimmt_grosses_modell(self):
        env = {"CLAU_PI_SUB_MODEL": "x/278", "CLAU_PI_SUB_GROSS_MODEL": "x/270", "CLAU_PI_SUB_GROSS_LABEL": "owl:270"}
        with mock.patch.dict(os.environ, env):
            import importlib
            import pi_sub_mcp
            importlib.reload(pi_sub_mcp)
            self.assertEqual(pi_sub_mcp.Job("p1", "a", False, True).modell, "x/270")
            self.assertEqual(pi_sub_mcp.Job("p2", "a", False).modell, "x/278")
            self.assertEqual(pi_sub_mcp.Job("p3", "a", False, True).info()["modell"], "owl:270")


if __name__ == "__main__":
    unittest.main()
