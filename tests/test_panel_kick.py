#!/usr/bin/env python3
"""Panel: x<Nr> beendet eine tmux-Sitzung (_panel_kick). Eigener tmux-Server über TMUX_TMPDIR – nie der echte.
Aufruf: python3 tests/test_panel_kick.py"""
import json
import os
import re
import shlex
import shutil
import subprocess
import tempfile
import time
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = open(os.path.join(REPO, "clau.sh"), encoding="utf-8").read()
FUNK = re.search(r"^_panel_kick\(\) \{\n.*?^\}\n", SRC, re.S | re.M).group(0)


class T(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.mkdtemp(prefix="kick.", dir="/tmp")
        self.addCleanup(shutil.rmtree, self.t, ignore_errors=True)
        self.env = {"PATH": os.environ["PATH"], "HOME": self.t, "TMUX_TMPDIR": self.t}
        self.addCleanup(lambda: subprocess.run(["tmux", "kill-server"], env=self.env, capture_output=True))
        open(self.t + "/f.sh", "w").write(FUNK)

    def tmux(self, *a):
        return subprocess.run(["tmux", *a], env=self.env, capture_output=True, text=True)

    def lebt(self, name):
        return self.tmux("has-session", "-t", "=" + name).returncode == 0

    def kick(self, name, in_sitzung=None):
        """_panel_kick <name>, optional aus einer tmux-Sitzung heraus (dann kennt es $TMUX wie das echte Panel)."""
        aus = self.t + "/aus.txt"
        if os.path.exists(aus):
            os.unlink(aus)
        cmd = "source %s/f.sh; _panel_kick %s > %s 2>&1" % (self.t, shlex.quote(name), aus)
        if in_sitzung:
            self.tmux("new-session", "-d", "-s", in_sitzung, "bash -c %s; sleep 30" % shlex.quote(cmd))
            for _ in range(50):
                if os.path.exists(aus) and open(aus).read().strip():
                    break
                time.sleep(0.1)
        else:
            subprocess.run(["bash", "-c", cmd], env=self.env, timeout=20)
        return open(aus).read().strip() if os.path.exists(aus) else ""

    def test_beendet_genau_die_gewaehlte(self):
        for n in ("clau-aaaa1111", "clau-bbbb2222"):
            self.tmux("new-session", "-d", "-s", n, "sleep 300")
        self.assertIn("✓ beendet: clau-aaaa1111", self.kick("clau-aaaa1111"))
        self.assertFalse(self.lebt("clau-aaaa1111"))
        self.assertTrue(self.lebt("clau-bbbb2222"))

    def test_nur_clau_sitzungen(self):
        self.tmux("new-session", "-d", "-s", "fremd", "sleep 300")
        self.assertIn("keine clau-Sitzung", self.kick("fremd"))
        self.assertIn("keine clau-Sitzung", self.kick("clau-x; rm -rf"))
        self.assertIn("keine clau-Sitzung", self.kick(""))
        self.assertTrue(self.lebt("fremd"))

    def test_nie_die_eigene_sitzung(self):
        self.tmux("new-session", "-d", "-s", "clau-fremd9", "sleep 300")
        antwort = self.kick("clau-panel1", in_sitzung="clau-panel1")
        self.assertIn("in der dieses Panel läuft", antwort)
        self.assertTrue(self.lebt("clau-panel1"))
        antwort = self.kick("clau-fremd9", in_sitzung="clau-panel2")           # eine andere aus dem Panel heraus: erlaubt
        self.assertIn("✓ beendet", antwort)
        self.assertFalse(self.lebt("clau-fremd9"))

    def test_unbekannte_sitzung_meldet_fehler(self):
        self.assertIn("konnte clau-gibtesnicht nicht beenden", self.kick("clau-gibtesnicht"))

    def test_verdrahtung_und_texte(self):
        panel = SRC[SRC.index("choose_panel() {"):SRC.index("_spawn_list() {")]
        self.assertIn("x|X) local _n=", panel)
        self.assertIn('_panel_kick_gruppe "$_kn"', panel)
        self.assertNotIn("beenden? [j/N]", panel)                     # David: direkt beenden, keine Rückfrage
        self.assertIn("$(t clau.panel.kick)", panel)
        for lang in ("de", "en", "es", "ja"):
            self.assertIn("clau.panel.kick", json.load(open("%s/locales/%s.json" % (REPO, lang))))
            self.assertIn("clau.panel.kick", open("%s/locales/%s.sh" % (REPO, lang), encoding="utf-8").read())


if __name__ == "__main__":
    unittest.main(verbosity=1)
