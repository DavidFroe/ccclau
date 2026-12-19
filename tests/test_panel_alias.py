#!/usr/bin/env python3
"""clau p / clau panel / clau --panel öffnen direkt das Panel. Eigenes HOME und eigener tmux-Server. Aufruf: python3 tests/test_panel_alias.py"""
import os
import shutil
import subprocess
import tempfile
import time
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CLAU = os.path.join(REPO, "clau.sh")


class Alias(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(prefix="pa.", dir="/tmp")
        self.addCleanup(shutil.rmtree, self.d, ignore_errors=True)
        os.makedirs(self.d + "/proj")
        self.env = {k: v for k, v in os.environ.items() if k not in ("TMUX", "TMUX_PANE")}
        self.env.update(HOME=self.d, TMUX_TMPDIR=self.d, XDG_CACHE_HOME=self.d + "/c", XDG_CONFIG_HOME=self.d + "/cfg", CLAU_PANEL_REMOTE="0")
        self.addCleanup(lambda: subprocess.run(["tmux", "kill-server"], env=self.env, capture_output=True))

    def panel_zeigt(self, *argumente):
        subprocess.run(["tmux", "new-session", "-d", "-x", "150", "-y", "30", "-c", self.d + "/proj", "bash %s %s" % (CLAU, " ".join(argumente))],
                       env=self.env, capture_output=True)
        text = ""
        for _ in range(50):
            time.sleep(0.2)
            text = subprocess.run(["tmux", "capture-pane", "-p", "-t", "0"], env=self.env, capture_output=True, text=True).stdout
            if "clau panel" in text:
                break
        subprocess.run(["tmux", "kill-server"], env=self.env, capture_output=True)
        return text

    def test_p_oeffnet_das_panel(self):
        self.assertIn("clau panel", self.panel_zeigt("p"))

    def test_panel_wort(self):
        self.assertIn("clau panel", self.panel_zeigt("panel"))

    def test_option_wie_bisher(self):
        self.assertIn("clau panel", self.panel_zeigt("--panel"))

    def test_hilfe_nennt_p(self):
        src = open(CLAU, encoding="utf-8").read()
        self.assertIn("clau p | clau --panel", src)

    def test_andere_woerter_bleiben_unveraendert(self):
        r = subprocess.run(["bash", CLAU, "--gibtesnicht"], cwd=self.d + "/proj", env=self.env, capture_output=True, text=True, timeout=60)
        self.assertIn("Unbekannte Option", r.stderr)


if __name__ == "__main__":
    unittest.main(verbosity=1)
