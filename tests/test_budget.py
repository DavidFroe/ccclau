#!/usr/bin/env python3
"""Budget: Header an QuiteQue, 80-%-Hinweis, Sperre bei budget_exceeded, Aufstocken, Preset-Felder. Aufruf: python3 tests/test_budget.py"""
import json, os, shutil, subprocess, sys, tempfile, unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)
from budget import Budget  # noqa: E402


class T(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.mkdtemp(prefix="clau-bu.")
        self.addCleanup(shutil.rmtree, self.t, ignore_errors=True)
        self.f = os.path.join(self.t, "b.json")

    def env(self, **k):
        return dict({"OWL_BUDGET_TOKENS": "1000", "OWL_BUDGET_USD": "5", "OWL_BUDGET_ID": "clau-ab12cd34", "OWL_BUDGET_FILE": self.f,
                     "OWL_PRICE_IN": "1", "OWL_PRICE_OUT": "2"}, **k)

    def test_ohne_grenze_kein_budget(self):
        self.assertIsNone(Budget.aus_umgebung({}))
        self.assertIsNone(Budget.aus_umgebung({"OWL_BUDGET_TOKENS": "0", "OWL_BUDGET_USD": ""}))

    def test_kopfzeilen_wie_quiteque_sie_erwartet(self):
        b = Budget.aus_umgebung(self.env())
        self.assertEqual(b.kopfzeilen(), {"X-Budget-ID": "clau-ab12cd34", "X-Budget-USD": "5", "X-Budget-Tokens": "1000"})
        self.assertEqual(Budget.aus_umgebung(self.env(OWL_BUDGET_USD="")).kopfzeilen(), {"X-Budget-ID": "clau-ab12cd34", "X-Budget-Tokens": "1000"})
        self.assertEqual(Budget.aus_umgebung(self.env(OWL_BUDGET_ID="")).kopfzeilen(), {})

    def test_warnung_einmal_und_dollar_rechnung(self):
        b = Budget.aus_umgebung(self.env())
        b.zaehlen(500, 200)
        self.assertEqual((b.zustand(), b.warnung_faellig()), ("ok", False))
        b.zaehlen(100, 50)
        self.assertTrue(b.warnung_faellig()); self.assertFalse(b.warnung_faellig())
        self.assertAlmostEqual(b.usd, 600 * 1e-6 + 250 * 2e-6)

    def test_sperre_und_neustart_der_sitzung_behaelt_stand(self):
        b = Budget.aus_umgebung(self.env())
        b.zaehlen(10, 10); b.sperren()
        b2 = Budget.aus_umgebung(self.env())
        self.assertTrue(b2.gesperrt); self.assertEqual((b2.tokens, b2.zustand()), (20, "erschoepft"))

    def test_aufstocken_neue_id_frische_zaehler(self):
        b = Budget.aus_umgebung(self.env())
        b.zaehlen(900, 200); b.sperren()
        d = b.aufstocken(usd=5)
        self.assertEqual((d["id"], d["zustand"], d["tokens"], d["runde"]), ("clau-ab12cd34-1", "ok", 0, 1))
        self.assertEqual(b.kopfzeilen()["X-Budget-ID"], "clau-ab12cd34-1")
        self.assertEqual(b.kopfzeilen()["X-Budget-Tokens"], "1000")          # nicht genannt → bisherige Grenze, neu gerechnet
        b.aufstocken(tokens=5000)
        self.assertEqual(Budget.aus_umgebung(self.env()).id, "clau-ab12cd34-2")   # Fortsetzen der Sitzung behält die Runde
        self.assertEqual(Budget.aus_umgebung(self.env()).limit_tokens, 5000)

    def test_preset_felder(self):
        env = dict(os.environ, XDG_CONFIG_HOME=self.t, HOME=self.t, OWL_BASE_URL="http://127.0.0.1:9")
        r = lambda *a: subprocess.run([sys.executable, os.path.join(REPO, "rollen.py"), "preset-assistent", *a], env=env, capture_output=True, text=True)
        d = json.loads(r("name=b", "modell=sonnet", "budget_usd=2.5", "budget_tokens=50000").stdout)
        self.assertTrue(d["ok"], d); self.assertEqual((d["preset"]["budget_usd"], d["preset"]["budget_tokens"]), ("2.5", "50000"))
        self.assertFalse(json.loads(r("--aktion=aendern", "name=b", "budget_usd=viel").stdout)["ok"])

    def test_proxy_sendet_header_und_meldet_sperre(self):
        src = open(os.path.join(REPO, "owl_proxy.py"), encoding="utf-8").read()
        self.assertIn("h.update(BUDGET.kopfzeilen())", src)
        i = src.index('if "budget_exceeded" in body_text')
        self.assertIn("BUDGET.sperren()", src[i:i + 200]); self.assertIn("self._fail(400", src[i:i + 500])

    def test_clau_sh_optionen(self):
        sh = open(os.path.join(REPO, "clau.sh"), encoding="utf-8").read()
        for s in ("--budget-tokens)", "--budget-usd)", "--spawn-budget)", "CLAU_TMUX_BUDGET_TOKENS", "OWL_BUDGET_ID"):
            self.assertIn(s, sh)


if __name__ == "__main__":
    unittest.main()
