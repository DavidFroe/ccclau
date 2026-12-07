#!/usr/bin/env python3
"""Alte CPU ohne SSE4.2 (Core 2): Bun-Harnesses werden uebersprungen, Standard ist Qode ('nano').
Adresse ohne http:// wird ergaenzt.   Aufruf: python3 tests/test_altcpu.py"""
import os, pty, select, shutil, subprocess, sys, tempfile, unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def pty_bash(code, **env):
    """Führt Bash unter einem echten TTY aus (für die -t-Prüfung) und gibt stdout zurück."""
    e = dict(os.environ, **env)
    m, s = pty.openpty()
    p = subprocess.Popen(["bash", "-c", code], stdin=s, stdout=s, stderr=subprocess.DEVNULL,
                         env=e, close_fds=True)
    os.close(s)
    out = b""
    while True:
        r, _, _ = select.select([m], [], [], 10)
        if not r:
            break
        try:
            d = os.read(m, 65536)
        except OSError:
            break
        if not d:
            break
        out += d
    p.wait()
    os.close(m)
    return out.decode("utf-8", "replace")


def funktion(name):
    src = open(REPO + "/clau.sh", encoding="utf-8").read().splitlines()
    i = next(n for n, z in enumerate(src) if z.startswith(name + "() {"))
    j = next(n for n in range(i, len(src)) if src[n] == "}")
    return "\n".join(src[i:j + 1])


def bash(code, **env):
    e = dict(os.environ, **env)
    return subprocess.run(["bash", "-c", code], capture_output=True, text=True, env=e)


class AltCpu(unittest.TestCase):
    def cpuinfo(self, flags):
        f = tempfile.NamedTemporaryFile("w", suffix=".cpuinfo", delete=False)
        f.write("processor\t: 0\nflags\t\t: %s\n" % flags); f.close()
        self.addCleanup(os.unlink, f.name)
        return f.name

    def alt(self, flags):
        r = bash(funktion("_cpu_alt") + "\n_cpu_alt", CLAU_CPUINFO=self.cpuinfo(flags))
        return r.returncode == 0

    def test_core2_ist_alt(self):
        if os.uname().machine not in ("x86_64", "amd64"): self.skipTest("kein x86")
        self.assertTrue(self.alt("fpu sse2 ssse3 cx16"))

    def test_moderne_cpu_nicht(self):
        self.assertFalse(self.alt("fpu sse2 ssse3 sse4_1 sse4_2 avx avx2"))

    def test_hinweis_und_ueberspringen(self):
        r = bash(funktion("_cpu_alt") + "\n" + funktion("_cpu_alt_hinweis") + "\n_cpu_alt_hinweis pi",
                 CLAU_CPUINFO=self.cpuinfo("fpu sse2"))
        self.assertIn("SSE4.2", r.stderr); self.assertIn("Qode", r.stderr)


class Adresse(unittest.TestCase):
    def test_pfad_im_install_self(self):
        s = open(REPO + "/clau.sh", encoding="utf-8").read()
        self.assertIn("# clau: PATH", s)  # wird in ~/.bashrc eingetragen
        self.assertIn('u="$u:7077"', s)


class Alias(unittest.TestCase):
    def test_abo_modelle_nie_api(self):
        f = funktion("_claude_alias_owl")
        for k, v in (("sonnet", "owl:claude-sonnet-5-5"), ("opus", "owl:claude-opus-5-5"),
                     ("haiku", "owl:claude-haiku-4-5"), ("fable", "owl:claude-fable-5-1"), ("owl:141", "owl:141")):
            r = bash(f + "\n_claude_alias_owl " + k)
            self.assertEqual(r.stdout.strip(), v)
            self.assertNotIn("-api", r.stdout)

    def test_nur_fuer_qode_atomic_pi(self):
        code = "\n".join(funktion(n) for n in ("_claude_alias_owl", "effective_model"))
        code += '\n_effective_model_roh() { echo sonnet; }\neffective_backend() { echo "$B"; }\neffective_model'
        self.assertEqual(bash(code, B="nano").stdout.strip(), "owl:claude-sonnet-5-5")
        self.assertEqual(bash(code, B="claude").stdout.strip(), "sonnet")


class Sudo(unittest.TestCase):
    def test_aus_tut_nichts(self):
        code = "SUDO_KEEP_PID=''\n_is_windows() { return 1; }\n" + funktion("_sudo_session_start") + "\n_sudo_session_start; echo \"[$SUDO_KEEP_PID]\""
        self.assertEqual(bash(code, CLAU_SUDO="0").stdout.strip(), "[]")

    # --- Attrappe: sudo/sleep/id im PATH, kein echtes sudo, kein Passwort ---

    def _fake_bin(self, log):
        d = tempfile.mkdtemp(prefix="clau_sudo_")
        self.addCleanup(shutil.rmtree, d, ignore_errors=True)
        with open(d + "/sudo", "w") as f:
            f.write('#!/bin/bash\necho "sudo $*" >> "%s"\nexit 0\n' % log)
        with open(d + "/sleep", "w") as f:
            f.write('#!/bin/bash\nexit 0\n')
        with open(d + "/id", "w") as f:
            f.write('#!/bin/bash\nif [ "$1" = "-u" ]; then echo 1000; else id "$@"; fi\n')
        os.chmod(d + "/sudo", 0o755); os.chmod(d + "/sleep", 0o755); os.chmod(d + "/id", 0o755)
        return d

    def _funcs(self):
        return "SUDO_KEEP_PID=''\n_is_windows() { return 1; }\n" + \
            funktion("_sudo_refresher") + "\n" + funktion("_sudo_session_start") + "\n" + funktion("_sudo_session_ende")

    def test_start_setzt_pid_unter_tty(self):
        log = tempfile.NamedTemporaryFile(delete=False); log.close()
        self.addCleanup(os.unlink, log.name)
        code = self._funcs() + "\n_sudo_session_start"
        out = pty_bash(code, CLAU_SUDO="1", PATH=self._fake_bin(log.name) + ":" + os.environ["PATH"])
        self.assertIn("sudo AKTIV", out)
        self.assertIn("max. 30 Min", out)

    def test_ende_killt_und_sudo_k(self):
        log = tempfile.NamedTemporaryFile(delete=False); log.close()
        self.addCleanup(os.unlink, log.name)
        code = self._funcs() + "\n_sudo_session_start\n_sudo_session_ende\necho K"
        out = pty_bash(code, CLAU_SUDO="1", PATH=self._fake_bin(log.name) + ":" + os.environ["PATH"])
        self.assertIn("K", out)
        self.assertIn("sudo -k", open(log.name).read())
        self.assertNotIn("sudo -n -v", open(log.name).read())  # Refresher lief nicht weiter

    def test_ohne_tty_tut_nichts(self):
        log = tempfile.NamedTemporaryFile(delete=False); log.close()
        self.addCleanup(os.unlink, log.name)
        code = self._funcs() + "\n_sudo_session_start; echo \"[$SUDO_KEEP_PID]\""
        r = bash(code, CLAU_SUDO="1", PATH=self._fake_bin(log.name) + ":" + os.environ["PATH"])
        self.assertEqual(r.stdout.strip(), "[]")
        self.assertEqual(open(log.name).read(), "")

    def test_als_root_tut_nichts(self):
        log = tempfile.NamedTemporaryFile(delete=False); log.close()
        self.addCleanup(os.unlink, log.name)
        d = tempfile.mkdtemp(prefix="clau_sudo_")
        self.addCleanup(shutil.rmtree, d, ignore_errors=True)
        with open(d + "/id", "w") as f:
            f.write('#!/bin/bash\nif [ "$1" = "-u" ]; then echo 0; else id "$@"; fi\n')
        os.chmod(d + "/id", 0o755)
        code = self._funcs() + "\n_sudo_session_start; echo \"[$SUDO_KEEP_PID]\""
        r = bash(code, CLAU_SUDO="1", PATH=d + ":" + os.environ["PATH"])
        self.assertEqual(r.stdout.strip(), "[]")

    def test_min_wird_im_banner_gezeigt(self):
        log = tempfile.NamedTemporaryFile(delete=False); log.close()
        self.addCleanup(os.unlink, log.name)
        code = self._funcs() + "\n_sudo_session_start"
        out = pty_bash(code, CLAU_SUDO="1", CLAU_SUDO_MIN="5",
                       PATH=self._fake_bin(log.name) + ":" + os.environ["PATH"])
        self.assertIn("max. 5 Min", out)

    def test_zeitlimit_endet_refresher(self):
        log = tempfile.NamedTemporaryFile(delete=False); log.close()
        self.addCleanup(os.unlink, log.name)
        code = self._funcs() + "\n_sudo_refresher 1; echo FERTIG"
        r = bash(code, PATH=self._fake_bin(log.name) + ":" + os.environ["PATH"])
        self.assertIn("FERTIG", r.stdout)
        self.assertIn("sudo -k", open(log.name).read())  # nach Ablauf: Freigabe weg


if __name__ == "__main__":
    unittest.main(verbosity=1)
