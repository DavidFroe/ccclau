#!/usr/bin/env python3
"""Globale Konfiguration (~/.config/clau/clau.conf) neben der .clau.conf im Ordner.   Aufruf: python3 tests/test_globalconf.py

Läuft in einem Wegwerf-HOME mit dem echten clau.sh (Funktionen daraus herausgeschnitten, da clau.sh beim Einlesen startet).
"""
import os
import pty
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)
import clau_conf  # noqa: E402

FUNKTIONEN = ("_conf_q", "_conf_werte", "_dir_ueberschreibungen", "_global_snapshot", "_global_conf_laden", "_global_conf_schreiben", "save_config", "_conf_fallback_file",
              "_endpoints_abfragen")


def kopf():
    """Variablen und Funktionen aus dem echten clau.sh, ohne es zu starten."""
    with open(REPO + "/clau.sh", encoding="utf-8") as f:
        src = f.read().splitlines()
    teile = []
    start = next(i for i, z in enumerate(src) if z.startswith("CLAU_GLOBAL_CONF="))
    ende = next(i for i, z in enumerate(src) if z.startswith("_global_conf_laden 1"))
    teile.append("\n".join(src[start:ende]))
    for name in FUNKTIONEN:
        a = next(i for i, z in enumerate(src) if z.startswith(name + "() {"))
        b = next(i for i in range(a, len(src)) if src[i] == "}")
        teile.append("\n".join(src[a:b + 1]))
    return "set -euo pipefail\n" + "\n".join(teile) + "\n"


class Basis(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.mkdtemp(prefix="clau-global.")
        self.addCleanup(shutil.rmtree, self.t, ignore_errors=True)
        self.proj = self.t + "/proj"
        os.makedirs(self.proj)
        self.glob = self.t + "/cfg/clau/clau.conf"
        self.env = {"HOME": self.t, "PATH": os.environ["PATH"], "XDG_CONFIG_HOME": self.t + "/cfg", "LANG": "C.UTF-8"}

    def bash(self, skript, env=None):
        e = dict(self.env, **(env or {}))
        r = subprocess.run(["bash", "-c", kopf() + skript], cwd=self.proj, env=e, capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr[-1500:])
        return r.stdout

    def lies(self, pfad):
        with open(pfad, encoding="utf-8") as f:
            return f.read()


class Aufteilung(Basis):
    def test_save_trennt_global_und_ordner(self):
        self.bash('CONFIG_FILE=.clau.conf; CLAU_MODEL=owl:137; CLAU_SESSION_ID=abc; CLAU_INTERACTION_LEVEL=0\n'
                  'CLAU_QQ_USER=master; CLAU_API_TOKEN=\'g"e$h`eim\'; OWL_BASE_URL=http://qq.test:7077; save_config')
        ordner, glob = self.lies(self.proj + "/.clau.conf"), self.lies(self.glob)
        self.assertIn('CLAU_MODEL="owl:137"', ordner)
        self.assertIn('CLAU_SESSION_ID="abc"', ordner)
        for g in ("CLAU_QQ_USER", "CLAU_API_TOKEN", "OWL_BASE_URL", "CLAU_PAPERLESS_URL"):
            self.assertNotIn(g + "=", ordner)
        self.assertIn('CLAU_QQ_USER="master"', glob)
        self.assertIn('OWL_BASE_URL="http://qq.test:7077"', glob)
        self.assertNotIn("CLAU_MODEL=", glob)
        self.assertEqual(stat.S_IMODE(os.stat(self.glob).st_mode), 0o600)
        self.assertEqual(clau_conf.lesen(self.glob)["CLAU_API_TOKEN"], 'g"e$h`eim')     # Rundlauf bash -> python

    def test_platzhalter_wird_nie_gespeichert(self):
        self.bash('CONFIG_FILE=.clau.conf; CLAU_MODEL=owl:137; CLAU_SESSION_ID=; CLAU_INTERACTION_LEVEL=0\n'
                  'OWL_BASE_URL="$CLAU_QQ_PLATZHALTER"; CLAU_QQ_USER=ccclau; save_config')
        self.assertNotIn("OWL_BASE_URL", self.lies(self.glob))

    def test_parallele_sitzung_ueberschreibt_nichts_mit_altem_stand(self):
        self.bash('CLAU_QQ_USER=ccclau; CLAU_API_TOKEN=alt; _global_conf_schreiben')
        # Sitzung A lädt und ändert den Token
        self.bash('_global_conf_laden; _global_snapshot; CLAU_API_TOKEN=neu; _global_conf_schreiben')
        # Sitzung B hat vor As Speichern geladen (Stand: Token "alt") und ändert nur den Benutzer
        self.bash('CLAU_QQ_USER=ccclau; CLAU_API_TOKEN=alt; _global_snapshot; CLAU_QQ_USER=master; _global_conf_schreiben')
        d = clau_conf.lesen(self.glob)
        self.assertEqual(d["CLAU_QQ_USER"], "master")
        self.assertEqual(d["CLAU_API_TOKEN"], "neu")

    def test_echte_ordner_ueberschreibung_bleibt_kopie_fliegt_raus(self):
        os.makedirs(os.path.dirname(self.glob))
        with open(self.glob, "w") as f:
            f.write('CLAU_QQ_USER="global"\nCLAU_LIST_MAX="50"\n')
        with open(self.proj + "/.clau.conf", "w") as f:
            f.write('CLAU_MODEL="owl:137"\nCLAU_QQ_USER="global"\nCLAU_LIST_MAX="10"\nCLAU_OWL_BYPASS="0"\n')
        self.bash('CONFIG_FILE=.clau.conf; _global_conf_laden; source ./.clau.conf; CLAU_SESSION_ID=; CLAU_INTERACTION_LEVEL=0; save_config')
        ordner = self.lies(self.proj + "/.clau.conf")
        self.assertNotIn("CLAU_QQ_USER", ordner)                        # nur Kopie des globalen Werts
        self.assertIn('CLAU_LIST_MAX="10"', ordner)                     # weicht ab: bleibt
        self.assertIn('CLAU_OWL_BYPASS="0"', ordner)                    # global nicht gesetzt: bleibt

    def test_platzhalter_in_ordner_conf_ist_keine_ueberschreibung(self):
        """Alte Ordner-Config mit Platzhalter-Adresse darf die echte globale Adresse nicht verdecken
        (sonst fragt clau bei jedem Start erneut nach der QuiteQue-Adresse)."""
        os.makedirs(os.path.dirname(self.glob))
        with open(self.glob, "w") as f:
            f.write('OWL_BASE_URL="http://203.0.113.7:7077"\n')
        with open(self.proj + "/.clau.conf", "w") as f:
            f.write('CLAU_MODEL="owl:137"\nOWL_BASE_URL="http://quiteque.example:7077"\n')
        self.bash('CONFIG_FILE=.clau.conf; _global_conf_laden; source ./.clau.conf; CLAU_SESSION_ID=; CLAU_INTERACTION_LEVEL=0; save_config')
        self.assertNotIn("OWL_BASE_URL", self.lies(self.proj + "/.clau.conf"))
        self.assertIn('OWL_BASE_URL="http://203.0.113.7:7077"', self.lies(self.glob))


class Laden(Basis):
    def test_reihenfolge_ordner_vor_global_und_umgebung_vor_allem(self):
        os.makedirs(os.path.dirname(self.glob))
        with open(self.glob, "w") as f:
            f.write('CLAU_QQ_USER="global"\nCLAU_MODEL_FAVS="1 2"\nOWL_BASE_URL="http://aus-datei.test:1"\n')
        out = self.bash('_global_conf_laden 1; echo "$CLAU_QQ_USER|$CLAU_MODEL_FAVS|$OWL_BASE_URL"',
                        env={"CLAU_QQ_USER": "env"})
        self.assertEqual(out.strip(), "env|1 2|http://aus-datei.test:1")

    def test_platzhalter_aus_ordner_conf_verdeckt_globale_adresse_nicht(self):
        os.makedirs(os.path.dirname(self.glob))
        with open(self.glob, "w") as f:
            f.write('OWL_BASE_URL="http://203.0.113.7:7077"\n')
        with open(self.proj + "/.clau.conf", "w") as f:
            f.write('CLAU_MODEL="owl:137"\nOWL_BASE_URL="http://quiteque.example:7077"\n')
        with open(REPO + "/clau.sh", encoding="utf-8") as f:
            src = f.read().splitlines()
        a = next(i for i, z in enumerate(src) if z.startswith("load_config() {"))
        b = next(i for i in range(a, len(src)) if src[i] == "}")
        lc = "\n".join(src[a:b + 1])
        out = self.bash(lc + '\nCONFIG_FILE=.clau.conf; CLAU_ENV_OVERRIDES=(); _global_conf_laden 1; OWL_BASE_URL="${OWL_BASE_URL:-$CLAU_QQ_PLATZHALTER}"\n'
                        'CLAU_DIR=/nonexistent; CLAU_MODEL=x; _header_wert() { printf "%s" "$1"; }; _name_sauber() { printf "%s" "$1"; }\n'
                        'load_config >/dev/null 2>&1 || true; echo "$OWL_BASE_URL"')
        self.assertEqual(out.strip().splitlines()[-1], "http://203.0.113.7:7077")

    def test_migration_aus_alter_ordner_conf_per_hilfe(self):
        with open(self.proj + "/.clau.conf", "w") as f:
            f.write('CLAU_UPDATE_CHECK=0\nCLAU_MODEL="owl:137"\nCLAU_QQ_USER="master"\nCLAU_PAPERLESS_URL="http://p.test:8010"\n')
        env = dict(self.env, CLAU_UPDATE_CHECK="0")
        r = subprocess.run(["bash", REPO + "/clau.sh", "--help"], cwd=self.proj, env=env, capture_output=True, text=True, timeout=120)
        self.assertEqual(r.returncode, 0, r.stderr[-800:])
        d = clau_conf.lesen(self.glob)
        self.assertEqual(d.get("CLAU_QQ_USER"), "master")
        self.assertEqual(d.get("CLAU_PAPERLESS_URL"), "http://p.test:8010")
        self.assertNotIn("OWL_BASE_URL", d)
        self.assertEqual(stat.S_IMODE(os.stat(self.glob).st_mode), 0o600)
        self.assertIn('CLAU_MODEL="owl:137"', self.lies(self.proj + "/.clau.conf"))        # Ordner-Datei bleibt unangetastet


class Adresse(Basis):
    def pty_lauf(self, eingabe, env=None, args=("--setup-endpoints",)):
        master, slave = pty.openpty()
        os.write(master, eingabe)
        e = dict(self.env, **(env or {}))
        r = subprocess.run(["bash", REPO + "/clau.sh", *args], stdin=slave, stdout=slave, stderr=slave, cwd=self.proj, env=e, timeout=60)
        os.close(slave)
        self.assertEqual(r.returncode, 0)
        os.close(master)

    def test_abfrage_speichert_adresse(self):
        self.pty_lauf(b"http://qq.test:7077/\nj\n")   # „j“: Trotzdem speichern (Adresse antwortet nie)
        self.assertEqual(clau_conf.lesen(self.glob)["OWL_BASE_URL"], "http://qq.test:7077")

    def test_abfrage_lehnt_unsinn_ab(self):
        self.pty_lauf(b"keine url\nkeine url\nkeine url\n")   # drei Versuche, dann Ende
        self.assertFalse(os.path.exists(self.glob) and "OWL_BASE_URL" in self.lies(self.glob))

    def test_ohne_terminal_wird_nie_gefragt(self):
        r = subprocess.run(["bash", REPO + "/clau.sh", "--setup-endpoints"], stdin=subprocess.DEVNULL, capture_output=True,
                           cwd=self.proj, env=self.env, timeout=60, text=True)
        self.assertEqual(r.returncode, 0)
        self.assertNotIn("OWL_BASE_URL", self.lies(self.glob) if os.path.exists(self.glob) else "")

    def test_python_leser_findet_adresse(self):
        os.makedirs(os.path.dirname(self.glob))
        with open(self.glob, "w") as f:
            f.write('OWL_BASE_URL="http://qq.test:7077"\n')
        r = subprocess.run([sys.executable, "-c", "import clau_conf; print(clau_conf.qq_url())"], cwd=REPO, text=True,
                           capture_output=True, env=dict(self.env, PYTHONPATH=REPO))
        self.assertEqual(r.stdout.strip(), "http://qq.test:7077")
        r = subprocess.run([sys.executable, "-c", "import clau_conf; print(clau_conf.qq_url())"], cwd=REPO, text=True,
                           capture_output=True, env=dict(self.env, PYTHONPATH=REPO, XDG_CONFIG_HOME=self.t + "/leer"))
        self.assertEqual(r.stdout.strip(), clau_conf.PLATZHALTER_QQ)


if __name__ == "__main__":
    unittest.main(verbosity=2)
