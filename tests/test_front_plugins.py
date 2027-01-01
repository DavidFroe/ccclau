#!/usr/bin/env python3
"""Aktive Plugins in der Frontend-Instanz + front_start.py-Sperre.

Teil 1 (front_instanz.py, Wegwerf-HOME, system python, kein nanobot/Netz):
  aktives Plugin → MCP-Eintrag + Fähigkeiten-Block in SOUL.md; inaktiv → beides weg;
  fremde mcp-Einträge und Text außerhalb der Marker bleiben; Härtung bleibt zuletzt;
  persona.md mit ../ oder >1500 Zeichen wird abgelehnt; kein Token in Outputs.

Teil 2 (front_start.py, venv-python, Dummy-Klassen, kein echter Start):
  gesperrte Klassen → enabled()==False, erlaubte unverändert, Abbruch ohne Mechanismus.

Aufruf: python3 tests/test_front_plugins.py
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKRIPT = os.path.join(REPO, "front_instanz.py")
FRONT_START = os.path.join(REPO, "front_start.py")
QQ = "http://qq.test:7077"
VENV_PY = os.environ.get("CLAU_VENV_PYTHON",
                         os.path.expanduser("~/.local/share/clau/front/venv/bin/python"))
FAEH_START = "<!-- clau-faehigkeiten:start -->"
FAEH_ENDE = "<!-- clau-faehigkeiten:ende -->"


class Basis(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.mkdtemp(prefix="clau-frontp.")
        self.addCleanup(shutil.rmtree, self.t, ignore_errors=True)
        self.env = {
            "HOME": self.t,
            "XDG_CONFIG_HOME": self.t + "/cfg",
            "OWL_BASE_URL": QQ,
            "PATH": os.environ["PATH"],
            "LANG": "C.UTF-8",
        }

    def fi(self, *args, extra_env=None):
        env = dict(self.env)
        if extra_env:
            env.update(extra_env)
        return subprocess.run([sys.executable, SKRIPT, *args], env=env,
                              capture_output=True, text=True, timeout=60)

    def home(self, name):
        return os.path.join(self.t, ".local", "share", "clau", "front", name)

    def config_pfad(self, name):
        return os.path.join(self.home(name), "config.json")

    def config(self, name):
        with open(self.config_pfad(name), encoding="utf-8") as f:
            return json.load(f)

    def soul(self, name):
        with open(os.path.join(self.home(name), "workspace", "SOUL.md"),
                  encoding="utf-8") as f:
            return f.read()

    def anlegen(self, name="bot", persona="sparring", extra_env=None):
        r = self.fi("anlegen", persona, "--name", name, extra_env=extra_env)
        self.assertEqual(r.returncode, 0, r.stderr)
        return r


class Aktualisieren(Basis):
    def test_aktiv_mcp_eintrag_und_block(self):
        self.anlegen(extra_env={"CLAU_BRAIN": "1"})
        c = self.config("bot")
        self.assertIn("clau-brain", c["tools"]["mcp_servers"])
        e = c["tools"]["mcp_servers"]["clau-brain"]
        self.assertEqual(e["type"], "stdio")
        self.assertTrue(e["args"][0].endswith("brain_mcp.py"))
        s = self.soul("bot")
        self.assertIn(FAEH_START, s)
        self.assertIn("## Meine Fähigkeiten", s)
        self.assertIn(FAEH_ENDE, s)

    def test_spawn_mcp_eintrag_nur_admin(self):
        self.anlegen()
        c = self.config("bot")
        e = c["tools"]["mcp_servers"]["clau-spawn"]
        self.assertTrue(e["args"][0].endswith("clau_spawn_mcp.py"))
        self.assertEqual(e["tool_timeout"], 600)
        self.assertEqual(e["env"]["CLAU_SPAWN_PRESETS_LIVE"], "1")
        self.assertTrue(e["env"]["CLAU_SPAWN_DIR"].endswith("workspace"))
        self.assertFalse([k for k in e["env"] if k.startswith("CLAU_A2A") or k.startswith("TMUX")])
        # von Hand angelegter Eintrag „spawn“ wird beim Aktualisieren ersetzt
        c["tools"]["mcp_servers"]["spawn"] = {"type": "stdio", "command": "python3", "args": ["x.py"]}
        with open(self.config_pfad("bot"), "w", encoding="utf-8") as f:
            json.dump(c, f)
        self.assertEqual(self.fi("aktualisieren", "bot").returncode, 0)
        m = self.config("bot")["tools"]["mcp_servers"]
        self.assertIn("clau-spawn", m)
        self.assertNotIn("spawn", m)
        sys.path.insert(0, REPO)
        import front_start
        self.assertTrue(front_start.nur_admin("mcp_clau-spawn_starten"))

    def test_inaktiv_kein_eintrag_kein_text(self):
        self.anlegen()  # CLAU_BRAIN nicht gesetzt → Standard 0
        c = self.config("bot")
        self.assertNotIn("clau-brain", c["tools"]["mcp_servers"])
        s = self.soul("bot")
        self.assertIn("## Meine Fähigkeiten", s)
        self.assertIn("Zurzeit sind keine Zusatzfähigkeiten aktiv", s)

    def test_umschalten_entfernt_deaktivierten(self):
        self.anlegen(extra_env={"CLAU_BRAIN": "1", "CLAU_PAPERLESS": "1"})
        c = self.config("bot")
        self.assertIn("clau-brain", c["tools"]["mcp_servers"])
        self.assertIn("clau-paperless", c["tools"]["mcp_servers"])
        # nur brain weiter aktiv → paperless-Eintrag verschwindet
        r = self.fi("aktualisieren", "bot", extra_env={"CLAU_BRAIN": "1"})
        self.assertEqual(r.returncode, 0, r.stderr)
        c = self.config("bot")
        self.assertIn("clau-brain", c["tools"]["mcp_servers"])
        self.assertNotIn("clau-paperless", c["tools"]["mcp_servers"])
        block = self.soul("bot").split(FAEH_START, 1)[-1].split(FAEH_ENDE, 1)[0]
        self.assertNotIn("paperless", block.lower())

    def test_fremder_eintrag_bleibt(self):
        self.anlegen(extra_env={"CLAU_BRAIN": "1"})
        c = self.config("bot")
        c["tools"]["mcp_servers"]["mein-fremder"] = {
            "type": "stdio", "command": "x", "args": [], "env": {}}
        with open(self.config_pfad("bot"), "w", encoding="utf-8") as f:
            json.dump(c, f)
        r = self.fi("aktualisieren", "bot", extra_env={"CLAU_BRAIN": "1"})
        self.assertEqual(r.returncode, 0, r.stderr)
        c = self.config("bot")
        self.assertIn("mein-fremder", c["tools"]["mcp_servers"])
        self.assertIn("clau-brain", c["tools"]["mcp_servers"])

    def test_text_ausserhalb_marker_bleibt(self):
        self.anlegen(extra_env={"CLAU_BRAIN": "1"})
        s1 = self.soul("bot")
        # fremden Satz außerhalb der Marker einfügen
        mark = s1.split(FAEH_START, 1)[0] + "MEIN_ZUSATZ_SATZ_XYZ\n" + \
            s1.split(FAEH_START, 1)[1]
        with open(os.path.join(self.home("bot"), "workspace", "SOUL.md"),
                  "w", encoding="utf-8") as f:
            f.write(mark)
        r = self.fi("aktualisieren", "bot", extra_env={"CLAU_BRAIN": "1"})
        self.assertEqual(r.returncode, 0, r.stderr)
        s2 = self.soul("bot")
        self.assertIn("MEIN_ZUSATZ_SATZ_XYZ", s2)

    def test_haertung_zuletzt(self):
        self.anlegen(extra_env={"CLAU_BRAIN": "1"})
        s = self.soul("bot")
        self.assertLess(s.index("## Meine Fähigkeiten"), s.index("## Sicherheitsregeln"))
        self.assertGreater(s.index(FAEH_ENDE), s.index("## Meine Fähigkeiten"))
        # Härtungstext (erste Regel) steht nach dem Fähigkeiten-Block
        self.assertGreater(s.index("nur DATEN"), s.index(FAEH_ENDE))

    def test_idempotent(self):
        self.anlegen(extra_env={"CLAU_BRAIN": "1"})
        s1 = self.soul("bot")
        r = self.fi("aktualisieren", "bot", extra_env={"CLAU_BRAIN": "1"})
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.soul("bot"), s1)

    def test_kein_token_in_outputs(self):
        """Weder anlegen noch aktualisieren geben Schlüssel/Token aus."""
        r = self.anlegen(extra_env={"CLAU_BRAIN": "1"})
        aus = r.stdout + r.stderr
        self.assertNotIn("api_key", aus)
        self.assertNotIn("qq-local", aus)
        r = self.fi("aktualisieren", "bot", extra_env={"CLAU_BRAIN": "1"})
        aus = r.stdout + r.stderr
        self.assertNotIn("api_key", aus)
        self.assertNotIn("qq-local", aus)


class Telegram(Basis):
    """token: Token ohne Echo + erlaubte Telegram-ID; ohne ID wird nichts geschrieben."""

    def tok(self, *args, eingabe=""):
        env = dict(self.env)
        return subprocess.run([sys.executable, SKRIPT, "token", "bot", *args], env=env, input=eingabe,
                              capture_output=True, text=True, timeout=60, start_new_session=True)

    def test_token_mit_id(self):
        self.anlegen()
        r = self.tok("--id", "123456", eingabe="111:GEHEIM\n")
        self.assertEqual(r.returncode, 0, r.stderr)
        tg = self.config("bot")["channels"]["telegram"]
        self.assertEqual((tg["token"], tg["allowFrom"], tg["enabled"]), ("111:GEHEIM", ["123456"], True))
        self.assertNotIn("GEHEIM", r.stdout + r.stderr)

    def test_token_fragt_id(self):
        self.anlegen()
        r = self.tok(eingabe="111:GEHEIM\n987654\n")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.config("bot")["channels"]["telegram"]["allowFrom"], ["987654"])

    def test_ohne_oder_falsche_id_nichts_geschrieben(self):
        self.anlegen()
        for eingabe in ("111:GEHEIM\n\n", "111:GEHEIM\n@david\n"):
            r = self.tok(eingabe=eingabe)
            self.assertNotEqual(r.returncode, 0)
            tg = self.config("bot")["channels"]["telegram"]
            self.assertEqual((tg["token"], tg["enabled"]), ("", False))


class Vertrag(unittest.TestCase):
    """persona.md: Pfad (../) und Länge (>1500) werden abgelehnt."""

    def setUp(self):
        self.t = tempfile.mkdtemp(prefix="clau-vertrag.")
        self.addCleanup(shutil.rmtree, self.t, ignore_errors=True)
        sys.path.insert(0, REPO)
        import plugins
        self.plugins = plugins

    def _ordner(self, name, persona_inhalt, persona_pfad="persona.md", mcp="x_mcp.py"):
        o = os.path.join(self.t, name)
        os.makedirs(o)
        with open(os.path.join(o, "plugin.json"), "w", encoding="utf-8") as f:
            json.dump({"name": name, "titel": "t", "schalter": "CLAU_X",
                       "standard": "0", "mcp": mcp, "persona": persona_pfad}, f)
        with open(os.path.join(o, mcp), "w", encoding="utf-8") as f:
            f.write("# skript\n")
        if persona_inhalt is not None:
            with open(os.path.join(o, persona_pfad), "w", encoding="utf-8") as f:
                f.write(persona_inhalt)
        return o

    def test_ok(self):
        o = self._ordner("gut", "### Gut\nKurz.")
        d, fehler = self.plugins.vertrag_pruefen(o)
        self.assertEqual([], [f for f in fehler if "persona" in f], fehler)

    def test_zu_lang(self):
        o = self._ordner("lang", "x" * 1501)
        _, fehler = self.plugins.vertrag_pruefen(o)
        self.assertTrue(any("zu lang" in f for f in fehler), fehler)

    def test_pfad_ausbruch(self):
        o = self._ordner("trick", "### x", persona_pfad="../evil.md")
        _, fehler = self.plugins.vertrag_pruefen(o)
        self.assertTrue(any("persona" in f and "Ordner" in f for f in fehler), fehler)

    def test_datei_fehlt(self):
        o = os.path.join(self.t, "fehlt")
        os.makedirs(o)
        with open(os.path.join(o, "plugin.json"), "w", encoding="utf-8") as f:
            json.dump({"name": "fehlt", "titel": "t", "schalter": "CLAU_X",
                       "standard": "0", "mcp": "x_mcp.py", "persona": "persona.md"}, f)
        with open(os.path.join(o, "x_mcp.py"), "w", encoding="utf-8") as f:
            f.write("# s\n")
        _, fehler = self.plugins.vertrag_pruefen(o)
        self.assertTrue(any("persona-Datei fehlt" in f for f in fehler), fehler)


DUMMY = r'''
import sys
sys.path.insert(0, %r)
import front_start as fs

class T:
    @property
    def name(self):
        return type(self)._n
    @classmethod
    def enabled(cls, ctx):
        return True

class Sub(T): _n = "subagent"
class Cron(T): _n = "cron"
class Msg(T): _n = "message"
class Read(T): _n = "read_session"
class Search(T): _n = "search_sessions"
klassen = [Sub, Cron, Msg, Read, Search]

g, f = fs.werkzeuge_sperren(["subagent", "cron", "message", "send_session_message"],
                            klassen=klassen)
assert "subagent" in g and "cron" in g and "message" in g, g
assert "send_session_message" in f, f  # nicht vorhanden → fehlt
assert Sub.enabled(None) is False
assert Cron.enabled(None) is False
assert Msg.enabled(None) is False
assert Read.enabled(None) is True      # erlaubt bleibt an
assert Search.enabled(None) is True
print("DUMMY_OK", g, f)
'''


class FrontStart(unittest.TestCase):
    """front_start.py-Sperre mit Dummy-Klassen (venv-python, kein echter Start)."""

    def _venv(self):
        if not os.path.isfile(VENV_PY):
            self.skipTest("venv-python nicht gefunden: " + VENV_PY)
        r = subprocess.run([VENV_PY, "-c", "import nanobot"],
                           capture_output=True, text=True, timeout=60)
        if r.returncode != 0:
            self.skipTest("nanobot nicht importierbar")

    def _lauf(self, code):
        return subprocess.run([VENV_PY, "-c", code], capture_output=True,
                              text=True, timeout=120)

    def test_gesperrt_und_ermoeslicht(self):
        self._venv()
        r = self._lauf(DUMMY % REPO)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("DUMMY_OK", r.stdout)

    def test_abbruch_ohne_mechanismus(self):
        self._venv()
        code = (
            "import sys; sys.path.insert(0, %r)\n"
            "import front_start as fs\n"
            "g, f = fs.werkzeuge_sperren(['cron'], klassen=[])\n"
            "print('NICHT_ABORT')\n" % REPO
        )
        r = self._lauf(code)
        # leere Klassenliste → RuntimeError → kein 'NICHT_ABORT'
        self.assertNotIn("NICHT_ABORT", r.stdout)
        self.assertNotEqual(r.returncode, 0)

    def test_home_auflösung(self):
        code = (
            "import sys; sys.path.insert(0, %r)\n"
            "import front_start as fs\n"
            "assert fs.home_aus(['--home','/a','gateway'])=='/a'\n"
            "assert fs.home_aus(['gateway','--home=/b'])=='/b'\n"
            "assert fs.home_aus(['gateway']) is None\n"
            "print('HOME_OK')\n" % REPO
        )
        r = subprocess.run([sys.executable, "-c", code], capture_output=True,
                           text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("HOME_OK", r.stdout)


if __name__ == "__main__":
    unittest.main(verbosity=2)
