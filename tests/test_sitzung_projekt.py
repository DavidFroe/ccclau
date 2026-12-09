#!/usr/bin/env python3
"""sitzung_starten projekt=<name>: Projektordner wird Arbeitsordner (cwd) der Sitzung, PROJEKT.md kommt in den
Auftrag, Tagebuch nur als Hinweis. Pfadsicherheit. Wegwerf-Ordner, kein Claude, kein Netz.
Aufruf: python3 tests/test_sitzung_projekt.py"""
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
import clau_sitzungen as cs  # noqa: E402


class Projekt(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.mkdtemp(prefix="clau-prj.")
        self.addCleanup(shutil.rmtree, self.t, ignore_errors=True)
        pl = os.path.join(self.t, "plugins", "testpl")
        os.makedirs(pl)
        open(os.path.join(pl, "t.py"), "w").close()
        with open(os.path.join(pl, "plugin.json"), "w") as f:
            json.dump({"name": "testpl", "titel": "T", "schalter": "CLAU_TESTPL", "mcp": "t.py",
                       "konfig": ["CLAU_TESTPL_DIR"],
                       "einrichtung": [{"key": "CLAU_TESTPL_DIR", "frage": "Ordner", "art": "text", "standard": ""}],
                       "agent": {"harness": "claude", "arbeitsordner": "CLAU_TESTPL_DIR"}}, f)
        self.wurzel = os.path.join(self.t, "projekte")
        os.makedirs(os.path.join(self.wurzel, "kipp"))
        os.makedirs(os.path.join(self.t, "aussen"))
        os.symlink(os.path.join(self.t, "aussen"), os.path.join(self.wurzel, "raus"))
        open(os.path.join(self.wurzel, "datei"), "w").close()
        env = mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": self.t}, clear=False)
        env.start()
        self.addCleanup(env.stop)
        for ziel, wert in (("PLUGINS_USER", os.path.join(self.t, "plugins")), ("PLUGINS", os.path.join(self.t, "leer"))):
            q = mock.patch.object(plugins, ziel, wert)
            q.start()
            self.addCleanup(q.stop)
        plugins._conf_schreiben("testpl", {"CLAU_TESTPL_DIR": self.wurzel})

    def test_ordner_aufloesen_und_pfadsicherheit(self):
        pfad, fe = cs.projektordner_fuer("testpl", "kipp")
        self.assertIsNone(fe)
        self.assertEqual(pfad, os.path.realpath(os.path.join(self.wurzel, "kipp")))
        for schlecht in ("../aussen", "..", ".", "a/b", "raus", "datei", "gibtsnicht", "", "/etc", "x\ny"):
            self.assertIsNotNone(cs.projektordner_fuer("testpl", schlecht)[1], schlecht)
        self.assertIsNotNone(cs.projektordner_fuer("unbekannt", "kipp")[1])

    def test_auftrag_enthaelt_projektnotiz(self):
        pfad = os.path.join(self.wurzel, "kipp")
        with mock.patch.object(cs, "SITZUNGEN_DIR", self.t), mock.patch.object(cs, "sub_presets", return_value=[]), \
                mock.patch.object(cs, "plugin_einstellung", return_value=""):
            with open(cs.agent_md_pfad_bauen("testpl", "s1", pfad), encoding="utf-8") as f:
                ohne = f.read()
            self.assertIn("Projekt: kipp", ohne)
            self.assertIn("gibt es noch nicht", ohne)
            with open(os.path.join(pfad, "PROJEKT.md"), "w", encoding="utf-8") as f:
                f.write("Zweck: zwei LEDs blinken. Entscheidung: BC547C.")
            with open(os.path.join(pfad, "TAGEBUCH.md"), "w", encoding="utf-8") as f:
                f.write("## 2026-12-09 geheimer Verlauf\n")
            with open(cs.agent_md_pfad_bauen("testpl", "s1", pfad), encoding="utf-8") as f:
                mit = f.read()
            self.assertIn("BC547C", mit)
            self.assertNotIn("geheimer Verlauf", mit)             # Tagebuch nur bei Bedarf
            with open(cs.agent_md_pfad_bauen("testpl", "s1"), encoding="utf-8") as f:
                self.assertNotIn("Projekt:", f.read())            # ohne Projekt wie bisher

    def test_start_verwendet_projektordner_als_cwd(self):
        m = cs.Manager()
        gesehen = {}

        class Prozess:
            stdin = stdout = stderr = None
            def poll(self): return None

        def popen(args, cwd=None, **k):
            gesehen["cwd"] = cwd
            return Prozess()

        with mock.patch.object(cs, "SITZUNGEN_DIR", self.t), mock.patch.object(cs, "sub_presets", return_value=[]), \
                mock.patch.object(cs, "plugin_einstellung", return_value=""), mock.patch.object(cs, "git_init_fuer"), \
                mock.patch.object(cs, "gitea_repo_fuer", return_value=None), mock.patch.object(cs, "direkt", return_value=True), \
                mock.patch.object(cs.subprocess, "Popen", side_effect=popen), \
                mock.patch.object(cs.threading, "Thread"):
            s, fe = m.starten("testpl", "T", projekt="kipp")
            self.assertIsNone(fe, fe)
            self.assertEqual(gesehen["cwd"], os.path.realpath(os.path.join(self.wurzel, "kipp")))
            self.assertEqual(s.d["projekt"], "kipp")
            s2, fe2 = m.starten("testpl", "T", projekt="../aussen")
            self.assertIsNone(s2)
            self.assertIn("ungültig", fe2)
            gesehen.clear()
            m.sitzungen.clear()
            s3, fe3 = m.starten("testpl", "T")
            self.assertTrue(gesehen["cwd"].endswith(os.path.join(s3.sid, "arbeit")))   # ohne Projekt wie bisher


if __name__ == "__main__":
    unittest.main()
