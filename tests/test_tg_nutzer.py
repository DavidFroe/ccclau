#!/usr/bin/env python3
"""tg_nutzer.py + Menü: erlaubte Telegram-Nutzer für „Telegram / Handy“ und persönliche Bots.
Wegwerf-HOME, kein Netz (absender wird nur ohne Token geprüft).
Aufruf: python3 tests/test_tg_nutzer.py
"""
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TN = os.path.join(REPO, "tg_nutzer.py")


class Basis(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.mkdtemp(prefix="clau-tgn.")
        self.addCleanup(shutil.rmtree, self.t, ignore_errors=True)
        self.env = {"HOME": self.t, "XDG_CONFIG_HOME": self.t + "/cfg", "PATH": os.environ["PATH"],
                    "LANG": "C.UTF-8", "LC_ALL": "C.UTF-8"}
        self.conf = self.t + "/cfg/clau/telegram.conf"
        os.makedirs(os.path.dirname(self.conf))
        with open(self.conf, "w") as f:
            f.write('CLAU_TG_BOT_TOKEN="123:GEHEIM"\nCLAU_TG_ALLOWED_USER="111"\n')
        self.bot = self.t + "/.local/share/clau/front/mbot/config.json"
        os.makedirs(os.path.dirname(self.bot))
        with open(self.bot, "w") as f:
            json.dump({"channels": {"telegram": {"token": "456:GEHEIM", "allowFrom": ["222"]}}}, f)

    def tn(self, *a):
        return subprocess.run([sys.executable, TN, *a], env=self.env, capture_output=True, text=True, timeout=30)


class Handy(Basis):
    def test_hinzufuegen_entfernen_mit_namen(self):
        self.assertEqual(self.tn("liste", "handy").stdout, "111\t\n")
        r = self.tn("hinzufuegen", "handy", "333", "Anna", "B.")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.tn("liste", "handy").stdout, "111\t\n333\tAnna B.\n")
        with open(self.conf) as f:
            text = f.read()
        self.assertIn('CLAU_TG_ALLOWED_USER="111,333"', text)
        self.assertIn('CLAU_TG_BOT_TOKEN="123:GEHEIM"', text)          # Rest bleibt
        self.assertEqual(stat.S_IMODE(os.stat(self.conf).st_mode), 0o600)
        self.assertEqual(self.tn("entfernen", "handy", "111").returncode, 0)
        self.assertEqual(self.tn("liste", "handy").stdout, "333\tAnna B.\n")

    def test_keine_zahl_abgelehnt(self):
        r = self.tn("hinzufuegen", "handy", "@anna")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("Zahl", r.stderr)

    def test_menue(self):
        # clau-Funktion direkt: 1) hinzufügen, dann 0) zurück
        skript = ('source <(sed -n "/^_tg_nutzer_menu() {/,/^}/p" %s/clau.sh); CLAU_DIR=%s; '
                  'CLAU_TG_CONF=%s; _tg_nutzer_menu handy' % (REPO, REPO, self.conf))
        r = subprocess.run(["bash", "-c", skript], input="1\n444\nBernd\n0\n", env=self.env,
                           capture_output=True, text=True, timeout=30)
        self.assertIn("111", r.stdout)
        self.assertIn("@userinfobot", r.stdout)
        self.assertIn("✅ erlaubt: 444 (Bernd)", r.stdout)
        # entfernen per Nummer: Liste ist 1. 111, 2. 444 → "2" entfernt Bernd
        r = subprocess.run(["bash", "-c", skript], input="3\n2\n0\n", env=self.env,
                           capture_output=True, text=True, timeout=30)
        self.assertIn(" 2. Bernd", r.stdout)
        self.assertIn("✅ entfernt: 444", r.stdout)
        self.assertNotIn("GEHEIM", r.stdout + r.stderr)


class Bot(Basis):
    def test_bot_hinzufuegen_entfernen(self):
        self.assertEqual(self.tn("hinzufuegen", "bot:mbot", "555", "Carla").returncode, 0)
        with open(self.bot) as f:
            cfg = json.load(f)
        self.assertEqual(cfg["channels"]["telegram"]["allowFrom"], ["222", "555"])
        self.assertNotIn("clau", cfg)                                  # nanobot lehnt fremde Felder ab
        with open(os.path.join(os.path.dirname(self.bot), "clau.json")) as f:
            self.assertEqual(json.load(f)["nutzer_namen"], {"555": "Carla"})
        self.assertEqual(cfg["channels"]["telegram"]["token"], "456:GEHEIM")
        self.assertEqual(self.tn("entfernen", "bot:mbot", "555").returncode, 0)
        with open(self.bot) as f:
            cfg = json.load(f)
        self.assertEqual(cfg["channels"]["telegram"]["allowFrom"], ["222"])

    def test_benutzername_nur_beim_bot(self):
        r = self.tn("hinzufuegen", "bot:mbot", "@Wil_A_L_179", "Wilfried")
        self.assertEqual(r.returncode, 0, r.stderr)
        with open(self.bot) as f:
            self.assertIn("Wil_A_L_179", json.load(f)["channels"]["telegram"]["allowFrom"])
        r = self.tn("hinzufuegen", "handy", "@Wil_A_L_179")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("userinfobot", r.stderr)

    def test_rollen(self):
        meta = os.path.join(os.path.dirname(self.bot), "clau.json")
        # alte Einrichtung ohne "admins": erster Eintrag (Besitzer) gilt als Admin
        self.assertEqual(self.tn("rollen", "bot:mbot").stdout, "222\tadmin\n")
        self.assertEqual(self.tn("hinzufuegen", "bot:mbot", "555", "Carla").returncode, 0)
        self.assertEqual(self.tn("rollen", "bot:mbot").stdout, "222\tadmin\n555\tnutzer\n")
        with open(meta) as f:
            self.assertEqual(json.load(f)["admins"], ["222"])               # festgeschrieben
        r = self.tn("rolle", "bot:mbot", "222", "nutzer")
        self.assertNotEqual(r.returncode, 0)                               # einziger Admin bleibt
        self.assertIn("einzige Admin", r.stderr)
        self.assertNotEqual(self.tn("entfernen", "bot:mbot", "222").returncode, 0)
        self.assertEqual(self.tn("rolle", "bot:mbot", "555", "admin").returncode, 0)
        self.assertEqual(self.tn("rolle", "bot:mbot", "222", "nutzer").returncode, 0)
        self.assertEqual(self.tn("rollen", "bot:mbot").stdout, "222\tnutzer\n555\tadmin\n")
        self.assertNotEqual(self.tn("rolle", "bot:mbot", "999", "admin").returncode, 0)   # nicht freigeschaltet
        self.assertNotEqual(self.tn("rollen", "handy").returncode, 0)

    def test_menue_rolle_umschalten(self):
        self.assertEqual(self.tn("hinzufuegen", "bot:mbot", "555", "Carla").returncode, 0)
        skript = ('source <(sed -n "/^_tg_nutzer_menu() {/,/^}/p" %s/clau.sh); CLAU_DIR=%s; '
                  'CLAU_TG_CONF=%s; _tg_nutzer_menu bot:mbot' % (REPO, REPO, self.conf))
        r = subprocess.run(["bash", "-c", skript], input="4\n2\n0\n", env=self.env,
                           capture_output=True, text=True, timeout=30)
        self.assertIn("Admin", r.stdout)
        self.assertIn("✅ 555 (Carla) ist jetzt Admin", r.stdout)
        self.assertEqual(self.tn("rollen", "bot:mbot").stdout, "222\tadmin\n555\tadmin\n")

    def test_ungueltiger_botname(self):
        self.assertNotEqual(self.tn("liste", "bot:../x").returncode, 0)


if __name__ == "__main__":
    unittest.main()
