#!/usr/bin/env python3
"""Alte CPU ohne SSE4.2 (Core 2): Bun-Harnesses werden uebersprungen, Standard ist Qode ('nano').
Adresse ohne http:// wird ergaenzt.   Aufruf: python3 tests/test_altcpu.py"""
import os, subprocess, sys, tempfile, unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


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


if __name__ == "__main__":
    unittest.main(verbosity=1)
