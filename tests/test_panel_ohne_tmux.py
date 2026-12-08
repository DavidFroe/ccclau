#!/usr/bin/env python3
"""Panel: Claude-Prozesse ohne clau-tmux-Sitzung (Headless, Plugin-Agent) werden erkannt,
mit Art und Modell aus dem aufrufenden clau-Befehl; clau-tmux-Sitzungen und tote Prozesse nicht.
Attrappen: ein Skript "clau" startet ein Skript "claude" (comm = claude), Sitzungsdateien in
einem Wegwerf-CLAUDE_CONFIG_DIR. Nur Linux (/proc).
Aufruf: python3 tests/test_panel_ohne_tmux.py
"""
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


@unittest.skipUnless(os.path.isdir("/proc/self"), "braucht /proc")
class OhneTmux(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.mkdtemp(prefix="clau-panel.")
        self.addCleanup(shutil.rmtree, self.t, ignore_errors=True)
        self.bin = os.path.join(self.t, "bin")
        self.cfg = os.path.join(self.t, "claude")
        os.makedirs(self.bin)
        os.makedirs(os.path.join(self.cfg, "sessions"))
        # "claude" schläft nur (Skript ohne exec: der Prozess heißt dann "claude");
        # "clau" ruft es mit Argumenten auf (wie clau.sh claude startet)
        self.skript("claude", '#!/bin/bash\nsleep 30\n')
        self.skript("clau", '#!/bin/bash\n"%s/claude" "$@"\n' % self.bin)
        self.procs = []
        self.addCleanup(self.aufraeumen)

    def skript(self, name, text):
        p = os.path.join(self.bin, name)
        with open(p, "w") as f:
            f.write(text)
        os.chmod(p, 0o755)

    def aufraeumen(self):
        for p in self.procs:
            try:
                os.killpg(p.pid, signal.SIGKILL)       # ganze Gruppe: clau, claude, sleep
            except ProcessLookupError:
                pass
            p.wait()

    def starte(self, *clau_args):
        """clau-Attrappe starten, PID des claude-Kindprozesses liefern."""
        p = subprocess.Popen([os.path.join(self.bin, "clau"), *clau_args], start_new_session=True)
        self.procs.append(p)
        for _ in range(50):
            kinder = subprocess.run(["pgrep", "-P", str(p.pid)], capture_output=True, text=True).stdout.split()
            if kinder:
                return int(kinder[0])
            time.sleep(0.1)
        self.fail("claude-Attrappe startet nicht")

    def sitzung(self, pid, **extra):
        d = {"pid": pid, "sessionId": "abcdef1234", "cwd": "/x/proj", "startedAt": int(time.time() * 1000) - 65000,
             "status": "busy", "name": "lauf-%d" % pid}
        d.update(extra)
        with open(os.path.join(self.cfg, "sessions", "%d.json" % pid), "w") as f:
            json.dump(d, f)

    def liste(self):
        env = dict(os.environ, CLAUDE_CONFIG_DIR=self.cfg)
        r = subprocess.run([sys.executable, REPO + "/clau_proz.py", "ohne-tmux"], env=env,
                           capture_output=True, text=True, timeout=30)
        self.assertEqual(r.returncode, 0, r.stderr)
        return [z.split("\t") for z in r.stdout.splitlines()]

    def test_headless_mit_modell(self):
        pid = self.starte("--headless", "-m", "owl:claude-sonnet-5-5", "-p", "Aufgabe")
        self.sitzung(pid)
        z = [z for z in self.liste() if z[0] == str(pid)]
        self.assertEqual(len(z), 1)
        self.assertEqual(z[0][1], "headless")
        self.assertEqual(z[0][3], "claude-sonnet-5-5")
        self.assertEqual(z[0][6], "arbeitet")
        self.assertGreaterEqual(int(z[0][5]), 60)

    def test_plugin_agent(self):
        pid = self.starte("--plugin-agent", "kicad", "-m", "sonnet")
        self.sitzung(pid, status="idle")
        z = [z for z in self.liste() if z[0] == str(pid)]
        self.assertEqual(z[0][1], "plugin:kicad")
        self.assertEqual(z[0][3], "sonnet")
        self.assertEqual(z[0][6], "bereit")

    def test_clau_tmux_und_tote_nicht(self):
        pid = self.starte("-m", "opus")
        self.sitzung(pid, tmux="clau-abcdef12:@1.%1")
        self.sitzung(999999)                         # PID gibt es nicht
        pids = [z[0] for z in self.liste()]
        self.assertNotIn(str(pid), pids)
        self.assertNotIn("999999", pids)


if __name__ == "__main__":
    unittest.main()
