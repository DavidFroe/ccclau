#!/usr/bin/env python3
"""clau --headless --weiter: setzt die letzte Sitzung im Ordner fort (claude --continue),
ohne --weiter neue Sitzung; der Prompt bleibt das letzte Argument. claude ist eine Attrappe,
die ihre Argumente protokolliert; alles in einem Wegwerf-HOME.
Aufruf: python3 tests/test_headless_weiter.py
"""
import json
import os
import shutil
import subprocess
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

CLAUDE = r'''#!/usr/bin/env python3
import json, os, sys
a = sys.argv[1:]
if a[:1] == ["--version"]: print("9.9.9 (Claude Code)"); sys.exit(0)
if a[:1] in (["agents"], ["auth"]): print("[]"); sys.exit(0)
open(os.environ["HOME"] + "/args.log", "a").write(json.dumps(a) + "\n")
'''


class HeadlessWeiter(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.mkdtemp(prefix="clau-weiter.")
        self.addCleanup(shutil.rmtree, self.t, ignore_errors=True)
        self.home, self.proj, b = (os.path.join(self.t, n) for n in ("home", "proj", "bin"))
        for d in (self.home, self.proj, b):
            os.makedirs(d)
        for name, text in (("claude", CLAUDE), ("tmux", "#!/bin/sh\nexit 1\n")):
            with open(os.path.join(b, name), "w") as f:
                f.write(text)
            os.chmod(os.path.join(b, name), 0o755)
        self.env = {"CLAU_CLAUDE": "1", "HOME": self.home, "PATH": b + ":" + os.environ["PATH"], "LANG": "C.UTF-8", "LC_ALL": "C.UTF-8",
                    "XDG_CACHE_HOME": self.t + "/cache", "XDG_DATA_HOME": self.t + "/data",
                    "XDG_CONFIG_HOME": self.t + "/cfg", "CLAU_TMP_BASE": self.t + "/tmp",
                    "CLAU_OFFLINE": "1", "CLAU_SKIP_SETUP": "1"}
        with open(self.proj + "/.clau.conf", "w") as f:
            f.write('CLAU_UPDATE_CHECK=0\nCLAU_MODEL="sonnet"\nCLAU_BACKEND="claude"\n')

    def lauf(self, *extra):
        r = subprocess.run(["bash", REPO + "/clau.sh", "--headless", "-m", "sonnet", *extra, "-p", "Aufgabe X"],
                           cwd=self.proj, env=self.env, stdin=subprocess.DEVNULL, capture_output=True,
                           text=True, timeout=60)
        self.assertEqual(r.returncode, 0, (r.stdout + r.stderr)[-1200:])
        with open(self.home + "/args.log") as f:
            return json.loads(f.read().splitlines()[-1])

    def test_ohne_weiter_neue_sitzung(self):
        a = self.lauf()
        self.assertNotIn("--continue", a)
        self.assertEqual(a[-1], "Aufgabe X")

    def test_mit_weiter_fortsetzen(self):
        a = self.lauf("--weiter")
        self.assertIn("--continue", a)
        self.assertEqual(a[-1], "Aufgabe X")


if __name__ == "__main__":
    unittest.main()
