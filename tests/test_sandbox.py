#!/usr/bin/env python3
"""sandbox.py: Kommandozeile (rein), Eingabeprüfung, lange Werte, und – mit root + systemd – ein echter Lauf. Aufruf: python3 tests/test_sandbox.py"""
import os, shutil, subprocess, sys, tempfile, unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)
import sandbox  # noqa: E402


class Plan(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.mkdtemp(prefix="clau-sb.")
        self.addCleanup(shutil.rmtree, self.t, ignore_errors=True)

    def test_plan_enthaelt_schutz_und_grenzen(self):
        a = sandbox.plan(self.t, "abcdef01", ["echo", "hi"], "1G", "50%", 99, ["127.0.0.5"], env={"OWL_BASE_URL": "http://127.0.0.1:1", "PATH": "/usr/bin", "ANTHROPIC_API_KEY": "geheim", "CLAU_X": "1", "MEIN_TOKEN": "t", "CLAU_PASS": "p"}, tty=False,
                         claude_dir=[], clau_dir=REPO)
        z = "\n".join(a)
        for teil in ("ProtectSystem=strict", "ProtectHome=tmpfs", "MemoryMax=1G", "CPUQuota=50%", "RuntimeMaxSec=99", "IPAddressDeny=any",
                     "CapabilityBoundingSet=", "NoNewPrivileges=yes", "User=clau-sbx", "--pipe", "--unit"):
            self.assertIn(teil, z)
        self.assertIn("127.0.0.5", z)
        self.assertIn(self.t, z)
        self.assertNotIn("geheim", z)                    # Schlüssel/Token/Passwörter gehen nie mit
        self.assertNotIn("MEIN_TOKEN", z); self.assertNotIn("CLAU_PASS", z)
        self.assertIn("CLAU_X=1", z); self.assertIn("CLAU_SANDBOX=1", z)
        self.assertEqual(a[-3:], ["--", "echo", "hi"])
        self.assertNotIn("/root/.ssh", z)

    def test_parse_prueft(self):
        ok = ["--ordner", self.t, "--id8", "abcdef01", "--", "true"]
        self.assertEqual(sandbox.parse(ok)["befehl"], ["true"])
        for schlecht in (["--ordner", self.t, "--id8", "XYZ", "--", "true"], ["--ordner", "/gibt/es/nicht", "--id8", "abcdef01", "--", "true"],
                         ["--ordner", self.t, "--id8", "abcdef01"], ["--ordner", self.t, "--id8", "abcdef01", "--speicher", "viel", "--", "x"],
                         ["--ordner", self.t, "--id8", "abcdef01", "--erlaubt", "a;b", "--", "x"],
                         ["--ordner", self.t, "--id8", "abcdef01", "--benutzer", "Ro ot", "--", "x"]):
            with self.assertRaises(sandbox.SandboxFehler):
                sandbox.parse(schlecht)

    def test_mehrzeilige_werte_als_datei(self):
        alt = sandbox.SANDBOXDIR
        sandbox.SANDBOXDIR = self.t
        try:
            e = sandbox.lange_werte_ablegen("abcdef01", {"CLAU_TMUX_START_PROMPT": "a\nb", "CLAU_EINFACH": "x"})
            self.assertNotIn("CLAU_TMUX_START_PROMPT", e)
            self.assertEqual(open(e["CLAU_TMUX_START_PROMPT_FILE"]).read(), "a\nb")
            self.assertEqual(e["CLAU_EINFACH"], "x")
        finally:
            sandbox.SANDBOXDIR = alt

    def test_netzliste(self):
        z = sandbox.netz_erlaubt(["10.0.0.0/24", "gibt-es-nicht.invalid"], ["http://127.0.0.1:7077"])
        self.assertIn("10.0.0.0/24", z); self.assertIn("127.0.0.0/8", z); self.assertNotIn("gibt-es-nicht.invalid", z)

    def test_ohne_systemd_kein_stiller_start(self):
        if sandbox.moeglich()[0]:
            self.skipTest("hier geht die Sandbox")
        r = subprocess.run([sys.executable, os.path.join(REPO, "sandbox.py"), "run", "--ordner", self.t, "--id8", "abcdef01", "--", "true"], capture_output=True, text=True)
        self.assertEqual(r.returncode, 2)
        self.assertIn("NICHT ohne Sandbox", r.stderr)


@unittest.skipUnless(sandbox.moeglich()[0] and os.access("/proc/1/comm", os.R_OK), "braucht root + systemd")
class Echt(unittest.TestCase):
    def test_lauf(self):
        w = tempfile.mkdtemp(prefix="clau-sbw.", dir="/root")
        c = tempfile.mkdtemp(prefix="clau-sbc.", dir="/root")
        self.addCleanup(shutil.rmtree, w, ignore_errors=True)
        self.addCleanup(shutil.rmtree, c, ignore_errors=True)
        open(os.path.join(w, "alt.txt"), "w").write("da")
        skript = os.path.join(w, "t.sh")
        open(skript, "w").write("""cat alt.txt; echo neu > neu.txt && echo schreiben-ok
ls /root | grep -v clau-sb && echo ZUSEHEN || echo root-versteckt
touch /etc/xx 2>/dev/null && echo etc-offen || echo etc-zu
timeout 3 bash -c 'exec 3<>/dev/tcp/1.1.1.1/53' 2>/dev/null && echo netz-offen || echo netz-zu
""")
        os.chmod(skript, 0o755)
        env = dict(os.environ, XDG_CACHE_HOME=c)
        r = subprocess.run([sys.executable, os.path.join(REPO, "sandbox.py"), "run", "--ordner", w, "--id8", "abcdef09", "--zeit", "60", "--", "bash", skript],
                           env=env, capture_output=True, text=True, timeout=90)
        self.assertEqual(r.returncode, 0, r.stderr)
        for s in ("da", "schreiben-ok", "root-versteckt", "etc-zu", "netz-zu"):
            self.assertIn(s, r.stdout)
        self.assertEqual(open(os.path.join(w, "neu.txt")).read(), "neu\n")
        self.assertEqual(os.stat(os.path.join(w, "neu.txt")).st_uid, os.stat(w).st_uid)      # gehört weiter dem Ordnerbesitzer
        with open("/proc/self/mountinfo") as f:
            self.assertFalse(any("abcdef09" in z for z in f))        # Einhängepunkt wieder gelöst


if __name__ == "__main__":
    unittest.main()
