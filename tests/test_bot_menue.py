#!/usr/bin/env python3
"""Telegram-Bot-Menü (choose_bot_menu), Punkt 4 „Freischalten scharf schalten“.

Fehler: clau.sh läuft mit set -e; `tmux kill-session -t =clau-koppeln` (altes Fenster aufräumen) liefert 1,
wenn es kein altes Fenster gibt – das Menü beendete sich still, ohne „Wie lange scharf?“ zu fragen.
Lädt nur die Menü-Funktionen aus clau.sh; tmux und front_instanz.py sind Attrappen, alles im Wegwerf-Ordner.
Aufruf: python3 tests/test_bot_menue.py
"""
import os
import shutil
import subprocess
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FUNKTIONEN = ["_koppeln_scharf", "choose_bot_menu"]

FRONT = '''#!/usr/bin/env python3
import sys
a = sys.argv[1:]
if a[:1] == ["namen"]: print("bot")
elif a[:1] == ["status"]: print("   Bot @test · Token ✓")
elif a[:1] == ["koppeln"]: print("koppeln", a[1:])
'''
# tmux: kill-session schlägt fehl (kein altes Fenster), new-session wird protokolliert
TMUX = '''#!/bin/bash
case "$1" in
  kill-session) exit 1 ;;
  new-session) echo "$@" >> "$TMUX_LOG"; exit 0 ;;
esac
exit 0
'''


class BotMenue(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.mkdtemp(prefix="clau-botmenue.")
        self.addCleanup(shutil.rmtree, self.t, ignore_errors=True)
        b = os.path.join(self.t, "bin")
        os.makedirs(b)
        for name, text in (("tmux", TMUX),):
            with open(os.path.join(b, name), "w") as f:
                f.write(text)
            os.chmod(os.path.join(b, name), 0o755)
        with open(os.path.join(self.t, "front_instanz.py"), "w") as f:
            f.write(FRONT)
        self.log = os.path.join(self.t, "tmux.log")
        self.env = {"PATH": b + ":" + os.environ["PATH"], "HOME": self.t, "LANG": "C.UTF-8",
                    "CLAU_DIR": self.t, "REPO": REPO, "TMUX_LOG": self.log}

    def menue(self, eingabe):
        laden = "; ".join('source <(sed -n "/^%s() {.*}$/p;/^%s() {$/,/^}/p" "$REPO/clau.sh")' % (f, f)
                          for f in FUNKTIONEN)
        skript = ("set -euo pipefail; " + laden + "; _have() { command -v \"$1\" >/dev/null 2>&1; }; "
                  "ask_yes_no() { return 0; }; choose_bot_menu; echo MENUE_ENDE")
        return subprocess.run(["bash", "-c", skript], input=eingabe, env=self.env, capture_output=True,
                              text=True, timeout=30)

    def test_scharf_schalten_ohne_altes_fenster(self):
        r = self.menue("4\n\n0\n")          # 4, Enter = 24 Std., dann Zurück
        aus = r.stdout + r.stderr
        self.assertIn("Wie lange scharf?", aus, aus)
        self.assertIn("Scharf für 24 Std.", aus, aus)
        self.assertIn("MENUE_ENDE", aus, aus)       # das Menü lief bis zum Ende, kein stiller Abbruch unter set -e
        self.assertEqual(r.returncode, 0, aus)
        with open(self.log) as f:
            self.assertIn("koppeln --minuten 1440", f.read())


if __name__ == "__main__":
    unittest.main()
