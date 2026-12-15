#!/usr/bin/env python3
"""_requests_sicherstellen: unter Windows fehlendes requests am Terminal anbieten, sonst nur Hinweis. Mit Attrappe als python3."""
import os
import pty
import select
import shutil
import stat
import subprocess
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LADEN = 'source <(sed -e "s#\\${BASH_SOURCE\\[0\\]}#%s/clau.sh#g" -e "/^load_config\\$/,\\$d" %s/clau.sh) 2>/dev/null; set +e; ' % (REPO, REPO)
# Attrappe: "-c import requests" klappt erst, wenn die Marke existiert; "-m pip install" legt sie an (oder nicht).
ATTRAPPE = """#!/bin/bash
M="$ATTRAPPE_MARKE"
if [[ "$1" == "-c" ]]; then [[ -f "$M" ]]; exit $?; fi
if [[ "$1" == "-m" && "$2" == "pip" ]]; then echo "$@" >> "$ATTRAPPE_LOG"; [[ "$ATTRAPPE_PIP" == ok ]] && touch "$M"; exit 0; fi
exit 0
"""


class T(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.mkdtemp(prefix="clau-req.")
        self.addCleanup(shutil.rmtree, self.t, ignore_errors=True)
        b = os.path.join(self.t, "bin")
        os.makedirs(b)
        p = os.path.join(b, "python3")
        with open(p, "w") as f:
            f.write(ATTRAPPE)
        os.chmod(p, os.stat(p).st_mode | stat.S_IXUSR)
        self.env = dict(os.environ, HOME=self.t, XDG_CONFIG_HOME=os.path.join(self.t, "c"), XDG_CACHE_HOME=os.path.join(self.t, "k"),
                        PATH=b + os.pathsep + os.environ["PATH"], ATTRAPPE_MARKE=os.path.join(self.t, "da"),
                        ATTRAPPE_LOG=os.path.join(self.t, "log"), ATTRAPPE_PIP="ok")

    def lauf(self, eingabe="", windows="1", **extra):
        env = dict(self.env, **extra)
        r = subprocess.run(["bash", "-c", LADEN + 'CLAU_WINDOWS=%s; _requests_sicherstellen; echo "rc=$?"' % windows], input=eingabe,
                           capture_output=True, text=True, env=env, cwd=self.t, timeout=60)
        return r

    def pip_aufrufe(self):
        try:
            return open(self.env["ATTRAPPE_LOG"]).read()
        except OSError:
            return ""

    def test_nicht_windows_tut_nichts(self):
        r = self.lauf(windows="0")
        self.assertIn("rc=0", r.stdout)
        self.assertEqual(self.pip_aufrufe(), "")

    def test_schon_da(self):
        open(self.env["ATTRAPPE_MARKE"], "w").close()
        r = self.lauf()
        self.assertIn("rc=0", r.stdout)
        self.assertEqual(self.pip_aufrufe(), "")

    def test_ohne_terminal_nur_hinweis(self):
        r = self.lauf()                                  # stdin ist kein Terminal
        self.assertIn("rc=1", r.stdout)
        self.assertIn("pip install --user requests", r.stderr)
        self.assertEqual(self.pip_aufrufe(), "")

    def mit_terminal(self, antwort, **extra):
        """Läuft mit echtem Terminal als stdin (pty); schickt `antwort`, liefert (Ausgabe, rc)."""
        env = dict(self.env, **extra)
        pid, fd = pty.fork()
        if pid == 0:
            os.chdir(self.t)
            os.execvpe("bash", ["bash", "-c", LADEN + 'CLAU_WINDOWS=1; _requests_sicherstellen; echo "rc=$?"'], env)
        ausgabe, gesendet = b"", False
        while True:
            r, _, _ = select.select([fd], [], [], 20)
            if not r:
                break
            try:
                d = os.read(fd, 4096)
            except OSError:
                break
            if not d:
                break
            ausgabe += d
            if not gesendet and b"[J/n]" in ausgabe:
                os.write(fd, antwort.encode())
                gesendet = True
        os.waitpid(pid, 0)
        return ausgabe.decode("utf-8", "replace")

    def test_terminal_ja_installiert(self):
        o = self.mit_terminal("j\n")
        self.assertIn("rc=0", o)
        self.assertIn("-m pip install --user requests", self.pip_aufrufe())

    def test_terminal_nein_installiert_nicht(self):
        o = self.mit_terminal("n\n")
        self.assertIn("rc=1", o)
        self.assertEqual(self.pip_aufrufe(), "")

    def test_terminal_pip_scheitert(self):
        o = self.mit_terminal("j\n", ATTRAPPE_PIP="fehler")
        self.assertIn("rc=1", o)
        self.assertIn("von hand", o.lower())


if __name__ == "__main__":
    unittest.main()
