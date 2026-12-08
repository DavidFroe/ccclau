#!/usr/bin/env python3
"""QuiteQue-Adresse bei der Einrichtung: Tippfehler wie „11.o.0“ werden abgelehnt, nichts Ungeprüftes
gespeichert; eine schon gespeicherte ungültige Adresse löst beim Start die Abfrage erneut aus.
Wegwerf-HOME, Terminal über script(1). Aufruf: python3 tests/test_qq_adresse.py"""
import os
import shutil
import subprocess
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LADEN = 'source <(sed -e "s#\\${BASH_SOURCE\\[0\\]}#%s/clau.sh#g" -e "/^load_config\\$/,\\$d" %s/clau.sh) 2>/dev/null; set +e; ' % (REPO, REPO)


class Adresse(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.mkdtemp(prefix="clau-qq.")
        self.addCleanup(shutil.rmtree, self.t, ignore_errors=True)
        self.conf = os.path.join(self.t, "config", "clau", "clau.conf")
        self.env = dict(os.environ, HOME=self.t, XDG_CONFIG_HOME=os.path.join(self.t, "config"),
                        XDG_CACHE_HOME=os.path.join(self.t, "cache"))
        self.env.pop("OWL_BASE_URL", None)

    def pruefen(self, a):
        r = subprocess.run(["bash", "-c", LADEN + '_qq_adresse_pruefen "$1" || echo ABGELEHNT', "_", a],
                           capture_output=True, text=True, env=self.env, timeout=30)
        return r.stdout.strip()

    def test_pruefen(self):
        self.assertEqual(self.pruefen("11.o.0"), "ABGELEHNT")
        self.assertEqual(self.pruefen("11.0.0"), "ABGELEHNT")
        self.assertEqual(self.pruefen("10.0.0.300"), "ABGELEHNT")
        self.assertEqual(self.pruefen("a b"), "ABGELEHNT")
        self.assertEqual(self.pruefen("10.1.2.3"), "http://10.1.2.3:7077")
        self.assertEqual(self.pruefen("rechner:8000"), "http://rechner:8000")
        self.assertEqual(self.pruefen("https://qq.example.org/"), "https://qq.example.org")

    def dialog(self, eingabe, vorher=None):
        if vorher:
            os.makedirs(os.path.dirname(self.conf), exist_ok=True)
            with open(self.conf, "w") as f:
                f.write('OWL_BASE_URL="%s"\n' % vorher)
        befehl = LADEN + "_global_conf_laden; _global_snapshot 2>/dev/null; _endpoints_abfragen"
        skript = os.path.join(self.t, "lauf.sh")
        with open(skript, "w") as f:
            f.write(befehl)
        r = subprocess.run(["script", "-qec", "bash " + skript, "/dev/null"], input=eingabe, capture_output=True,
                           text=True, env=self.env, timeout=60)
        gespeichert = ""
        if os.path.exists(self.conf):
            with open(self.conf) as f:
                gespeichert = f.read()
        return r.stdout, gespeichert

    def test_tippfehler_wird_nicht_gespeichert(self):
        out, conf = self.dialog("11.o.0\n\n")
        self.assertIn("keine gültige Adresse", out)
        self.assertNotIn("11.o.0", conf)

    def test_nicht_erreichbar_nur_nach_ja(self):
        out, conf = self.dialog("127.0.0.1:9\n\n\n")                   # Rückfrage mit Enter = nein
        self.assertIn("Trotzdem speichern", out)
        self.assertNotIn("127.0.0.1:9", conf)
        out, conf = self.dialog("127.0.0.1:9\nj\n")
        self.assertIn('OWL_BASE_URL="http://127.0.0.1:9"', conf)

    def test_gespeicherter_tippfehler_fragt_neu(self):
        out, _ = self.dialog("\n", vorher="http://11.o.0:7077")
        self.assertIn("ist ungültig", out)
        self.assertIn("Adresse", out)


if __name__ == "__main__":
    unittest.main()
