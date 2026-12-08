#!/usr/bin/env python3
"""Nachtrabatt-Hinweis im Modellmenü (clau.sh _rabatt_*): 15–01 Uhr deutsche Zeit, Liste je Modell-ID.
Aufruf: python3 tests/test_rabatt.py"""
import os
import subprocess
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def hinweis(stunde, mid, liste=None):
    skript = ('source <(sed -n "/^_rabatt_prozent()/,/^model_from_number()/p" %s/clau.sh | head -n -1); '
              'date(){ echo %s; }; _rabatt_hinweis %s' % (REPO, stunde, mid))
    env = dict(os.environ)
    env.pop("CLAU_QWEN_RABATT", None)
    if liste is not None:
        env["CLAU_QWEN_RABATT"] = liste
    return subprocess.run(["bash", "-c", skript], capture_output=True, text=True, env=env, timeout=30).stdout.strip()


class Rabatt(unittest.TestCase):
    def test_zeiten(self):
        self.assertEqual(hinweis("14", "279"), "−40% ab 15 Uhr")
        self.assertEqual(hinweis("15", "279"), "−40% JETZT (Nacht 15–01)")
        self.assertEqual(hinweis("00", "278"), "−50% JETZT (Nacht 15–01)")
        self.assertEqual(hinweis("01", "278"), "−50% ab 15 Uhr")

    def test_ohne_rabatt_und_eigene_liste(self):
        self.assertEqual(hinweis("20", "270"), "")
        self.assertEqual(hinweis("20", "270", "270:25"), "−25% JETZT (Nacht 15–01)")

    def test_279_in_favoriten(self):
        with open(os.path.join(REPO, "clau.sh"), encoding="utf-8") as f:
            self.assertIn('CLAU_MODEL_FAVS_STANDARD="270 274 277 278 279 281 ', f.read())


if __name__ == "__main__":
    unittest.main()
