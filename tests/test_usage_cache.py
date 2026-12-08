#!/usr/bin/env python3
"""Token-Verbrauch (clau.sh _usage_report): Cache-Anteil getrennt anzeigen.
Wegwerf-Ordner, kein Netz. Aufruf: python3 tests/test_usage_cache.py"""
import json
import os
import shutil
import subprocess
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def bericht(zeilen):
    t = tempfile.mkdtemp(prefix="clau-usage.")
    try:
        d = os.path.join(t, "clau", "usage")
        os.makedirs(d)
        with open(os.path.join(d, "s1.jsonl"), "w") as f:
            for z in zeilen:
                f.write(json.dumps(z) + "\n")
        skript = ('source <(sed -n "/^_usage_dir()/,/^# ── Telegram-Integration/p" %s/clau.sh); '
                  'CLAU_DIR=%s; _usage_report s1' % (REPO, REPO))
        env = dict(os.environ, XDG_DATA_HOME=t)
        r = subprocess.run(["bash", "-c", skript], capture_output=True, text=True, env=env, timeout=30)
        return r.stdout + r.stderr
    finally:
        shutil.rmtree(t, ignore_errors=True)


class UsageCache(unittest.TestCase):
    def test_cache_spalte(self):
        out = bericht([
            {"model": "281", "in": 10000, "out": 100, "cached": 0, "real": True, "action": True},
            {"model": "281", "in": 10000, "out": 200, "cached": 9000, "real": True, "action": False},
        ])
        self.assertIn("davon Cache", out)
        self.assertIn("9.000 (45%)", out)          # 9000 von 20000
        self.assertIn("Kontext 10.000 (Cache 9.000)", out)
        self.assertIn("davon Cache 9.000 (45%)", out)
        self.assertNotIn("nur über Anfragen", out)

    def test_backend_ohne_cache_angabe(self):
        out = bericht([{"model": "141", "in": 5000, "out": 50, "cached": None, "real": True, "action": True}])
        self.assertIn("–", out)
        self.assertNotIn("(Cache", out)

    def test_gemischt_mit_hinweis(self):
        out = bericht([
            {"model": "281", "in": 1000, "out": 1, "cached": None, "action": True},
            {"model": "281", "in": 1000, "out": 1, "cached": 500},
        ])
        self.assertIn("500 (50%)", out)            # nur die Anfrage mit Angabe zählt
        self.assertIn("nur über Anfragen", out)


if __name__ == "__main__":
    unittest.main()
