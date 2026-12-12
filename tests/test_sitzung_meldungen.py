#!/usr/bin/env python3
"""Meldungen des Sitzungsdienstes: Einstellungen (parallel/debug/statusmeldung), Stufen 0-3, Rolle in der Meldung,
Statusmeldung, Plan-Punkte. Kein Netz. Aufruf: python3 tests/test_sitzung_meldungen.py"""
import json
import os
import shutil
import sys
import tempfile
import time
import unittest
from types import SimpleNamespace
from unittest import mock

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)
import clau_sitzungen as cs  # noqa: E402
import rollen  # noqa: E402
import sitzung_melder as sm  # noqa: E402


class Einstellungen(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.mkdtemp(prefix="clau-mel.")
        self.addCleanup(shutil.rmtree, self.t, ignore_errors=True)
        p = mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": self.t}, clear=False)
        p.start()
        self.addCleanup(p.stop)
        for k in ("CLAU_SITZUNGEN_MAX", "CLAU_SITZUNG_DEBUG", "CLAU_SITZUNG_STATUS_MIN"):
            os.environ.pop(k, None)

    def test_standard(self):
        self.assertEqual((cs.max_sitzungen(), cs.debug_stufe(), cs.status_minuten()), (1, 3, 20))

    def test_aus_rollen_json(self):
        rollen.setzen("subagent", [("parallel", "3"), ("debug", "1")])
        rollen.setzen("nanobot", [("statusmeldung", "5")])
        self.assertEqual((cs.max_sitzungen(), cs.debug_stufe(), cs.status_minuten()), (3, 1, 5))
        rollen.setzen("nanobot", [("statusmeldung", "0")])
        self.assertEqual(cs.status_minuten(), 0)

    def test_umgebung_geht_vor(self):
        rollen.setzen("subagent", [("parallel", "3")])
        with mock.patch.dict(os.environ, {"CLAU_SITZUNGEN_MAX": "2", "CLAU_SITZUNG_DEBUG": "0"}):
            self.assertEqual((cs.max_sitzungen(), cs.debug_stufe()), (2, 0))

    def test_ungueltig(self):
        for rolle, feld, v in (("subagent", "debug", "4"), ("subagent", "parallel", "0"), ("subagent", "parallel", "x"),
                               ("nanobot", "statusmeldung", "-1")):
            with self.assertRaises(ValueError):
                rollen.setzen(rolle, [(feld, v)])
        with self.assertRaises(ValueError):
            rollen.setzen("agent", [("debug", "1")])


class Sammler(unittest.TestCase):
    def test_sammelt_zu_einer_nachricht(self):
        gesendet = []
        m = sm.Melder(senden=gesendet.append, sammel_s=0.3)
        m.melden("eins")
        m.melden("zwei")
        time.sleep(0.8)
        self.assertEqual(gesendet, ["eins\n\nzwei"])

    def test_ereignis_texte(self):
        a = {"type": "assistant", "message": {"content": [
            {"type": "thinking", "thinking": "hmm"}, {"type": "text", "text": "Ich rechne"},
            {"type": "tool_use", "name": "kicad_erc", "input": {"x": 1}}]}}
        self.assertEqual([x[:2] for x in sm.ereignis_texte(a)], [(0, "denken"), (1, "text"), (0, "werkzeug")])
        self.assertEqual(sm.ereignis_texte({"type": "result", "result": "Fertig!"})[0][:2], (3, "ende"))
        u = {"type": "user", "message": {"content": [{"type": "tool_result", "content": "ok"}]}}
        self.assertEqual(sm.ereignis_texte(u)[0][:2], (0, "ergebnis"))


class Dienst(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.mkdtemp(prefix="clau-mel2.")
        self.addCleanup(shutil.rmtree, self.t, ignore_errors=True)
        self.m = cs.Manager.__new__(cs.Manager)
        self.msgs = []
        self.m._melder = SimpleNamespace(melden=self.msgs.append)
        os.environ["CLAU_SITZUNGEN_DIR"] = self.t
        cs.SITZUNGEN_DIR = self.t
        self.s = cs.Sitzung({"id": "x", "plugin": "kicad", "titel": "Zaun", "zustand": "laeuft",
                             "projekt_ordner": self.t})
        plugin = {"rollen": [{"name": "entwickler", "titel": "Schaltungsentwickler", "taetigkeit": "konstruiert"}]}
        p = mock.patch.object(cs, "_plugin_eintrag", return_value=plugin)
        p.start()
        self.addCleanup(p.stop)

    def ereignisse(self, stufe):
        with mock.patch.object(cs, "debug_stufe", return_value=stufe):
            self.m._melde_ereignis(self.s, {"type": "assistant", "message": {"content": [
                {"type": "tool_use", "name": "pi_agent_starten", "input": {"preset": "entwickler", "auftrag": "x"}}]}})
            self.m._melde_ereignis(self.s, {"type": "assistant", "message": {"content": [{"type": "text", "text": "Zwischenstand"}]}})
            self.m._melde_ereignis(self.s, {"type": "result", "result": "Alles gebaut"})

    def test_stufen(self):
        self.ereignisse(0)
        self.assertEqual(len(self.msgs), 4)                      # Subagent-Start, Werkzeug, Text, Ende
        self.assertIn("Subagent gestartet", self.msgs[0])
        self.assertIn("Schaltungsentwickler konstruiert", self.msgs[2])
        self.msgs.clear(); self.s.rolle = None
        self.ereignisse(1)
        self.assertEqual(len(self.msgs), 3)                      # Subagent-Start, Text, Ende
        self.msgs.clear(); self.s.rolle = None
        self.ereignisse(3)
        self.assertEqual(len(self.msgs), 2)                      # Subagent-Start (immer), Ende
        self.assertIn("Subagent gestartet", self.msgs[0])
        self.assertIn("Alles gebaut", self.msgs[1])
        self.assertNotIn("Team", self.msgs[1])
        self.assertIn("meldung", [v["rolle"] for v in self.s.verlauf_lesen(10)])

    def test_plan_punkte_stufe2(self):
        pl = os.path.join(self.t, "PLAN.md")
        with open(pl, "w") as f:
            f.write("- [x] Konzept\n- [ ] Schaltplan\n")
        user = {"type": "user", "message": {"content": [{"type": "tool_result", "content": "ok"}]}}
        with mock.patch.object(cs, "debug_stufe", return_value=2):
            self.m._melde_ereignis(self.s, user)                  # Ausgangsstand merken
            self.assertEqual(self.msgs, [])
            time.sleep(0.05)
            with open(pl, "w") as f:
                f.write("- [x] Konzept\n- [x] Schaltplan\n")
            os.utime(pl, (time.time() + 5, time.time() + 5))
            self.m._melde_ereignis(self.s, user)
        self.assertEqual(len(self.msgs), 1)
        self.assertIn("Schaltplan", self.msgs[0])

    def test_status(self):
        self.s.arbeit_seit = time.monotonic() - 25 * 60
        self.s.letzte_meldung = self.s.arbeit_seit
        self.s.rolle = "entwickler"
        self.m.alle = lambda: [self.s]
        with mock.patch.object(cs, "status_minuten", return_value=20), mock.patch.object(self.s, "ist_live", return_value=True):
            self.m._status_pruefen()
            self.m._status_pruefen()                              # zweiter Aufruf: gerade gemeldet, nichts Neues
        self.assertEqual(len(self.msgs), 1)
        self.assertIn("seit 25 Min", self.msgs[0])
        self.assertIn("Bin noch dran", self.msgs[0])
        self.assertIn("konstruiert", self.msgs[0])
        with mock.patch.object(cs, "status_minuten", return_value=0):
            self.s.letzte_meldung = 0
            self.m._status_pruefen()
        self.assertEqual(len(self.msgs), 1)


if __name__ == "__main__":
    unittest.main()
