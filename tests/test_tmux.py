#!/usr/bin/env python3
"""x<Nr> beendet die tmux-Sitzung, d<Nr>! beendet und löscht, d<Nr> lässt eine laufende Sitzung in Ruhe.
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

    def nummer(self, text):
        return re.search(r"^\s*(\d+)\)\s+⧉\s+katze-x\b", text, re.M).group(1)

    def setUpTmux(self):
        self.assertEqual(self.tmux("new-session", "-d", "-s", "katze-x", "sleep 600").returncode, 0)
        self.assertTrue(self.lebt("katze-x"))
        return self.nummer(self.clau(b"m\n0\nq\n"))

    def test_x_beendet_nur_die_sitzung(self):
        n = self.setUpTmux()
        aus = self.clau(("m\nx%s\n0\nq\n" % n).encode())
        self.assertIn("tmux-Sitzung katze-x beendet (reine tmux-Sitzung", aus)
        self.assertNotIn("bleibt gespeichert", aus)
        self.assertFalse(self.lebt("katze-x"))

    def test_d_ohne_ausrufezeichen_laesst_sie_laufen_und_nennt_x(self):
        n = self.setUpTmux()
        aus = self.clau(("m\nd%s\n0\nq\n" % n).encode())
        self.assertIn("nichts gelöscht", aus)
        self.assertIn("d%s!" % n, aus)
        self.assertIn("x%s" % n, aus)
        self.assertTrue(self.lebt("katze-x"))

    def test_d_mit_ausrufezeichen_beendet_und_loescht(self):
        n = self.setUpTmux()
        aus = self.clau(("m\nd%s!\n0\nq\n" % n).encode())
        self.assertIn("Gelöscht", aus)
        self.assertFalse(self.lebt("katze-x"))

    def test_x_bei_claude_session_behaelt_verlauf(self):
        self.clau(b"n\nmitverlauf\nq\n")
        sid = next(iter(self.titel()))
        self.assertEqual(self.tmux("new-session", "-d", "-s", "clau-" + sid[:8], "sleep 600").returncode, 0)
        aus = self.clau(b"m\n0\nq\n")
        n = re.search(r"^\s*(\d+)\)\s+⧉\s+mitverlauf", aus, re.M).group(1)
        aus = self.clau(("m\nx%s\n0\nq\n" % n).encode())
        self.assertIn("die Session bleibt gespeichert", aus)
        self.assertFalse(self.lebt("clau-" + sid[:8]))
        self.assertIn("mitverlauf", self.clau(b"m\n0\nq\n"))        # steht weiter in der Liste

    def test_x_ohne_tmux_und_falsche_nummer(self):
        self.clau(b"n\nohne\nq\n")
        aus = self.clau(b"m\nx1\nx99\n0\nq\n")
        self.assertIn("läuft nicht in tmux — nichts beendet", aus)
        self.assertIn("Ungültige Nummer", aus)


if __name__ == "__main__":
    unittest.main(verbosity=2)
