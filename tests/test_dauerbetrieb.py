#!/usr/bin/env python3
"""Dauerbetrieb: linger und Autostart des Bots. Wegwerf-HOME, loginctl und systemctl sind Attrappen.
Aufruf: python3 tests/test_dauerbetrieb.py"""
import contextlib
import io
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)
import dauerbetrieb as d  # noqa: E402


class DauerbetriebTest(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.t, ignore_errors=True)
        os.makedirs(self.t + "/bin")
        self.programm("loginctl", 'case "$1" in show-user) [ -f "$HOME/linger" ] && echo yes || echo no ;; '
                                  'enable-linger) [ -f "$HOME/gesperrt" ] && exit 1; touch "$HOME/linger" ;; esac')
        self.programm("systemctl", ":")
        env = {"HOME": self.t, "XDG_CONFIG_HOME": self.t + "/cfg", "PATH": self.t + "/bin:" + os.environ["PATH"],
               "CLAU_DAUERBETRIEB": "1"}
        patcher = mock.patch.dict(os.environ, env)
        patcher.start()
        self.addCleanup(patcher.stop)

    def programm(self, name, tu):
        pfad = os.path.join(self.t, "bin", name)
        with open(pfad, "w") as f:
            f.write('#!/bin/sh\necho "%s $*" >> "$HOME/aufrufe"\n%s\nexit 0\n' % (name, tu))
        os.chmod(pfad, 0o755)

    def aufrufe(self):
        try:
            with open(self.t + "/aufrufe") as f:
                return f.read()
        except OSError:
            return ""

    def still(self, f, *a):
        aus = io.StringIO()
        with contextlib.redirect_stdout(aus):
            wert = f(*a)
        return wert, aus.getvalue()

    def test_linger_einmal_einschalten(self):
        self.assertTrue(self.still(d.linger)[0])
        self.assertTrue(self.still(d.linger)[0])
        self.assertEqual(1, self.aufrufe().count("enable-linger"))

    def test_ohne_recht_gibt_es_einen_hinweis(self):
        open(self.t + "/gesperrt", "w").close()
        wert, text = self.still(d.linger)
        self.assertFalse(wert)
        self.assertIn("sudo loginctl enable-linger", text)

    def test_bot_kommt_nach_neustart_wieder_und_bleibt_nach_stoppen_aus(self):
        self.still(d.bot_autostart, "bot", True, "/ort mit 50%/clau.sh")
        with open(self.t + "/cfg/systemd/user/clau-bot.service", encoding="utf-8") as f:
            einheit = f.read()
        self.assertIn('ExecStart=/usr/bin/env bash "/ort mit 50%%/clau.sh" --bot starten bot --falls-noetig', einheit)
        self.assertIn("PATH=%h/.local/bin", einheit)
        self.assertIn("enable clau-bot.service", self.aufrufe())
        self.assertIn("enable-linger", self.aufrufe())
        self.still(d.bot_autostart, "bot", False, "/x/clau.sh")
        self.assertIn("disable clau-bot.service", self.aufrufe())

    def test_abgeschaltet_oder_fremdes_home_stellt_nichts_um(self):
        for wahl in ("0", ""):  # "" = Standard: ein Wegwerf-HOME zählt nicht
            os.environ["CLAU_DAUERBETRIEB"] = wahl
            self.assertFalse(self.still(d.linger)[0])
            self.still(d.bot_autostart, "bot", True, "/x/clau.sh")
        self.assertEqual("", self.aufrufe())


if __name__ == "__main__":
    unittest.main()
