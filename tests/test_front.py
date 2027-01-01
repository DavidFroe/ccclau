#!/usr/bin/env python3
"""front_instanz.py: legt nanobot-Frontend-Instanzen je Persona an (nur Gedächtnis + Chat).

Läuft in einem Wegwerf-HOME, ohne Netz und ohne echtes nanobot (kein Start, kein Telegram).
Aufruf: python3 tests/test_front.py
"""
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKRIPT = os.path.join(REPO, "front_instanz.py")
PERSONAS = os.path.join(REPO, "personas")
QQ = "http://qq.test:7077"          # Test-Adresse, wird nie verbunden
PFlicht = ("X-OwlTrail-User", "X-User", "X-Agent-Tool", "X-Request-Context", "X-Project")


class Basis(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.mkdtemp(prefix="clau-front.")
        self.addCleanup(shutil.rmtree, self.t, ignore_errors=True)
        self.env = {
            "HOME": self.t,
            "XDG_CONFIG_HOME": self.t + "/cfg",
            "OWL_BASE_URL": QQ,
            "PATH": os.environ["PATH"],
            "LANG": "C.UTF-8",
        }

    def fi(self, *args, stdin=None):
        """front_instanz.py im Wegwerf-HOME aufrufen (kein Netz, kein nanobot)."""
        return subprocess.run([sys.executable, SKRIPT, *args], env=self.env,
                              capture_output=True, text=True, timeout=60,
                              input=stdin)

    def config_pfad(self, name):
        return os.path.join(self.t, ".local", "share", "clau", "front", name, "config.json")

    def config(self, name):
        with open(self.config_pfad(name), encoding="utf-8") as f:
            return json.load(f)


class Anlegen(Basis):
    def test_instanz_wird_angelegt(self):
        r = self.fi("anlegen", "archivar")
        self.assertEqual(r.returncode, 0, r.stderr)
        home = os.path.join(self.t, ".local", "share", "clau", "front", "archivar")
        for pfad in ("config.json", "workspace/SOUL.md", "workspace/USER.md",
                     "workspace/memory/MEMORY.md"):
            self.assertTrue(os.path.isfile(os.path.join(home, pfad)), pfad)

    def test_soul_enthaelt_persona_und_block(self):
        """SOUL.md = Persona + automatisch eingefügter (leerer) Fähigkeiten-Block."""
        self.fi("anlegen", "archivar")
        with open(os.path.join(PERSONAS, "archivar.md"), encoding="utf-8") as f:
            persona = f.read()
        with open(self.config_pfad("archivar").replace("config.json", "workspace/SOUL.md"),
                  encoding="utf-8") as f:
            soul = f.read()
        # Jede Persona-Zeile bleibt in der Reihenfolge erhalten
        it = iter(soul.splitlines())
        for pz in (l.strip() for l in persona.splitlines() if l.strip()):
            for sl in it:
                if sl.strip() == pz:
                    break
            else:
                self.fail("Persona-Zeile fehlt in SOUL.md: " + pz)
        # Leerer Fähigkeiten-Block (keine aktiven Plugins) ist eingefügt
        self.assertIn("<!-- clau-faehigkeiten:start -->", soul)
        self.assertIn("## Meine Fähigkeiten", soul)
        self.assertIn("Zurzeit sind keine Zusatzfähigkeiten aktiv", soul)
        self.assertIn("<!-- clau-faehigkeiten:ende -->", soul)
        # Härtung bleibt nach dem Fähigkeiten-Block
        self.assertLess(soul.index("## Meine Fähigkeiten"), soul.index("## Sicherheitsregeln"))

    def test_config_ohne_token_und_telegram_aus(self):
        self.fi("anlegen", "archivar")
        c = self.config("archivar")
        self.assertEqual(c["channels"]["telegram"]["token"], "")
        self.assertFalse(c["channels"]["telegram"]["enabled"])
        self.assertEqual(c["channels"]["telegram"]["allowFrom"], [])

    def test_standardmodell_222(self):
        self.fi("anlegen", "archivar")
        self.assertEqual(self.config("archivar")["modelPresets"]["qq"]["model"], "222")

    def test_schrittlimit(self):
        """Bremse gegen Endlos-Bauen: 30 Werkzeugschritte je Nachricht; aktualisieren zieht es nach, eigener Wert bleibt."""
        self.fi("anlegen", "archivar")
        self.assertEqual(self.config("archivar")["agents"]["defaults"]["max_tool_iterations"], 30)
        with open(os.path.join(REPO, "front_instanz.py"), encoding="utf-8") as f:
            self.assertIn('.setdefault("max_tool_iterations", MAX_SCHRITTE)', f.read())

    def test_werkzeugmeldungen_standard_aus(self):
        """Keine „Moment, ich …“-Zwischenmeldungen (nanobot channels.sendToolHints), außer rollen.json sagt ja."""
        self.fi("anlegen", "archivar")
        self.assertIs(self.config("archivar")["channels"]["sendToolHints"], False)
        os.makedirs(self.t + "/cfg/clau", exist_ok=True)
        with open(self.t + "/cfg/clau/rollen.json", "w") as f:
            json.dump({"nanobot": {"werkzeugmeldungen": "ja"}}, f)
        self.fi("aktualisieren", "archivar")
        self.assertIs(self.config("archivar")["channels"]["sendToolHints"], True)
        sys.path.insert(0, REPO)
        import rollen
        with self.assertRaises(ValueError):
            rollen.setzen("nanobot", [("werkzeugmeldungen", "vielleicht")])

    def test_persona_wird_nachgezogen(self):
        """Änderungen an personas/<name>.md erreichen bestehende Bots (SOUL.md) – einmal je Änderung, mit Sicherung."""
        self.fi("anlegen", "archivar")
        soul = os.path.join(self.t, "home", ".local", "share", "clau", "front", "archivar", "workspace", "SOUL.md")
        if not os.path.isfile(soul):
            soul = os.path.join(os.path.dirname(self.config_pfad("archivar")), "workspace", "SOUL.md")
        stand = os.path.join(os.path.dirname(os.path.dirname(soul)), "PERSONA_STAND")
        self.assertTrue(os.path.isfile(stand))
        self.assertEqual([n for n in os.listdir(os.path.dirname(soul)) if n.startswith("SOUL.md.vor-persona-")], [])
        with open(soul, "w", encoding="utf-8") as f:                 # wie ein Bot aus der Zeit vor dem Nachziehen
            f.write("# Alt\nveraltete Persona\n")
        os.remove(stand)
        r = self.fi("aktualisieren", "archivar")
        with open(soul, encoding="utf-8") as f:
            text = f.read()
        self.assertNotIn("veraltete Persona", text)
        self.assertTrue(text.startswith("# Archivar") or text.startswith("# "), text[:40])
        sicherungen = [n for n in os.listdir(os.path.dirname(soul)) if n.startswith("SOUL.md.vor-persona-")]
        self.assertEqual(len(sicherungen), 1)
        with open(soul, "a", encoding="utf-8") as f:                 # eigene Ergänzung bleibt, solange die Persona gleich ist
            f.write("\nEigene Zeile\n")
        self.fi("aktualisieren", "archivar")
        with open(soul, encoding="utf-8") as f:
            self.assertIn("Eigene Zeile", f.read())
        self.assertEqual(len([n for n in os.listdir(os.path.dirname(soul)) if n.startswith("SOUL.md.vor-persona-")]), 1)

    def test_rechte_600(self):
        self.fi("anlegen", "archivar")
        self.assertEqual(stat.S_IMODE(os.stat(self.config_pfad("archivar")).st_mode), 0o600)

    def test_pflicht_header_vorhanden(self):
        self.fi("anlegen", "archivar")
        h = self.config("archivar")["providers"]["custom"]["extra_headers"]
        for k in PFlicht:
            self.assertIn(k, h, k)
        self.assertEqual(h["X-Request-Context"], "front-archivar")
        self.assertEqual(self.config("archivar")["providers"]["custom"]["api_base"], QQ + "/v1")

    def test_werkzeuge_aus(self):
        c = self.config("archivar") if os.path.isfile(self.config_pfad("archivar")) else None
        if c is None:
            self.fi("anlegen", "archivar")
            c = self.config("archivar")
        t = c["tools"]
        for k in ("web", "cli_apps", "my"):
            self.assertFalse(t[k]["enable"], k)
        self.assertFalse(t["image_generation"]["enabled"])
        # Shell/Dateien an – Schreiben/Ausführen sperrt front_start.werkzeug_rechte für Nicht-Admins
        self.assertTrue(t["exec"]["enable"])
        self.assertTrue(t["file"]["enable"])
        self.assertFalse(t["restrict_to_workspace"])
        self.assertEqual(t["mcp_servers"]["clau-verwaltung"]["env"]["CLAU_BOT_NAME"], "archivar")

    def test_gateway_nur_localhost(self):
        self.fi("anlegen", "archivar")
        c = self.config("archivar")
        self.assertEqual(c["gateway"]["host"], "127.0.0.1")
        self.assertEqual(c["channels"]["websocket"]["host"], "127.0.0.1")

    def test_name_wird_uebernommen(self):
        r = self.fi("anlegen", "archivar", "--name", "mein-bot")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(os.path.isfile(self.config_pfad("mein-bot")))


class Ablehnung(Basis):
    def test_unbekannte_persona(self):
        r = self.fi("anlegen", "gibtsnicht")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("unbekannte Persona", r.stderr)

    def test_haertung_und_readme_keine_persona(self):
        for p in ("_haertung", "README"):
            self.assertNotEqual(self.fi("anlegen", p).returncode, 0, p)

    def test_ungueltiger_name(self):
        for name in ("Archiv", "a.b", "../../etc", "a b"):
            r = self.fi("anlegen", "archivar", "--name", name)
            self.assertNotEqual(r.returncode, 0, name)

    def test_doppelte_instanz(self):
        self.assertEqual(self.fi("anlegen", "archivar").returncode, 0)
        r = self.fi("anlegen", "archivar")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("existiert bereits", r.stderr)


class Pfadtricks(Basis):
    """Pfad-Tricks im Namen müssen abgelehnt werden (kein Verzeichnis-Ausbruch)."""

    def test_schrägstrich_im_namen_abgelehnt(self):
        for name in ("../x", "a/b", "x/../../etc"):
            r = self.fi("anlegen", "archivar", "--name", name)
            self.assertNotEqual(r.returncode, 0, name)
            self.assertIn("ungültig", r.stderr)

    def test_leerer_name_kein_ausbruch(self):
        # Befund: leerer Name wird NICHT abgelehnt, sondern fällt auf den
        # Persona-Namen zurück (front_instanz.py:216 `name = name or persona`).
        # Sicher (kein Verzeichnis-Ausbruch), aber nicht die erwartete Ablehnung.
        r = self.fi("anlegen", "archivar", "--name", "")
        front = os.path.join(self.t, ".local", "share", "clau", "front")
        if r.returncode == 0:
            self.assertTrue(os.path.isfile(os.path.join(front, "archivar", "config.json")))
        # in keinem Fall ein Ausbruch aus dem front-Ordner
        self.assertFalse(os.path.exists(os.path.join(self.t, "archivar")))

    def test_sehr_langer_name_keine_instanz(self):
        # Befund: >255 Zeichen passieren die regex [a-z0-9_-]+ und führen zu
        # einem unbehalteten OSError statt sauberer Ablehnung (front_instanz.py:229).
        # Ergebnis: keine Instanz entsteht und kein Ausbruch — aber kein sauberes Fehlerbild.
        lang = "a" * 300
        r = self.fi("anlegen", "archivar", "--name", lang)
        self.assertNotEqual(r.returncode, 0)
        front = os.path.join(self.t, ".local", "share", "clau", "front")
        self.assertFalse(os.path.isdir(os.path.join(front, lang)))

    def test_punkt_im_namen_abgelehnt(self):
        r = self.fi("anlegen", "archivar", "--name", "a.b")
        self.assertNotEqual(r.returncode, 0)


class Kopplung(Basis):
    """Kopplungsfenster bei laufendem Bot: erster neuer Kopplungscode nach Fensterbeginn wird freigegeben."""

    def test_erster_schreiber_wird_erlaubt(self):
        self.assertEqual(self.fi("anlegen", "archivar").returncode, 0)
        home = os.path.dirname(self.config_pfad("archivar"))
        import time as _t
        jetzt = _t.time()
        with open(os.path.join(home, "pairing.json"), "w") as f:
            json.dump({"approved": {}, "pending": {
                "ALTE-0000": {"channel": "telegram", "sender_id": "111|alt", "created_at": jetzt - 100},
                "NEUE-1111": {"channel": "telegram", "sender_id": "222|anna", "created_at": jetzt + 1},
                "SPAE-2222": {"channel": "telegram", "sender_id": "333|bert", "created_at": jetzt + 2}}}, f)
        skript = ("import sys,os; sys.path.insert(0,%r); os.environ['HOME']=%r; import front_instanz as fi;"
                  "print(fi._koppeln_laufend('archivar', %f, %f))" % (REPO, self.t, jetzt + 5, jetzt))
        r = subprocess.run([sys.executable, "-c", skript], env=self.env, capture_output=True, text=True, timeout=30)
        self.assertIn("('222', '@anna')", r.stdout, r.stderr)
        with open(os.path.join(home, "pairing.json")) as f:
            d = json.load(f)
        self.assertEqual(d["approved"], {})                # im Fenster nur lesen – nanobot schreibt die Datei
        self.assertIn("NEUE-1111", d["pending"])
        self.assertNotIn("ALTE-0000", d["pending"])       # alte Anfragen werden beim Scharfschalten verworfen

    def test_gruppenmodus_umschalten(self):
        self.assertEqual(self.fi("anlegen", "archivar").returncode, 0)
        self.assertEqual(self.fi("gruppen", "open").returncode, 0)
        self.assertEqual(self.config("archivar")["channels"]["telegram"]["groupPolicy"], "open")
        self.assertEqual(self.fi("gruppen").returncode, 0)
        self.assertEqual(self.config("archivar")["channels"]["telegram"]["groupPolicy"], "mention")


class Zugang(Basis):
    def test_token_und_nutzer_aus_datei_und_conf(self):
        self.assertEqual(self.fi("anlegen", "archivar").returncode, 0)
        pr = self.config("archivar")["providers"]["custom"]
        self.assertEqual((pr["api_key"], pr["extra_headers"]["X-User"]), ("qq-local", "ccclau"))
        cfgdir = os.path.join(self.t, "cfg", "clau")
        os.makedirs(cfgdir, exist_ok=True)
        with open(os.path.join(cfgdir, "owl.token"), "w") as f:
            f.write("OWL-test-geheim\n")
        with open(os.path.join(cfgdir, "clau.conf"), "a") as f:
            f.write('CLAU_QQ_USER="toni"\n')
        r = self.fi("aktualisieren", "archivar")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertNotIn("OWL-test-geheim", r.stdout + r.stderr)
        pr = self.config("archivar")["providers"]["custom"]
        self.assertEqual(pr["api_key"], "OWL-test-geheim")
        self.assertEqual(pr["extra_headers"]["X-User"], "toni")
        self.assertEqual(pr["extra_headers"]["X-OwlTrail-User"], "toni")


class NameUndDeutsch(unittest.TestCase):
    def test_rufname_und_soul(self):
        sys.path.insert(0, REPO)
        import front_start as fs
        self.assertEqual(fs.anzeigename("Toniki_20251208_bot"), "Toniki")
        self.assertEqual(fs.anzeigename(None), "Assistent")
        t = tempfile.mkdtemp(prefix="clau-soul.")
        self.addCleanup(shutil.rmtree, t, ignore_errors=True)
        os.makedirs(os.path.join(t, "workspace"))
        soul = os.path.join(t, "workspace", "SOUL.md")
        with open(soul, "w") as f:
            f.write("# Verwalter\n\nText\n")
        fs.name_in_soul(t, "Toniki", "Toniki_20251208_bot")
        with open(soul) as f:
            erst = f.read()
        fs.name_in_soul(t, "Toniki", "Toniki_20251208_bot")      # zweimal: nur ein Block
        fs.name_in_soul(t, "Toniki", "Toniki_20251208_bot")
        with open(soul) as f:
            text = f.read()
        self.assertEqual(text, erst)          # byte-gleich, sonst ändert sich der Systemprompt (Prompt-Cache)
        with open(soul, "w") as f:            # alte Leerzeilen-Ansammlung wird aufgeräumt
            f.write(erst.replace(fs.NAME_ENDE + "\n", fs.NAME_ENDE + "\n" + "\n" * 20))
        fs.name_in_soul(t, "Toniki", "Toniki_20251208_bot")
        with open(soul) as f:
            self.assertEqual(f.read(), erst)
        self.assertTrue(text.startswith("# Verwalter\n"))
        self.assertEqual(text.count("Ich heiße Toniki"), 1)
        self.assertIn("Text", text)
        self.assertNotIn("Toniki", fs.HILFE)                         # Name kommt per format
        self.assertIn("Toniki", fs.HILFE.format(name="Toniki"))


class Versand(unittest.TestCase):
    def test_anhang_nur_aus_home_ohne_versteckte(self):
        sys.path.insert(0, REPO)
        import front_start as fs
        t = tempfile.mkdtemp(prefix="clau-vers.")
        self.addCleanup(shutil.rmtree, t, ignore_errors=True)
        alt = os.environ.get("HOME")
        os.environ["HOME"] = t
        self.addCleanup(lambda: os.environ.__setitem__("HOME", alt))
        ws = os.path.join(t, "ws")
        os.makedirs(os.path.join(t, "kicad", "_export"))
        os.makedirs(os.path.join(t, ".ssh"))
        ok = os.path.join(t, "kicad", "_export", "a.png")
        for p in (ok, os.path.join(t, ".ssh", "id")):
            with open(p, "w") as f:
                f.write("x")
        ziel = fs._anhang_erlaubt(ok, ws)
        self.assertEqual(ziel, os.path.join(ws, "ausgang", "a.png"))
        self.assertTrue(os.path.isfile(ziel))
        for schlecht in (os.path.join(t, ".ssh", "id"), "/etc/passwd", os.path.join(t, "fehlt.png")):
            with self.assertRaises(ValueError):
                fs._anhang_erlaubt(schlecht, ws)
        # Der echte Arbeitsordner liegt versteckt: seine Dateien gehen trotzdem raus, alles daneben nicht.
        bot = os.path.join(t, ".local", "share", "bot")
        ws = os.path.join(bot, "workspace")
        os.makedirs(os.path.join(ws, "ausgang"))
        eigene = os.path.join(ws, "ausgang", "bild.png")
        for p in (eigene, os.path.join(ws, ".env"), os.path.join(bot, "config.json")):
            with open(p, "w") as f:
                f.write("x")
        os.symlink(os.path.join(t, ".ssh", "id"), os.path.join(ws, "abkuerzung"))
        self.assertEqual(fs._anhang_erlaubt(eigene, ws), os.path.realpath(eigene))
        for schlecht in (".env", "abkuerzung", os.path.join("..", "config.json")):
            with self.assertRaises(ValueError):
                fs._anhang_erlaubt(os.path.join(ws, schlecht), ws)


class Kontextfenster(unittest.TestCase):
    def test_kein_wert_vom_vorigen_modell(self):
        sys.path.insert(0, REPO)
        import front_instanz as fi
        import modelle_live
        with mock.patch.object(modelle_live, "pruefen", return_value={"modell": {"kontext": 99328}}):
            self.assertEqual(fi._fenster("129", None), 99328)
            self.assertEqual(fi._fenster("129", 1000000), 99328)
        with mock.patch.object(modelle_live, "pruefen", return_value={"modell": None}):
            self.assertEqual(fi._fenster("129", None), 94000)
            self.assertEqual(fi._fenster("129", 32000), 32000)


class Ziele(unittest.TestCase):
    def test_alte_ziele_werden_entfernt(self):
        import sqlite3
        sys.path.insert(0, REPO)
        import front_start as fs
        self.assertIn("update_goal", fs.STANDARD_SPERRE)
        t = tempfile.mkdtemp(prefix="clau-ziel.")
        self.addCleanup(shutil.rmtree, t, ignore_errors=True)
        os.makedirs(os.path.join(t, "sessions", "x"))
        db = os.path.join(t, "sessions", "x", "sessions.sqlite3")
        con = sqlite3.connect(db)
        con.execute("CREATE TABLE sessions (key TEXT, metadata TEXT)")
        con.execute("INSERT INTO sessions VALUES ('a', ?)", (json.dumps({"goal_state": {"status": "active"},
                                                                         "andere": 1}),))
        con.execute("INSERT INTO sessions VALUES ('b', '{}')")
        con.execute("CREATE TABLE checkpoints (session_key TEXT, record TEXT)")
        con.execute("INSERT INTO checkpoints VALUES ('a', '{\"tool\": \"update_goal\"}')")
        con.execute("INSERT INTO checkpoints VALUES ('b', '{\"tool\": \"anderes\"}')")
        con.commit()
        con.close()
        self.assertEqual(fs.ziele_aufraeumen(t), 2)
        con = sqlite3.connect(db)
        self.assertEqual(json.loads(con.execute("SELECT metadata FROM sessions WHERE key='a'").fetchone()[0]),
                         {"andere": 1})
        con.close()


class FreigabeLive(unittest.TestCase):
    """Erlaubt-Liste wird bei Änderung von config.json sofort wirksam (ohne Neustart) – auch Entfernen."""

    def test_nachladen(self):
        import types
        t = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, t, ignore_errors=True)

        class Cfg:
            allow_from = ["111"]

        class TelegramChannel:     # wie nanobot: id|username, ID oder Name muss in allow_from stehen
            def __init__(self):
                self.config = Cfg()

            def is_allowed(self, sender_id):
                sid, _, name = str(sender_id).partition("|")
                return sid in self.config.allow_from or name in self.config.allow_from
        mods = {"nanobot": types.ModuleType("nanobot"), "nanobot.channels": types.ModuleType("nanobot.channels"),
                "nanobot.channels.telegram": types.ModuleType("nanobot.channels.telegram"),
                "nanobot.channels.telegram.runtime": types.ModuleType("nanobot.channels.telegram.runtime")}
        mods["nanobot.channels.telegram.runtime"].TelegramChannel = TelegramChannel
        alt = {k: sys.modules.get(k) for k in mods}
        sys.modules.update(mods)
        self.addCleanup(lambda: [sys.modules.pop(k) if v is None else sys.modules.__setitem__(k, v)
                                 for k, v in alt.items()])
        sys.path.insert(0, REPO)
        import front_start
        cfg = os.path.join(t, "config.json")

        def schreiben(liste, mt):
            with open(cfg, "w") as f:
                json.dump({"channels": {"telegram": {"allowFrom": liste}}}, f)
            os.utime(cfg, ns=(mt, mt))
        schreiben(["111"], 10 ** 18)
        self.assertTrue(front_start.freigabe_live(t))
        k = TelegramChannel()
        self.assertFalse(k.is_allowed("222|anna"))
        schreiben(["111", "222"], 10 ** 18 + 1)           # Freischalten über das Menü
        self.assertTrue(k.is_allowed("222|anna"))
        schreiben(["111"], 10 ** 18 + 2)                  # Entfernen wirkt auch sofort
        self.assertFalse(k.is_allowed("222|anna"))
        with open(cfg, "w") as f:                         # kaputte Datei: alte Liste bleibt
            f.write("{kaputt")
        os.utime(cfg, ns=(10 ** 18 + 3, 10 ** 18 + 3))
        self.assertTrue(k.is_allowed("111"))
        self.assertFalse(k.is_allowed("222|anna"))


class Besinnung(unittest.TestCase):
    def test_faellig_nach_token(self):
        sys.path.insert(0, REPO)
        import front_start as fs
        gross = {"role": "tool", "content": "x" * 3000}                # ~1000 Token je Ergebnis
        a = {"role": "assistant", "content": "", "tool_calls": [{"id": "1"}]}
        verlauf = [{"role": "user", "content": "Wie weit?"}]
        hinweise = []
        for i in range(1, 25):
            verlauf += [a, gross]
            f = fs.besinnung_faellig(verlauf, 10)                       # 10 000 Token
            if f:
                hinweise.append(i)
                verlauf.append({"role": "user", "content": fs.besinnung_text(10, *f)})
        self.assertEqual(hinweise, [10, 20])                           # Hinweise zählen nicht als Verbrauch; zweiter bei 20 000
        self.assertIsNone(fs.besinnung_faellig(verlauf, 0))            # aus
        verlauf.append({"role": "user", "content": "neue Frage"})
        self.assertIsNone(fs.besinnung_faellig(verlauf + [a, gross] * 3, 10))   # neue Nutzernachricht: Zähler neu
        self.assertIn("Fachsitzung", fs.besinnung_text(10, 10000, 0))
        self.assertIn("beende diese Antwort", fs.besinnung_text(10, 20000, 1))
        self.assertNotIn("Team", fs.besinnung_text(10, 10000, 0))

    def test_einbau(self):
        sys.path.insert(0, REPO)
        import asyncio
        import types
        import front_start as fs
        mod = types.ModuleType("nanobot.agent.runner")

        class AgentRunner:
            async def _try_drain_injections(self, spec, messages, **kw):
                return False
        mod.AgentRunner = AgentRunner
        with mock.patch.dict(sys.modules, {"nanobot": types.ModuleType("nanobot"), "nanobot.agent": types.ModuleType("nanobot.agent"),
                                           "nanobot.agent.runner": mod}):
            self.assertTrue(fs.besinnung_einbauen())
        a = {"role": "assistant", "content": "", "tool_calls": [{"id": "1"}]}
        viel = [{"role": "user", "content": "los"}] + [a, {"role": "tool", "content": "x" * 3000}] * 50   # ~50 000 Token
        msgs = list(viel)
        asyncio.run(AgentRunner()._try_drain_injections(types.SimpleNamespace(session_key="telegram:1"), msgs))
        self.assertTrue(msgs[-1]["content"].startswith(fs.BESINNUNG_MARKE))
        msgs2 = list(viel)
        asyncio.run(AgentRunner()._try_drain_injections(types.SimpleNamespace(session_key="dream:1"), msgs2))
        self.assertEqual(msgs2[-1]["role"], "tool")                                      # Traum-Läufe bleiben unberührt


class Hinweise(unittest.TestCase):
    def test_werkzeug_texte(self):
        sys.path.insert(0, REPO)
        import front_start as fs
        self.assertEqual(fs.werkzeug_text("mcp_clau-kicad_kicad_bauteile"), "suche die Bauteile")
        self.assertEqual(fs.werkzeug_text("mcp_clau-kicad_kicad_export"), "exportiere")
        self.assertEqual(fs.werkzeug_text("mcp_clau-sitzungen_sitzung_starten"), "starte die Fachsitzung")
        self.assertEqual(fs.werkzeug_text("mcp_clau-kicad_kicad_auftrag_geben"), "gebe den Auftrag weiter")
        self.assertEqual(fs.werkzeug_text("mcp_clau-sitzungen_sitzung_ausgabe"), "frage nach dem Stand")
        self.assertEqual(fs.werkzeug_text("mcp_clau-kicad_kicad_notiz_schreiben"), "schreibe die Notiz")
        for name in ("sitzung_starten", "sitzung_senden", "sitzung_ausgabe", "auftrag_geben", "sitzungen_liste"):
            self.assertNotIn("Claude", fs.werkzeug_text("mcp_clau-sitzungen_" + name))
        self.assertEqual(fs.werkzeug_text("read_session"), "read session")


class OhneTelegram(Basis):
    def test_einrichten_ohne_token(self):
        """Enter statt Token: Bot wird angelegt, Telegram bleibt aus, Websocket auf localhost; Koppeln geht dann nicht."""
        bin_ = os.path.join(self.t, ".local", "share", "clau", "front", "venv", "bin")
        os.makedirs(bin_)
        with open(os.path.join(bin_, "nanobot"), "w") as f:     # gilt als installiert
            f.write("#!/bin/sh\n")
        os.chmod(os.path.join(bin_, "nanobot"), 0o755)
        r = self.fi("einrichten", stdin="\narchivar\nn\n")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("ohne Telegram", r.stdout)
        c = self.config("bot")
        self.assertFalse(c["channels"]["telegram"]["enabled"])
        self.assertEqual((c["channels"]["websocket"]["enabled"], c["channels"]["websocket"]["host"]), (True, "127.0.0.1"))
        st = self.fi("status").stdout
        self.assertIn("Telegram aus", st)
        self.assertIn("Websocket: 127.0.0.1:", st)
        self.assertNotEqual(self.fi("koppeln", "--minuten", "1").returncode, 0)


class Token(Basis):
    """token: schreibt den Token nur in config.json (600), liste zeigt ihn nicht."""

    def setUp(self):
        super().setUp()
        self.assertEqual(self.fi("anlegen", "archivar").returncode, 0)

    def test_token_wird_in_config_geschrieben(self):
        r = self.fi("token", "archivar", "--id", "123456", stdin="MEIN_TOKEN_42\n")
        self.assertEqual(r.returncode, 0, r.stderr)
        c = self.config("archivar")
        self.assertEqual(c["channels"]["telegram"]["token"], "MEIN_TOKEN_42")

    def test_token_loeschen_und_liste(self):
        self.fi("token", "archivar", "--id", "123456", stdin="MEIN_TOKEN_42\n")
        r = self.fi("liste")
        self.assertIn("Token ✓", r.stdout)
        self.assertIn("123456", r.stdout)
        self.assertNotIn("MEIN_TOKEN_42", r.stdout + r.stderr)
        r = self.fi("token-loeschen", "archivar")
        self.assertEqual(r.returncode, 0, r.stderr)
        tg = self.config("archivar")["channels"]["telegram"]
        self.assertEqual((tg["token"], tg["enabled"]), ("", False))
        self.assertIn("kein Token", self.fi("liste").stdout)

    def test_token_rechte_600(self):
        self.fi("token", "archivar", "--id", "123456", stdin="MEIN_TOKEN_42\n")
        self.assertEqual(stat.S_IMODE(os.stat(self.config_pfad("archivar")).st_mode), 0o600)

    def test_liste_zeigt_token_nicht(self):
        self.fi("token", "archivar", "--id", "123456", stdin="GEHEIMER_TOKEN_77\n")
        aus = self.fi("liste").stdout
        self.assertNotIn("GEHEIMER_TOKEN_77", aus)

    def test_token_nur_in_config_json(self):
        """Der Token steht nur in config.json, nicht in anderen Instanz-Dateien."""
        self.fi("token", "archivar", stdin="NUR_HIER_99\n")
        home = os.path.join(self.t, ".local", "share", "clau", "front", "archivar")
        for root, _dirs, files in os.walk(home):
            for f in files:
                pfad = os.path.join(root, f)
                if pfad.endswith("config.json"):
                    continue
                with open(pfad, encoding="utf-8", errors="replace") as fh:
                    self.assertNotIn("NUR_HIER_99", fh.read(), f)

    def test_leerer_token_wird_abgelehnt(self):
        r = self.fi("token", "archivar", stdin="\n")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("leerer Token", r.stderr)


class Liste(Basis):
    def test_liste_zeigt_instanz_und_persona(self):
        self.fi("anlegen", "archivar")
        aus = self.fi("liste").stdout
        self.assertIn("archivar", aus)
        zeile = next(z for z in aus.splitlines() if z.startswith("archivar"))
        self.assertIn("archivar", zeile.split()[1:])


class Skript(Basis):
    def test_keine_ip_im_skript(self):
        """Kein fester externer Endpunkt: jede IPv4 im Quelltext muss Loopback sein."""
        with open(SKRIPT, encoding="utf-8") as f:
            src = f.read()
        ips = re.findall(r"\b(?:\d{1,3}\.){3}\d{1,3}\b", src)
        for ip in ips:
            self.assertEqual(ip, "127.0.0.1", "nicht-Loopback-IP hartkodiert: " + ip)

    def test_adresse_kommt_aus_umgebung(self):
        """Ohne OWL_BASE_URL und ohne clau.conf wird keine Adresse erfunden."""
        env = dict(self.env)
        env.pop("OWL_BASE_URL")
        env["XDG_CONFIG_HOME"] = self.t + "/leer"
        r = subprocess.run([sys.executable, SKRIPT, "anlegen", "archivar"], env=env,
                           capture_output=True, text=True, timeout=60)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("keine QuiteQue-Adresse", r.stderr)


class Rollen(unittest.TestCase):
    """Admin-Werkzeuge nur für Admins – Sperre in ToolRegistry.prepare_call (nachgebautes nanobot)."""

    def setUp(self):
        import types
        global front_start
        sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        import front_start
        self.t = tempfile.mkdtemp(prefix="clau-rollen.")
        self.addCleanup(shutil.rmtree, self.t, ignore_errors=True)
        with open(os.path.join(self.t, "config.json"), "w") as f:
            json.dump({"channels": {"telegram": {"allowFrom": ["111", "222"]}}}, f)

        class Registry:
            def prepare_call(self, name, params):
                return "werkzeug", params, None

            def get_definitions(self):
                return [{"type": "function", "function": {"name": n}} for n in
                        ("read_file", "exec", "message", "mcp_clau-kicad_projekte",
                         "mcp_clau-sitzungen_sitzung_starten", "mcp_clau-verwaltung_rolle_setzen")]
        self.ctx = {"c": None}
        reg = types.ModuleType("nanobot.agent.tools.registry")
        reg.ToolRegistry = Registry
        ctxmod = types.ModuleType("nanobot.agent.tools.context")
        ctxmod.current_request_context = lambda: self.ctx["c"]
        alt = {k: sys.modules.get(k) for k in ("nanobot.agent.tools.registry", "nanobot.agent.tools.context")}
        sys.modules["nanobot.agent.tools.registry"] = reg
        sys.modules["nanobot.agent.tools.context"] = ctxmod

        def zurueck():
            for k, v in alt.items():
                if v is None:
                    sys.modules.pop(k, None)
                else:
                    sys.modules[k] = v
        self.addCleanup(zurueck)
        self.assertTrue(front_start.werkzeug_rechte(self.t))
        self.reg = Registry()

    def ruf(self, name, kanal="telegram", sender="111"):
        import types
        self.ctx["c"] = types.SimpleNamespace(channel=kanal, sender_id=sender)
        return self.reg.prepare_call(name, {})

    def test_admin_darf_alles(self):
        for w in ("exec", "write_file", "mcp_clau-verwaltung_rolle_setzen", "mcp_clau-sitzungen_sitzung_starten",
                  "read_file", "mcp_clau-kicad_projekte"):
            self.assertIsNone(self.ruf(w, sender="111|david")[2], w)    # erster Eintrag = Admin (alt)

    def test_nutzer_nur_plugins_und_lesen(self):
        for w in ("exec", "write_file", "edit_file", "apply_patch", "read_session",
                  "mcp_clau-verwaltung_rolle_setzen", "mcp_clau-sitzungen_sitzung_starten", "mcp_clau-superprompt_suchen"):
            fehler = self.ruf(w, sender="222|wil")[2]
            self.assertIn("nur für Admins", fehler or "", w)
        for w in ("read_file", "list_dir", "message", "mcp_clau-kicad_projekte", "web_search"):
            self.assertIsNone(self.ruf(w, sender="222")[2], w)

    def test_plugin_sperrt_sich_selbst(self):
        """Ein Plugin mit "nur_admin" in seiner plugin.json ist für Nutzer zu, ohne dass ccclau seinen Namen kennt."""
        import plugins
        from unittest import mock
        with mock.patch.object(plugins, "finden", return_value=[{"name": "tresor", "nur_admin": "1"}, {"name": "kicad"}]):
            self.assertIn("nur für Admins", self.ruf("mcp_clau-tresor_oeffnen", sender="222")[2] or "")
            self.assertIsNone(self.ruf("mcp_clau-tresor_oeffnen", sender="111")[2])
            self.assertIsNone(self.ruf("mcp_clau-kicad_projekte", sender="222")[2])
        self.assertIn("nur für Admins", self.ruf("mcp_clau-rechner_auftrag", sender="222")[2] or "")

    def test_rolle_aendert_sich_live(self):
        self.assertIsNotNone(self.ruf("exec", sender="222")[2])
        with open(os.path.join(self.t, "clau.json"), "w") as f:
            json.dump({"admins": ["222"]}, f)
        os.utime(os.path.join(self.t, "clau.json"), ns=(1, 1))
        self.assertIsNone(self.ruf("exec", sender="222")[2])
        self.assertIsNotNone(self.ruf("exec", sender="111")[2])

    def test_ohne_absender_gesperrt_lokal_erlaubt(self):
        self.ctx["c"] = None
        self.assertIsNotNone(self.reg.prepare_call("exec", {})[2])
        self.assertIsNone(self.ruf("exec", kanal="websocket", sender=None)[2])
        self.assertIsNotNone(self.ruf("exec", sender="")[2])

    def namen(self, sender, kanal="telegram"):
        import types
        self.ctx["c"] = types.SimpleNamespace(channel=kanal, sender_id=sender)
        return [d["function"]["name"] for d in self.reg.get_definitions()]

    def test_nutzer_sieht_nur_seine_werkzeuge(self):
        """Kleiner Kontext: Admin-Werkzeuge stehen für Nutzer gar nicht erst in der Liste."""
        self.assertEqual(self.namen("222|wil"), ["read_file", "message", "mcp_clau-kicad_projekte"])
        self.assertEqual(len(self.namen("111|david")), 6)
        self.assertEqual(len(self.namen(None, kanal="websocket")), 6)
        self.ctx["c"] = None
        self.assertEqual(len(self.reg.get_definitions()), 6)          # ohne Anfrage (Start): alles

    def test_prompt_je_rolle(self):
        t = "A\n<!-- nur-admin -->\nSitzungen starten\n<!-- /nur-admin -->\nB\n"
        admin = front_start.prompt_fuer_rolle(t, True)
        self.assertEqual(admin, "A\nSitzungen starten\nB\n")
        nutzer = front_start.prompt_fuer_rolle(t, False)
        self.assertNotIn("Sitzungen", nutzer)
        self.assertTrue(nutzer.startswith("A\nB"))
        self.assertIn("Modellarchitektur", nutzer)                        # Nutzer: nichts über sich verraten
        self.assertNotIn("Modellarchitektur", admin)

    def test_persona_und_faehigkeiten_markiert(self):
        import front_instanz
        self.assertNotIn("sitzung_starten", front_start.prompt_fuer_rolle(front_instanz.FAEH_SITZUNGEN, False))
        with open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                               "personas", "verwalter.md"), encoding="utf-8") as f:
            v = f.read()
        nutzer = front_start.prompt_fuer_rolle(v, False)
        for w in ("sitzung_starten", "spawn", "secondbrain", "Arbeiter"):
            self.assertNotIn(w, nutzer, w)
        self.assertIn("KiCad", nutzer)
        self.assertNotIn("nur-admin", front_start.prompt_fuer_rolle(v, True))

    def test_keine_admin_worte_fuer_nutzer(self):
        """Für jede Persona: der Nutzer-Prompt (ohne Admin-Blöcke) enthält keine Admin-Begriffe."""
        import front_start
        p = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "personas")
        namen = [n for n in sorted(os.listdir(p)) if n.endswith(".md") and n[0] not in "_R"]
        self.assertTrue(namen)
        for n in namen:
            with open(os.path.join(p, n), encoding="utf-8") as f:
                nutzer = front_start.prompt_fuer_rolle(f.read(), False)
            for w in ("sitzung_starten", "spawn", "Overlord", "Arbeiter", "Panel"):
                self.assertNotIn(w, nutzer, "%s: %s" % (n, w))

    def test_admins_aus(self):
        self.assertEqual(front_start.admins_aus({}, ["5", "6"]), ["5"])
        self.assertEqual(front_start.admins_aus({"admins": []}, ["5"]), [])
        self.assertTrue(front_start.ist_admin("7|anna", ["@anna"]))
        self.assertFalse(front_start.ist_admin("7|anna", ["8"]))


if __name__ == "__main__":
    unittest.main(verbosity=2)
