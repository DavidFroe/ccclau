#!/usr/bin/env python3
"""Plugin „claude“: aus = clau ohne Claude Code (pi, klare Sätze), an = wie bisher. Alles im Wegwerf-HOME ohne Netz."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class Basis(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.mkdtemp(prefix="clau-schalter.")
        self.addCleanup(shutil.rmtree, self.t, ignore_errors=True)
        self.bin = os.path.join(self.t, "bin")
        os.makedirs(self.bin)
        os.makedirs(os.path.join(self.t, "w"))
        self.programm("pi", 'echo "PI-LAUF $*"')
        # PATH ohne claude: alle Systemprogramme einzeln verlinken
        sys_bin = os.path.join(self.t, "sys")
        os.makedirs(sys_bin)
        for d in ("/usr/bin", "/bin"):
            for n in os.listdir(d):
                if n not in ("claude", "pi") and not os.path.lexists(os.path.join(sys_bin, n)):
                    os.symlink(os.path.join(d, n), os.path.join(sys_bin, n))
        self.env = {"HOME": self.t, "XDG_CONFIG_HOME": self.t + "/cfg", "XDG_CACHE_HOME": self.t + "/cache",
                    "PATH": self.bin + ":" + sys_bin, "LANG": "C.UTF-8", "TMUX_TMPDIR": self.t, "CLAU_PI_TMUX": "0",
                    "CLAU_PI_BIN": os.path.join(self.bin, "pi"), "CLAU_OFFLINE": "1", "PYTHONDONTWRITEBYTECODE": "1",
                    "CLAU_CLAUDE_BIN": ""}

    def programm(self, name, inhalt):
        p = os.path.join(self.bin, name)
        with open(p, "w") as f:
            f.write("#!/bin/sh\n%s\n" % inhalt)
        os.chmod(p, 0o755)

    def lauf(self, *args, **env):
        return subprocess.run(args, env=dict(self.env, **env), capture_output=True, text=True, timeout=120,
                              stdin=subprocess.DEVNULL, cwd=os.path.join(self.t, "w"))

    def py(self, *args, **env):
        return self.lauf(sys.executable, os.path.join(REPO, args[0]), *args[1:], **env)

    def clau(self, *args, **env):
        return self.lauf("bash", os.path.join(REPO, "clau.sh"), *args, **env)

    def wert(self):
        return self.py("claude_schalter.py", "wert").stdout.strip()


class Entscheidung(Basis):
    def test_neuer_rechner_ist_aus(self):
        self.assertEqual(self.wert(), "0")

    def test_neu_bleibt_aus_auch_wenn_claude_spaeter_da_ist(self):
        self.assertEqual(self.wert(), "0")
        self.programm("claude", "true")
        os.makedirs(self.t + "/cfg/clau", exist_ok=True)
        open(self.t + "/cfg/clau/clau.conf", "w").close()
        self.assertEqual(self.wert(), "0")

    def test_bestandsrechner_wird_eingeschaltet(self):
        self.programm("claude", "true")
        os.makedirs(self.t + "/.local/bin")
        os.symlink(os.path.join(REPO, "clau.sh"), self.t + "/.local/bin/clau")
        self.assertEqual(self.wert(), "1 neu")
        self.assertEqual(self.wert(), "1")

    def test_ausschalten_ohne_plugin_dateien(self):
        r = self.clau("--plugin-off", "claude", CLAU_CLAUDE="1")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.wert(), "0")

    def test_status_fuer_apps(self):
        r = self.clau("--claude-status")
        d = json.loads(r.stdout)
        self.assertEqual((d["an"], d["plugin_installiert"]), (False, False))
        self.assertTrue(d["kontingent_datei"].endswith("/clau/claude_kontingent.json"))


class Aus(Basis):
    def test_spawn_laeuft_mit_pi(self):
        r = self.clau("--spawn", "-p", "Sag hallo", "-m", "owl:141")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("PI-LAUF", r.stdout)
        self.assertIn("owl/141", r.stdout)

    def test_was_claude_braucht_sagt_es(self):
        self.py("rollen.py", "preset", "cc", "harness=claude", "modell=owl:141")
        for args in (("--spawn", "--preset", "cc", "-p", "x"), ("--spawn", "-m", "sonnet", "-p", "x"),
                     ("--spawn", "-m", "owl:141", "--sandbox", "-p", "x"), ("--backend", "claude", "-p", "x"), ("--doctor",)):
            r = self.clau(*args)
            self.assertNotEqual(r.returncode, 0, args)
            self.assertIn("Plugin claude", r.stdout + r.stderr, args)
        self.assertIn("nicht verfügbar", self.py("rollen.py", "presets").stdout)

    def test_mcp_spawn_verweigert_claude_preset(self):
        anfragen = [{"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                     "params": {"name": "starten", "arguments": {"preset": "cc", "auftrag": "x"}}}]
        r = subprocess.run([sys.executable, os.path.join(REPO, "clau_spawn_mcp.py")], capture_output=True, text=True, timeout=60,
                           input="".join(json.dumps(a) + "\n" for a in anfragen),
                           env=dict(self.env, CLAU_SPAWN_PRESETS_JSON=json.dumps({"cc": {"harness": "claude", "modell": "owl:141"}})))
        self.assertIn("Plugin claude", r.stdout)

    def test_bot_ohne_claude(self):
        venv = os.path.join(self.t, ".local", "share", "clau", "front", "venv", "bin")
        os.makedirs(venv)
        with open(os.path.join(venv, "nanobot"), "w") as f:
            f.write("#!/bin/sh\n")
        r = subprocess.run([sys.executable, os.path.join(REPO, "front_instanz.py"), "einrichten"], input="\narchivar\nn\n",
                           env=dict(self.env, OWL_BASE_URL="http://qq.test:7077"), capture_output=True, text=True, timeout=120)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("Bot ohne Telegram eingerichtet", r.stdout)

    def test_installation_holt_kein_claude(self):
        for name in ("opencode", "curl", "npm", "apt-get"):
            self.programm(name, 'echo "%s $*" >> "$HOME/aufrufe"; exit 1' % name)
        r = self.clau("--install")
        aus = r.stdout + r.stderr
        self.assertEqual(r.returncode, 0, aus)
        self.assertNotIn("claude-code", aus)
        self.assertIn("pi:", aus)
        self.assertEqual(self.wert(), "0")


class An(Basis):
    def test_preset_rolle_bleibt_claude(self):
        self.programm("claude", "true")
        r = self.py("rollen.py", "presets", CLAU_CLAUDE="1")
        self.assertNotIn("nicht verfügbar", r.stdout)
        r = self.clau("--claude-status", CLAU_CLAUDE="1")
        self.assertTrue(json.loads(r.stdout)["an"])

    def test_statuszeile_wird_eingemischt(self):
        ordner = os.path.join(self.t, ".local", "share", "clau", "plugins", "claude")
        os.makedirs(ordner)
        for datei, text in (("plugin.json", json.dumps({"name": "claude", "schalter": "CLAU_CLAUDE", "mcp": "m.py",
                                                         "statuszeile": "s.py"})), ("m.py", ""), ("s.py", "")):
            with open(os.path.join(ordner, datei), "w") as f:
                f.write(text)
        r = self.py("claude_schalter.py", "einstellungen", '{"hooks": {}}', CLAU_CLAUDE="1")
        d = json.loads(r.stdout)
        self.assertIn("hooks", d)
        self.assertIn("s.py", d["statusLine"]["command"])
        self.assertEqual(self.py("claude_schalter.py", "einstellungen", CLAU_CLAUDE="0").stdout.strip(), "")


if __name__ == "__main__":
    unittest.main()
