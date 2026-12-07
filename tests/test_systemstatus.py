#!/usr/bin/env python3
"""systemstatus.py: Merkmale messen, Statusdatei (600), Ausdrücke, pruefe().
Ohne Netz, Wegwerf-HOME, Attrappen über PATH in einem Wegwerf-Ordner.
Aufruf: python3 tests/test_systemstatus.py"""
import importlib.util
import json
import os
import stat
import subprocess
import sys
import tempfile
import time
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _mod():
    spec = importlib.util.spec_from_file_location("systemstatus", REPO + "/systemstatus.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


SS = _mod()


def attrappe(ordiner, name, inhalt):
    """Attrappe anlegen (erst löschen, dann neu — NIEMALS Symlink in echte Datei)."""
    p = os.path.join(ordiner, name)
    if os.path.islink(p) or os.path.exists(p):
        os.remove(p)
    with open(p, "w") as f:
        f.write(inhalt)
    os.chmod(p, 0o755)
    return p


class CpuFlags(unittest.TestCase):
    def _cpuinfo(self, flags):
        f = tempfile.NamedTemporaryFile("w", suffix=".cpuinfo", delete=False)
        f.write("processor\t: 0\nflags\t\t: %s\n" % flags)
        f.close()
        self.addCleanup(os.unlink, f.name)
        return f.name

    def test_moderne_cpu(self):
        p = self._cpuinfo("fpu sse2 ssse3 sse4_1 sse4_2 avx avx2")
        old = os.environ.get("CLAU_CPUINFO")
        os.environ["CLAU_CPUINFO"] = p
        self.addCleanup(os.environ.pop, "CLAU_CPUINFO", None)
        fl = SS._cpu_flags()
        self.assertIn("sse4_2", fl)
        self.assertIn("avx2", fl)

    def test_alte_cpu_ohne_sse42(self):
        p = self._cpuinfo("fpu sse2 ssse3 cx16")
        old = os.environ.get("CLAU_CPUINFO")
        os.environ["CLAU_CPUINFO"] = p
        self.addCleanup(os.environ.pop, "CLAU_CPUINFO", None)
        fl = SS._cpu_flags()
        self.assertNotIn("sse4_2", fl)

    def test_fehlende_datei_unbekannt(self):
        old = os.environ.get("CLAU_CPUINFO")
        os.environ["CLAU_CPUINFO"] = "/pfad/der/nicht/existiert"
        self.addCleanup(os.environ.pop, "CLAU_CPUINFO", None)
        self.assertIsNone(SS._cpu_flags())


class Ausdruecke(unittest.TestCase):
    def test_einfach_wahr(self):
        self.assertTrue(SS.ausdruck_erfuellt("sse4_2", {"sse4_2": True}))

    def test_einfach_falsch(self):
        self.assertFalse(SS.ausdruck_erfuellt("sse4_2", {"sse4_2": False}))

    def test_unbekannt_ist_nicht_erfuellt(self):
        self.assertFalse(SS.ausdruck_erfuellt("sse4_2", {}))

    def test_ram_groegleich(self):
        self.assertTrue(SS.ausdruck_erfuellt("ram_mb>=2048", {"ram_mb": 4096}))
        self.assertFalse(SS.ausdruck_erfuellt("ram_mb>=2048", {"ram_mb": 1024}))
        self.assertTrue(SS.ausdruck_erfuellt("ram_mb>=2048", {"ram_mb": 2048}))

    def test_ram_kleiner(self):
        self.assertTrue(SS.ausdruck_erfuellt("ram_mb<100", {"ram_mb": 50}))
        self.assertFalse(SS.ausdruck_erfuellt("ram_mb<100", {"ram_mb": 500}))

    def test_ram_null_ist_nicht_erfuellt(self):
        self.assertFalse(SS.ausdruck_erfuellt("ram_mb>=1", {"ram_mb": None}))


class Pruefe(unittest.TestCase):
    def test_claude_auf_alter_cpu_meldet_sse42(self):
        fehlend = SS.pruefe("claude", {"sse4_2": False, "node": True})
        self.assertEqual(fehlend, ["sse4_2"])

    def test_claude_node_fehlt(self):
        fehlend = SS.pruefe("claude", {"sse4_2": True, "node": False})
        self.assertEqual(fehlend, ["node"])

    def test_claude_alles_da(self):
        self.assertEqual(SS.pruefe("claude", {"sse4_2": True, "node": True}), [])

    def test_nano(self):
        self.assertEqual(SS.pruefe("nano", {"python3": False, "venv": True}), ["python3"])

    def test_picogk_docker(self):
        self.assertEqual(SS.pruefe("picogk", {"docker": False}), ["docker"])

    def test_kicad_keine_anforderung(self):
        self.assertEqual(SS.pruefe("kicad", {}), [])

    def test_unbekannter_name(self):
        self.assertIsNone(SS.pruefe("nicht_dagewesen"))


class Datei(unittest.TestCase):
    def test_schreiben_rechte_600(self):
        d = tempfile.mkdtemp(prefix="ss_")
        self.addCleanup(_rmrf, d)
        pfad = os.path.join(d, "clau", "system.json")
        SS.schreiben({"sse4_2": True, "ram_mb": 1024}, pfad)
        self.assertTrue(os.path.exists(pfad))
        self.assertEqual(stat.S_IMODE(os.stat(pfad).st_mode), 0o600)
        with open(pfad) as f:
            doc = json.load(f)
        self.assertIn("zeitstempel", doc)
        self.assertIn("rechner", doc)
        self.assertEqual(doc["merkmale"]["sse4_2"], True)

    def test_laden_fehlend(self):
        self.assertIsNone(SS.laden("/pfad/der/nicht/existiert/system.json"))


class DockerZeitlimit(unittest.TestCase):
    def test_hangende_docker_attrappe(self):
        d = tempfile.mkdtemp(prefix="ss_dock_")
        self.addCleanup(_rmrf, d)
        attrappe(d, "docker", "#!/bin/bash\nsleep 30\n")
        old_path = os.environ.get("PATH")
        old_to = os.environ.get("CLAU_DOCKER_TIMEOUT")
        os.environ["PATH"] = d + ":" + old_path
        os.environ["CLAU_DOCKER_TIMEOUT"] = "1"
        self.addCleanup(_restore, "PATH", old_path)
        self.addCleanup(_restore, "CLAU_DOCKER_TIMEOUT", old_to)
        # Befehl ist da (Attrappe gefunden), aber Daemon nicht erreichbar (hängt)
        import shutil
        self.assertIsNotNone(shutil.which("docker"))
        t0 = time.monotonic()
        self.assertFalse(SS._docker())
        self.assertLess(time.monotonic() - t0, 5)  # Zeitlimit greift, kein 30s-Hang


class FehlenderBefehl(unittest.TestCase):
    def test_nicht_vorhanden(self):
        self.assertFalse(SS._befehl_da("definitiv_kein_befehl_xyz_123"))

    def test_leerer_pfad_findet_nichts(self):
        d = tempfile.mkdtemp(prefix="ss_leer_")
        self.addCleanup(_rmrf, d)
        old = os.environ.get("PATH")
        os.environ["PATH"] = d
        self.addCleanup(_restore, "PATH", old)
        self.assertFalse(SS._befehl_da("python3"))


class WgVerbindung(unittest.TestCase):
    """wg_privat/wg_gast: Schnittstelle (CLAU_SYSNET) + Handshake (wg-Attrappe)."""

    def setUp(self):
        self.d = tempfile.mkdtemp(prefix="ss_wg_")
        self.addCleanup(_rmrf, self.d)
        self.sysnet = self.d + "/sysnet"
        os.makedirs(self.sysnet)
        self.bins = self.d + "/bin"
        os.makedirs(self.bins)
        self._wg_attrappe()
        self.old = {k: os.environ.get(k) for k in
                    ("PATH", "CLAU_SYSNET", "CLAU_WG_PRIVAT", "CLAU_WG_GAST")}
        os.environ["PATH"] = self.bins + ":" + (self.old["PATH"] or "")
        os.environ["CLAU_SYSNET"] = self.sysnet

    def tearDown(self):
        for k, v in self.old.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v

    def _wg_attrappe(self):
        p = os.path.join(self.bins, "wg")
        with open(p, "w") as f:
            f.write('#!/usr/bin/env bash\n'
                    'if [ "$3" = "latest-handshakes" ]; then echo "${WG_HS:-}"; fi\n')
        os.chmod(p, 0o755)
        s = os.path.join(self.bins, "sudo")
        with open(s, "w") as f:
            f.write('#!/usr/bin/env bash\n[ "$1" = -n ] && shift\nexec "$@"\n')
        os.chmod(s, 0o755)

    def _mk_if(self, name):
        os.makedirs(os.path.join(self.sysnet, name))

    def _epoch(self, vor_s):
        return str(int((time.time() - vor_s) * 1000))

    def test_verbinden(self):
        self._mk_if("wg0")
        os.environ["WG_HS"] = self._epoch(30)
        self.assertTrue(SS._wg_ok("wg0"))

    def test_handshake_zu_alt(self):
        self._mk_if("wg0")
        os.environ["WG_HS"] = self._epoch(400)
        self.assertFalse(SS._wg_ok("wg0"))

    def test_keine_schnittstelle(self):
        # wg0 existiert nicht -> False, unabhängig vom Handshake
        os.environ["WG_HS"] = self._epoch(30)
        self.assertFalse(SS._wg_ok("wg0"))

    def test_unbekannt_ohne_befehl(self):
        # Schnittstelle da, aber wg/sudo nicht auffindbar -> None (unbekannt)
        self._mk_if("wg0")
        os.environ["PATH"] = self.d + "/leer"
        os.makedirs(os.path.join(self.d, "leer"), exist_ok=True)
        self.assertIsNone(SS._wg_ok("wg0"))

    def test_messen_nimmt_merkmale_auf(self):
        self._mk_if("wg0")
        self._mk_if("wg1")
        os.environ["WG_HS"] = self._epoch(10)
        os.environ["CLAU_WG_PRIVAT"] = "wg0"
        os.environ["CLAU_WG_GAST"] = "wg1"
        m = SS.messen()
        self.assertIs(m["wg_privat"], True)
        self.assertIs(m["wg_gast"], True)


def _restore(key, val):
    if val is None:
        os.environ.pop(key, None)
    else:
        os.environ[key] = val


def _rmrf(p):
    import shutil
    shutil.rmtree(p, ignore_errors=True)


class Cli(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.mkdtemp(prefix="ss_home_")
        self.addCleanup(_rmrf, self.home)
        self.cfg = os.path.join(self.home, ".config")
        self.env = dict(os.environ, HOME=self.home, XDG_CONFIG_HOME=self.cfg)
        # bekannte Statusdatei vorbereiten
        os.makedirs(os.path.join(self.cfg, "clau"))
        doc = {"zeitstempel": "t", "rechner": "abc",
               "merkmale": {"sse4_2": False, "node": True, "ram_mb": 1024}}
        with open(os.path.join(self.cfg, "clau", "system.json"), "w") as f:
            json.dump(doc, f)

    def cli(self, *args):
        return subprocess.run([sys.executable, REPO + "/systemstatus.py"] + list(args),
                              capture_output=True, text=True, env=self.env)

    def test_erfuellt_ok(self):
        r = self.cli("erfuellt", "node")
        self.assertEqual(r.returncode, 0)

    def test_erfuellt_fehlt(self):
        r = self.cli("erfuellt", "sse4_2")
        self.assertEqual(r.returncode, 1)

    def test_erfuellt_ram_groegleich_ok(self):
        self.assertEqual(self.cli("erfuellt", "ram_mb>=1024").returncode, 0)

    def test_erfuellt_ram_groegleich_zu_groess(self):
        self.assertEqual(self.cli("erfuellt", "ram_mb>=2048").returncode, 1)

    def test_fehlt_liste(self):
        r = self.cli("fehlt", "sse4_2", "node")
        self.assertEqual(r.returncode, 0)
        self.assertIn("sse4_2", r.stdout)
        self.assertNotIn("node", r.stdout)

    def test_zeigen(self):
        r = self.cli("zeigen")
        self.assertEqual(r.returncode, 0)
        self.assertIn("SSE4.2", r.stdout)


if __name__ == "__main__":
    unittest.main(verbosity=1)
