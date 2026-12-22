#!/usr/bin/env python3
"""Leerlauf-Limit im Proxy: vor dem ersten Token gilt das lange Prefill-Limit, danach das knappe. Aufruf: python3 tests/test_stream_leerlauf.py"""
import os, re, sys, unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = open(os.path.join(REPO, "owl_proxy.py"), encoding="utf-8").read()


class Leerlauf(unittest.TestCase):
    def test_prefill_limit_vorhanden_und_standard_1200(self):
        self.assertRegex(SRC, r'OWL_STREAM_IDLE_PREFILL", "1200"')

    def test_erste_zeile_setzt_langes_limit(self):
        self.assertIn("max(STREAM_IDLE, STREAM_IDLE_PREFILL)", SRC.split("erste Zeile vom Backend nach")[1][:400])

    def test_erstes_token_schaltet_auf_knapp(self):
        i = SRC.index("tr.idle_knapp = True")
        self.assertIn("_set_read_timeout(self._owl_resp_aktuell, STREAM_IDLE)", SRC[i:i + 250])

    def test_ende_ohne_antwort_wird_geloggt(self):
        i = SRC.index("Stream endete ohne Antwort (model=")
        for teil in ("nach {time.monotonic()-t0", "Zeilen", "Pings", "gedacht=", "messung(tr)", "Leerlauf-Limit"):
            self.assertIn(teil, SRC[i:i + 700])

    def test_leerer_stream_ohne_ende_wird_wiederholt(self):
        # Backend schliesst sauber, aber ohne Inhalt/finish (12:09-Fall, Modell 144): zaehlt als Abbruch, solange Wiederholungen uebrig sind
        i = SRC.index("Stream leer und ohne Ende")
        vor = SRC[i - 700:i]
        for teil in ("tr.err_retries_left > 0", "not tr.fin_seen", "not tr.text_started", "not tr.tool_buffers", "not tr.thinking_started"):
            self.assertIn(teil, vor)
        self.assertIn("tr.err_pending = True", SRC[i:i + 250])
        # ... und vor dem Abbruch-Zweig, der die Wiederholung ausfuehrt
        self.assertLess(i, SRC.index("Stream-Abbruch (model={tr.target}) -- Wiederholung in"))

    def test_modul_laedt_und_wert_aus_umgebung(self):
        import subprocess
        r = subprocess.run([sys.executable, "-c", "import owl_proxy as p;print(p.STREAM_IDLE,p.STREAM_IDLE_PREFILL)"], cwd=REPO,
                           env=dict(os.environ, OWL_STREAM_IDLE_PREFILL="77", OWL_STREAM_IDLE="9"), capture_output=True, text=True)
        self.assertEqual(r.stdout.split()[-2:], ["9", "77"], r.stderr[-300:])


if __name__ == "__main__":
    unittest.main()
