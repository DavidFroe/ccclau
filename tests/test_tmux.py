#!/usr/bin/env python3
"""Es gibt nur Sessions; tmux ist ein Merkmal (⧉). x<Nr> beendet die tmux-Sitzung, d<Nr>! beendet und löscht, d<Nr> lässt eine laufende in Ruhe.
Eigener tmux-Socket in einem Wegwerf-Ordner (TMUX_TMPDIR): die echten Sitzungen werden nie berührt.
Aufruf: python3 tests/test_tmux.py
"""
import os
import re
import shutil
import subprocess
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_namen import Basis, REPO  # noqa: E402


class Tmux(Basis):
    def setUp(self):
        super().setUp()
        os.remove(os.path.join(self.t, "bin", "tmux"))            # das echte tmux, aber auf eigenem Socket
        self.env["TMUX_TMPDIR"] = self.t + "/tmuxsock"
        self.env.pop("TMUX", None)
        os.makedirs(self.env["TMUX_TMPDIR"])
        self.addCleanup(self.aufraeumen)

    def tmux(self, *a):
        return subprocess.run(["tmux", *a], env=self.env, capture_output=True, text=True)

    def aufraeumen(self):
        pfad = self.tmux("display-message", "-p", "#{socket_path}").stdout.strip()
        if pfad.startswith(self.t):                                 # nur den eigenen Socket abräumen
            subprocess.run(["tmux", "-S", pfad, "kill-server"], capture_output=True)

    def lebt(self, name):
        return self.tmux("has-session", "-t", "=" + name).returncode == 0

    @staticmethod
    def liste(aus, nr=1):
        """Nur die Tabelle des Session-Browsers (ohne das Hauptmenü davor und danach)."""
        return aus.split("Sessions — Seite")[nr].split("Auswahl [Nr, n=weiter")[0]

    def session_in_tmux(self, name="katze"):
        """Neue Session mit Verlauf, dazu eine tmux-Sitzung unter dem Namen, den clau für sie erwartet."""
        self.clau(("n\n%s\nq\n" % name).encode())
        sid = next(iter(self.titel()))
        self.assertEqual(self.tmux("new-session", "-d", "-s", "clau-" + sid[:8], "sleep 600").returncode, 0)
        n = re.search(r"^\s*(\d+)\)\s+⧉\s+%s\b" % name, self.clau(b"m\n0\nq\n"), re.M).group(1)
        return sid, n

    def test_es_gibt_nur_sessions_keine_tmux_gruppe(self):
        self.tmux("new-session", "-d", "-s", "katze-x", "sleep 600")          # reine tmux-Sitzung: gehört nicht in die Liste
        sid, n = self.session_in_tmux()
        aus = self.clau(b"m\n0\nq\n")
        self.assertNotIn("tmux-Sitzungen", aus)
        self.assertNotIn("katze-x", aus)
        self.assertEqual(len(re.findall(r"^\s*\d+\)\s", self.liste(aus), re.M)), 1)
        self.assertRegex(aus, r"Dieses Verzeichnis")

    def test_nummern_bleiben_bei_laufender_tmux(self):
        sid, n = self.session_in_tmux()
        self.tmux("kill-session", "-t", "=clau-" + sid[:8])
        self.assertIn("%s)  katze" % n, self.clau(b"m\n0\nq\n"))          # gleiche Nummer ohne tmux

    def test_t_zeigt_nur_sessions_in_tmux(self):
        self.session_in_tmux("laeuft")
        self.clau(b"n\nnicht\nq\n")
        aus = self.liste(self.clau(b"m\nt\n0\nq\n"), nr=2)
        self.assertIn("laeuft", aus)
        self.assertNotIn("nicht", aus)

    def test_x_beendet_nur_die_tmux_sitzung(self):
        sid, n = self.session_in_tmux()
        aus = self.clau(("m\nx%s\n0\nq\n" % n).encode())
        self.assertIn("beendet, die Session bleibt gespeichert", aus)
        self.assertFalse(self.lebt("clau-" + sid[:8]))
        self.assertIn("katze", self.clau(b"m\n0\nq\n"))

    def test_d_laesst_laufende_sitzung_in_ruhe_und_nennt_beide_wege(self):
        sid, n = self.session_in_tmux()
        aus = self.clau(("m\nd%s\n0\nq\n" % n).encode())
        self.assertIn("nichts gelöscht", aus)
        self.assertIn("d%s!" % n, aus)
        self.assertIn("x%s" % n, aus)
        self.assertTrue(self.lebt("clau-" + sid[:8]))

    def test_d_mit_ausrufezeichen_beendet_und_loescht(self):
        sid, n = self.session_in_tmux()
        aus = self.clau(("m\nd%s!\n0\nq\n" % n).encode())
        self.assertIn("Gelöscht", aus)
        self.assertFalse(self.lebt("clau-" + sid[:8]))
        self.assertNotIn("katze", self.clau(b"m\n0\nq\n"))

    def test_x_ohne_tmux_und_falsche_nummer(self):
        self.clau(b"n\nohne\nq\n")
        aus = self.clau(b"m\nx1\nx99\n0\nq\n")
        self.assertIn("läuft nicht in tmux — nichts beendet", aus)
        self.assertIn("Ungültige Nummer", aus)


if __name__ == "__main__":
    unittest.main(verbosity=2)
