#!/usr/bin/env python3
"""Erststart: mindestens ein Endpunkt nötig; Claude Code wird erkannt; „noch einen?“; ohne Endpunkt Ende;
python3-Verweis für Windows.  Wegwerf-HOME, Terminal über script(1).  Aufruf: python3 tests/test_erststart.py"""
import json
import os
import shutil
import stat
import subprocess
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LADEN = 'source <(sed -e "s#\\${BASH_SOURCE\\[0\\]}#%s/clau.sh#g" -e "/^load_config\\$/,\\$d" %s/clau.sh) 2>/dev/null; set +e; ' % (REPO, REPO)


class Basis(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.mkdtemp(prefix="clau-erst.")
        self.addCleanup(shutil.rmtree, self.t, ignore_errors=True)
        self.bin = os.path.join(self.t, "bin")
        os.makedirs(self.bin)
        self.prov = os.path.join(self.t, "providers.json")
        self.env = dict(os.environ, CLAU_CLAUDE="1", HOME=self.t, XDG_CONFIG_HOME=os.path.join(self.t, "config"),
                        XDG_CACHE_HOME=os.path.join(self.t, "cache"), CLAU_PROVIDERS_FILE=self.prov)
        for k in ("OWL_BASE_URL", "CLAU_SKIP_SETUP"):
            self.env.pop(k, None)

    def claude_attrappe(self):
        p = os.path.join(self.bin, "claude")
        with open(p, "w") as f:
            f.write("#!/bin/sh\nexit 0\n")
        os.chmod(p, 0o755)
        self.env["PATH"] = self.bin + ":" + os.environ["PATH"]

    def ohne_claude(self):
        # claude im Suchpfad der Umgebung gibt es auf dem Testrechner evtl. – dann verstecken
        self.env["PATH"] = ":".join(p for p in os.environ["PATH"].split(":") if not os.path.exists(os.path.join(p, "claude")))

    def lauf(self, eingabe, vorbereitung=""):
        skript = os.path.join(self.t, "lauf.sh")
        with open(skript, "w") as f:
            f.write(LADEN + vorbereitung + '_erststart_endpunkte; echo "RC=$?"')
        r = subprocess.run(["script", "-qec", "bash " + skript, "/dev/null"], input=eingabe, capture_output=True,
                           text=True, env=self.env, timeout=60)
        return r.returncode, r.stdout

    def anbieter(self):
        try:
            with open(self.prov) as f:
                return json.load(f)
        except OSError:
            return {}


class Erststart(Basis):
    def test_claude_code_erkannt_ja(self):
        self.claude_attrappe()
        rc, out = self.lauf("\n\n")           # Enter = Ja, danach Enter = nicht noch einen
        self.assertIn("Claude Code wurde auf dem System erkannt", out)
        self.assertIn("Darf es als Endpunkt", out)
        self.assertIn("Noch einen Endpunkt einrichten?", out)
        self.assertEqual(self.anbieter().get("anthropic", {}).get("modus"), "abo")
        self.assertIn("RC=0", out)

    def test_claude_code_erkannt_nein_dann_auswahl_abbrechen_beendet(self):
        self.claude_attrappe()
        rc, out = self.lauf("n\n\n")          # nein, dann Enter im Menü = abbrechen
        self.assertIn("Es muss mindestens ein KI-/LLM-Endpunkt eingerichtet werden", out)
        self.assertIn("ccclau wird beendet", out)
        self.assertNotIn("RC=0", out)
        self.assertEqual(self.anbieter(), {})

    def test_ohne_claude_code_kommt_die_auswahl(self):
        self.ohne_claude()
        rc, out = self.lauf("\n")
        if "Claude Code wurde auf dem System erkannt" in out:
            self.skipTest("claude liegt auf diesem Rechner unter ~/.local/bin")
        self.assertIn("Es muss mindestens ein KI-/LLM-Endpunkt eingerichtet werden", out)
        self.assertIn("Bitte wähle:", out)
        self.assertIn("ccclau wird beendet", out)

    def test_schon_eingerichtet_keine_frage(self):
        os.makedirs(os.path.dirname(self.prov), exist_ok=True)
        with open(self.prov, "w") as f:
            json.dump({"anthropic": {"modus": "abo"}}, f)
        rc, out = self.lauf("")
        self.assertNotIn("Endpunkt", out)
        self.assertIn("RC=0", out)

    def test_quiteque_adresse_zaehlt_als_endpunkt(self):
        self.env["OWL_BASE_URL"] = "http://10.1.2.3:7077"
        rc, out = self.lauf("")
        self.assertNotIn("Endpunkt", out)
        self.assertIn("RC=0", out)

    def test_ohne_terminal_nie_fragen(self):
        skript = os.path.join(self.t, "lauf.sh")
        with open(skript, "w") as f:
            f.write(LADEN + '_erststart_endpunkte; echo "RC=$?"')
        r = subprocess.run(["bash", skript], capture_output=True, text=True, env=self.env,
                           stdin=subprocess.DEVNULL, timeout=60)
        self.assertIn("RC=0", r.stdout)
        self.assertNotIn("Endpunkt", r.stdout)

    def test_skip_setup(self):
        self.env["CLAU_SKIP_SETUP"] = "1"
        rc, out = self.lauf("")
        self.assertIn("RC=0", out)

    def test_kein_quiteque_prompt_mehr_beim_start(self):
        self.claude_attrappe()
        rc, out = self.lauf("\n\n")
        self.assertNotIn("QuiteQue/owlAPI-Adresse", out)


class EndpunkteListe(Basis):
    def test_anthropic_nicht_eingerichtet_ist_aus(self):
        r = subprocess.run(["python3", os.path.join(REPO, "endpunkte.py"), "liste", ""], capture_output=True,
                           text=True, env=self.env, timeout=30)
        zeilen = {z.split("\t")[0]: z.split("\t") for z in r.stdout.splitlines()}
        self.assertEqual(zeilen["anthropic"][2], "aus")
        self.assertEqual(zeilen["qq"][2], "aus")
        self.assertIn("keine Adresse", zeilen["qq"][3])

    def test_status_und_anzahl(self):
        e = os.path.join(REPO, "endpunkte.py")
        aus = lambda *a: subprocess.run(["python3", e, *a], capture_output=True, text=True, env=self.env).stdout.strip()
        self.assertEqual(aus("status", ""), "leer")
        self.assertEqual(aus("status", "http://quiteque.example:7077"), "leer")
        self.assertEqual(aus("anzahl", "http://10.1.2.3:7077"), "1")
        subprocess.run(["python3", os.path.join(REPO, "providers.py"), "anthropic-abo"], env=self.env)
        self.assertEqual(aus("anzahl", "http://10.1.2.3:7077"), "2")
        self.assertEqual(aus("status", ""), "ok")


class PythonVerweis(Basis):
    def test_python_wird_zu_python3(self):
        fake = os.path.join(self.t, "fakebin")
        os.makedirs(fake)
        with open(os.path.join(fake, "python"), "w") as f:
            f.write('#!/bin/sh\nexec %s "$@"\n' % shutil.which("python3"))
        os.chmod(os.path.join(fake, "python"), 0o755)
        ziel = os.path.join(self.t, "ziel")
        # python3 soll im Suchpfad fehlen: nur das Nötigste + fake
        for n in ("bash", "env", "mkdir", "chmod", "printf", "cat"):
            os.symlink(shutil.which(n), os.path.join(fake, n))
        env = dict(self.env, PATH=fake)
        r = subprocess.run([shutil.which("bash"), os.path.join(REPO, "tools", "python_shim.sh"), ziel],
                           env=env, capture_output=True, text=True, timeout=30)
        self.assertEqual(r.returncode, 0, r.stderr)
        p = os.path.join(ziel, "python3")
        self.assertTrue(os.stat(p).st_mode & stat.S_IXUSR)
        v = subprocess.run([p, "-c", "print(1+1)"], capture_output=True, text=True, env=env)
        self.assertEqual(v.stdout.strip(), "2")

    def test_nichts_zu_tun_wenn_python3_laeuft(self):
        ziel = os.path.join(self.t, "ziel2")
        r = subprocess.run(["bash", os.path.join(REPO, "tools", "python_shim.sh"), ziel], env=self.env,
                           capture_output=True, text=True, timeout=30)
        self.assertEqual(r.returncode, 0)
        self.assertFalse(os.path.exists(os.path.join(ziel, "python3")))

    def test_ohne_python_klare_meldung(self):
        leer = os.path.join(self.t, "leer")
        os.makedirs(leer)
        os.symlink(shutil.which("bash"), os.path.join(leer, "bash"))
        r = subprocess.run([shutil.which("bash"), os.path.join(REPO, "tools", "python_shim.sh"), self.t + "/z"],
                           env=dict(self.env, PATH=leer, LOCALAPPDATA="", PROGRAMFILES=""),
                           capture_output=True, text=True, timeout=30)
        self.assertEqual(r.returncode, 1)
        self.assertIn("Python 3 nicht gefunden", r.stderr)


if __name__ == "__main__":
    unittest.main(verbosity=2)
