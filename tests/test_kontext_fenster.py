#!/usr/bin/env python3
"""Plugin-Sitzungen mit großem Modell-Kontext (z. B. Qwen4 Max, 1 M): Fenster aus der Modellliste, „[1m]“ am
Platzhalter-Modell, Compact-Grenze für Claude Code. Kein Netz. Aufruf: python3 tests/test_kontext_fenster.py"""
import json
import os
import shutil
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest import mock

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)
import clau_sitzungen as cs  # noqa: E402


class Fenster(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.mkdtemp(prefix="clau-ctx.")
        self.addCleanup(shutil.rmtree, self.t, ignore_errors=True)
        os.makedirs(os.path.join(self.t, "clau"))
        with open(os.path.join(self.t, "clau", "owl_models.json"), "w") as f:
            json.dump({"data": [{"numerical_id": 270, "context_window": 1000000}, {"numerical_id": 141, "context_window": 99328},
                                {"numerical_id": 279, "context_window": 131072}]}, f)
        p = mock.patch.dict(os.environ, {"XDG_CACHE_HOME": self.t}, clear=False)
        p.start()
        self.addCleanup(p.stop)
        q = mock.patch.object(cs.subprocess, "run", side_effect=OSError("kein backends.py"))
        q.start()
        self.addCleanup(q.stop)

    def test_fenster_aus_modellliste(self):
        self.assertEqual(cs.kontext_fenster("owl:270"), 1000000)
        self.assertEqual(cs.kontext_fenster("owl:141"), 99328)
        self.assertEqual(cs.kontext_fenster("270"), 1000000)
        self.assertEqual(cs.kontext_fenster("owl:999"), 0)
        self.assertEqual(cs.kontext_fenster("sonnet"), 0)             # Abo-Modelle: Claude Code kennt sie selbst

    def test_compact_fenster(self):
        self.assertEqual(cs.compact_fenster(1000000), 833000)
        self.assertEqual(cs.compact_fenster(99328), 100000)            # Untergrenze von Claude Code
        self.assertEqual(cs.compact_fenster(131072), 131072)               # höchstens das Fenster selbst
        self.assertEqual(cs.compact_fenster(0), 0)
        with mock.patch.dict(os.environ, {"CLAU_AUTO_COMPACT_PCT": "50"}):
            self.assertEqual(cs.compact_fenster(1000000), 533000)

    def test_befehl_und_umgebung(self):
        s = SimpleNamespace(d={"modell": "owl:270", "effort": "medium", "plugin": "kicad"})
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("CLAU_SITZUNGEN_CLAUDE", None)
            args = cs.claude_befehl(s, "/m.json", "/a.md")
            self.assertEqual(args[args.index("--model") + 1], "claude-sonnet-4-6[1m]")
            s.d["modell"] = "owl:141"
            args = cs.claude_befehl(s, "/m.json", "/a.md")
            self.assertEqual(args[args.index("--model") + 1], "claude-sonnet-4-6")     # kleines Fenster: ohne [1m]
            s.d["modell"] = "sonnet"
            self.assertEqual(cs.claude_befehl(s, "/m.json", "/a.md")[cs.claude_befehl(s, "/m.json", "/a.md").index("--model") + 1], "sonnet")
        env = cs.prozess_umgebung(12345, 1000000)
        self.assertEqual(env["CLAUDE_CODE_AUTO_COMPACT_WINDOW"], "833000")
        self.assertNotIn("CLAUDE_CODE_AUTO_COMPACT_WINDOW", {k: v for k, v in cs.prozess_umgebung(12345).items()
                                                              if k not in os.environ})
        self.assertEqual(cs.kontext_max("owl:270"), 700000)

    def test_proxy_schneidet_zusatz_ab(self):
        import owl_proxy
        self.assertEqual(owl_proxy.resolve_model("claude-sonnet-4-6[1m]"), owl_proxy.OWL_MODEL)


if __name__ == "__main__":
    unittest.main()
