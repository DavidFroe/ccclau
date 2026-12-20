"""Tests für projekte/arsenal.py und projekte/prompt.py (docs/PROJEKTE.md)."""
import importlib
import json
import os
import re
import shutil
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import plugins  # noqa: E402
from projekte import REPO, Fehler, arsenal, listen, prompt  # noqa: E402

_ABS_PFAD = re.compile(r"(?:^|[\s(=])/[^\s]+/")


class Basis(unittest.TestCase):
    def setUp(self):
        self.ordner = tempfile.mkdtemp(prefix="clau-prompt-")
        self._umgebung = dict(os.environ)
        os.environ["CLAU_DATEN_DIR"] = self.ordner
        os.environ["CLAU_GLOBAL_CONF"] = os.path.join(self.ordner, "gibt-es-nicht.conf")
        os.environ["XDG_CONFIG_HOME"] = os.path.join(self.ordner, "config")
        os.environ["CLAU_FRONTIER_GRENZE"] = "1000000"
        netz = mock.patch.object(arsenal, "modelle_holen", lambda: [{"id": "1", "name": "Modell", "status": "OK"}])
        netz.start()                                               # kein Netz im Test
        self.addCleanup(netz.stop)
        os.makedirs(os.path.join(self.ordner, "projekte", "bewerbung"))

    def tearDown(self):
        os.environ.clear()
        os.environ.update(self._umgebung)
        shutil.rmtree(self.ordner, ignore_errors=True)

    def schreibe(self, *teile, text="Inhalt"):
        pfad = os.path.join(self.ordner, *teile)
        os.makedirs(os.path.dirname(pfad), exist_ok=True)
        with open(pfad, "w", encoding="utf-8") as f:
            f.write(text)
        return pfad


class ArsenalTest(unittest.TestCase):
    """Arsenal mit Plugins, Rollen und Presets in Wegwerf-Ordnern (Vorlagen bleiben die aus dem Repo)."""

    def setUp(self):
        self.ordner = tempfile.mkdtemp(prefix="clau-arsenal-")
        self._umgebung = dict(os.environ)
        self.einbau = os.path.join(self.ordner, "plugins")
        os.makedirs(self.einbau)
        os.environ.update({"CLAU_DATEN_DIR": self.ordner,
                           "CLAU_GLOBAL_CONF": os.path.join(self.ordner, "gibt-es-nicht.conf"),
                           "CLAU_PLUGINS_DIR": self.einbau,
                           "CLAU_PLUGINS_USER": os.path.join(self.ordner, "benutzer"),
                           "XDG_CONFIG_HOME": os.path.join(self.ordner, "config"),
                           "XDG_CACHE_HOME": os.path.join(self.ordner, "cache")})
        importlib.reload(plugins)
        importlib.reload(arsenal)

    def tearDown(self):
        os.environ.clear()
        os.environ.update(self._umgebung)
        importlib.reload(plugins)
        importlib.reload(arsenal)
        shutil.rmtree(self.ordner, ignore_errors=True)

    def plugin(self, name, titel, persona, standard="1"):
        ordner = os.path.join(self.einbau, name)
        os.makedirs(ordner, exist_ok=True)
        with open(os.path.join(ordner, "x_mcp.py"), "w", encoding="utf-8") as f:
            f.write("#!/usr/bin/env python3\n")
        with open(os.path.join(ordner, "persona.md"), "w", encoding="utf-8") as f:
            f.write(persona)
        with open(os.path.join(ordner, "plugin.json"), "w", encoding="utf-8") as f:
            json.dump({"name": name, "titel": titel, "schalter": "CLAU_%s" % name.upper(),
                       "standard": standard, "mcp": "x_mcp.py", "persona": "persona.md"}, f)

    def test_ohne_verbindung_gilt_die_letzte_modellliste(self):
        from anbieter.quiteque import QuiteQue
        with mock.patch.object(QuiteQue, "modelle_roh", lambda self, timeout=0: []):
            self.assertEqual(arsenal.modelle_holen(), [])
        with mock.patch.object(QuiteQue, "modelle_roh", lambda self, timeout=0: [{"id": "5", "name": "Fünf"}]):
            arsenal.modelle_holen()
        with mock.patch.object(QuiteQue, "modelle_roh", lambda self, timeout=0: []):
            self.assertEqual(arsenal.modelle_holen(), [{"id": "5", "name": "Fünf"}])

    def rollen(self, d):
        ordner = os.path.join(os.environ["XDG_CONFIG_HOME"], "clau")
        os.makedirs(ordner, exist_ok=True)
        with open(os.path.join(ordner, "rollen.json"), "w", encoding="utf-8") as f:
            json.dump(d, f)

    def test_plugins_rollen_und_presets(self):
        self.plugin("notizen", "Notizen (suchen und lesen)",
                    "Wofür: Ich suche in unseren Notizen.\n\nNoch ein Absatz.\n")
        self.plugin("zu", "Zugeschaltet", "Wofür: Wird nicht gezeigt.\n", standard="0")
        self.rollen({"agent": {"modell": "owl:141", "effort": "high"},
                     "subagent": {"presets": [{"name": "cc-141", "harness": "claude", "modell": "owl:141",
                                               "effort": "low", "info": "kleine Arbeiten"}]}})
        text = arsenal.text()
        self.assertIn("- notizen — Notizen (suchen und lesen): Wofür: Ich suche in unseren Notizen.", text)
        self.assertNotIn("Zugeschaltet", text)
        self.assertIn("- agent: modell=owl:141, harness=claude, effort=high", text)
        self.assertIn("- cc-141: claude owl:141 low (kleine Arbeiten)", text)
        self.assertIn("## Subagenten-Vorlagen", text)
        self.assertIn("- doku — ", text)
        self.assertIn("- nanobot: modell=222", text)
        self.assertTrue(text.endswith("\n"))

    def test_kein_heimatpfad_und_keine_url(self):
        self.plugin("post", "Postfach (liest Mails)", "Wofür: Ich hole Mails von https://mail.example.org:8443 ab.\n")
        self.plugin("cad", "CAD (Docker)", "Wofür: Rechnet unter /home/arbeiter/cad.\n")
        self.plugin("schluessel", "Schluessel (Test)", "Wofür: api_key = sk-geheim-9f3a1c\n")
        self.rollen({"agent": {"modell": "owl:141"},
                     "subagent": {"presets": [{"name": "web", "harness": "pi", "modell": "owl:279",
                                               "info": "liest https://example.org"}]}})
        text = arsenal.text()
        self.assertIn("- post — Postfach (liest Mails)", text)
        self.assertIn("- web: pi owl:279", text)
        for verbot in ("sk-geheim", "example.org", "/home/arbeiter", "://", REPO, os.path.expanduser("~")):
            self.assertNotIn(verbot, text)
        for zeile in text.splitlines():
            self.assertIsNone(_ABS_PFAD.search(" " + zeile), "Pfad in der Arsenalzeile: %s" % zeile)

    def test_was_sich_nicht_ermitteln_laesst_fehlt(self):
        os.environ["CLAU_PLUGINS_DIR"] = os.path.join(self.ordner, "keine")
        importlib.reload(plugins)
        importlib.reload(arsenal)
        text = arsenal.text()
        self.assertNotIn("## Plugins", text)
        self.assertNotIn("## Presets", text)
        self.assertIn("## Voreingestellte Modelle je Rolle", text)
        self.assertIn("## Subagenten-Vorlagen", text)
        self.assertEqual(text, arsenal.text())


class PromptTest(Basis):
    def test_zweimal_bauen_ist_bytegleich(self):
        self.schreibe("projekte", "bewerbung", "superprompt.md", text="# Ziel\nEine Stelle finden.\n")
        first = prompt.bauen("bewerbung", frage="Wie weiter?", datum="2026-12-20")
        second = prompt.bauen("bewerbung", frage="Wie weiter?", datum="2026-12-20")
        self.assertEqual(first["text"].encode("utf-8"), second["text"].encode("utf-8"))
        self.assertEqual(first["bloecke"], second["bloecke"])
        self.assertEqual(first["token"], second["token"])

    def test_bauen_schreibt_nichts(self):
        prompt.bauen("bewerbung", datum="2026-12-20")
        self.assertFalse(os.path.exists(os.path.join(self.ordner, "projekte", "bewerbung", "runden")))

    def test_tagesteil_verliert_nichts(self):
        listen.anlegen("aufgaben", prio=1, text="ohne Frist")
        listen.anlegen("aufgaben", prio=2, frist="2027-06-01", projekt="anderes", text="spaete Frist")
        listen.anlegen("kalender", datum="2026-12-22", zeit="10:00", dauer="1h", projekt="anderes", text="fremder Termin")
        with open(os.path.join(self.ordner, "aufgaben.md"), "a", encoding="utf-8") as f:
            f.write("- [ ] a2345 | P9 | - | - | - | kaputt\n")
        e = prompt.bauen("bewerbung", datum="2026-12-21")
        for text in ("ohne Frist", "spaete Frist", "fremder Termin"):
            self.assertIn(text, e["text"])
        self.assertTrue(any(w.startswith("aufgaben.md:3 ") for w in e["warnungen"]))

    def test_txt_anhang_und_unbekanntes_projekt(self):
        self.schreibe("projekte", "bewerbung", "anhang", "brief.txt", text="Brieftext")
        self.assertIn("Brieftext", prompt.bauen("bewerbung", datum="2026-12-21")["text"])
        with self.assertRaises(Fehler):
            prompt.bauen("bewerbun", datum="2026-12-21")

    def test_modelle_mit_preis_und_ausfall_nur_im_tagesteil(self):
        def liste(status):
            return [{"id": "7", "name": "Teuer", "context_window": 1000000, "status": "OK",
                     "pricing": {"input_per_mtok": 8.0, "output_per_mtok": 40.0, "is_free": False}},
                    {"id": "8", "name": "Lokal", "context_window": 200000, "status": status,
                     "pricing": {"input_per_mtok": 0, "output_per_mtok": 0, "is_free": True}},
                    {"id": "9", "name": "Weg", "status": "DISABLED"}]
        with mock.patch.object(arsenal, "modelle_holen", lambda: liste("OK")):
            an = prompt.bauen("bewerbung", datum="2026-12-21")
        with mock.patch.object(arsenal, "modelle_holen", lambda: liste("OFFLINE")):
            aus = prompt.bauen("bewerbung", datum="2026-12-21")
        self.assertIn("- owl:8 | 200K | kostenlos | Lokal\n- owl:7 | 1000K | 8/40 | Teuer", an["stabil"])
        self.assertNotIn("Weg", an["text"])
        self.assertEqual(an["stabil"], aus["stabil"])
        self.assertIn("nicht antworten\nowl:8", aus["text"])
        self.assertFalse(any("QuiteQue" in w for w in an["warnungen"]))

    def test_ohne_modellliste_gibt_es_eine_warnung(self):
        with mock.patch.object(arsenal, "modelle_holen", lambda: []):
            self.assertIn("QuiteQue", prompt.bauen("bewerbung", datum="2026-12-21")["warnungen"][0])

    def test_auftrag_steht_nicht_als_unterlage_da(self):
        self.assertTrue(prompt.bauen("bewerbung", datum="2026-12-21")["text"].startswith("# Auftrag"))

    def test_reihenfolge_der_bloecke(self):
        self.schreibe("projekte", "bewerbung", "superprompt.md")
        self.schreibe("vorgaben.md")
        self.schreibe("lage.md")
        self.schreibe("projekte", "bewerbung", "prozesse", "z-prozess.md")
        self.schreibe("projekte", "bewerbung", "prozesse", "a-prozess.md")
        self.schreibe("projekte", "bewerbung", "anhang", "notiz.md")
        self.schreibe("projekte", "bewerbung", "entscheidungen.md")
        self.schreibe("projekte", "bewerbung", "verlauf.md")
        ergebnis = prompt.bauen("bewerbung", datum="2026-12-20")
        erwartet = ["vertrag.md"]
        if arsenal.text():
            erwartet.append("arsenal")
        erwartet += ["superprompt.md", "vorgaben.md", "lage.md",
                     "prozesse/a-prozess.md", "prozesse/z-prozess.md", "anhang/notiz.md",
                     "entscheidungen.md", "verlauf.md", "heute"]
        self.assertEqual([titel for titel, _ in ergebnis["bloecke"]], erwartet)
        self.assertEqual(ergebnis["dateien"], [t for t in erwartet if t not in ("arsenal", "heute")])

    def test_im_prompt_nein_fehlt(self):
        self.schreibe("projekte", "bewerbung", "prozesse", "intern.md",
                      text="im_prompt: nein\n\n# Intern\nVertraulicher Ablauf.\n")
        self.schreibe("projekte", "bewerbung", "prozesse", "normal.md")
        ergebnis = prompt.bauen("bewerbung", datum="2026-12-20")
        self.assertNotIn("prozesse/intern.md", ergebnis["dateien"])
        self.assertIn("prozesse/normal.md", ergebnis["dateien"])
        self.assertNotIn("Vertraulicher Ablauf", ergebnis["text"])

    def test_leere_dateien_fehlen(self):
        self.schreibe("projekte", "bewerbung", "superprompt.md", text="   \n\n")
        self.schreibe("vorgaben.md", text="")
        self.schreibe("lage.md", text="Lage: nichts Neues.\n")
        ergebnis = prompt.bauen("bewerbung", datum="2026-12-20")
        self.assertNotIn("superprompt.md", ergebnis["dateien"])
        self.assertNotIn("vorgaben.md", ergebnis["dateien"])
        self.assertIn("lage.md", ergebnis["dateien"])

    def test_stabil_bleicht_gleich_text_beginnt_damit(self):
        self.schreibe("projekte", "bewerbung", "superprompt.md", text="# Ziel\nEine Stelle finden.\n")
        self.schreibe("projekte", "bewerbung", "prozesse", "ablauf.md", text="Erst Unterlagen, dann schreiben.\n")
        grund = prompt.bauen("bewerbung", datum="2026-12-20")
        self.assertTrue(grund["text"].startswith(grund["stabil"]))
        self.assertNotIn("2026-12-20", grund["stabil"])

        listen.anlegen("aufgaben", prio=1, frist="2026-12-21", projekt="bewerbung", text="Lebenslauf schicken")
        listen.anlegen("kalender", datum="2026-12-22", zeit="10:00", dauer="1h", text="Gespräch")
        listen.anlegen("wuensche", prio=3, text="Weniger Papier")
        spaeter = prompt.bauen("bewerbung", frage="Was zuerst?", datum="2026-12-21")
        self.assertEqual(spaeter["stabil"], grund["stabil"])
        self.assertTrue(spaeter["text"].startswith(spaeter["stabil"]))
        self.assertNotEqual(spaeter["text"], grund["text"])
        self.assertIn("Lebenslauf schicken", spaeter["text"][len(spaeter["stabil"]):])
        self.assertIn("Gespräch", spaeter["text"][len(spaeter["stabil"]):])
        self.assertIn("Was zuerst?", spaeter["text"][len(spaeter["stabil"]):])

    def test_tagesteil_mit_wochentag_und_projektreihenfolge(self):
        listen.anlegen("aufgaben", prio=2, frist="2026-12-19", projekt="bewerbung", text="eigenes überfällig")
        listen.anlegen("aufgaben", prio=1, frist="2026-12-18", text="fremdes überfällig")
        listen.anlegen("kalender", datum="2026-12-20", zeit="09:00", dauer="30m", text="Stand-up")
        listen.anlegen("kalender", datum="2027-03-01", text="ferner Termin")
        tagesteil = prompt.bauen("bewerbung", frage="Wie weiter?", datum="2026-12-20")["text"]
        self.assertIn("Datum: 2026-12-20, Sonntag", tagesteil)
        self.assertLess(tagesteil.index("eigenes überfällig"), tagesteil.index("fremdes überfällig"))
        self.assertIn("Stand-up", tagesteil)
        self.assertNotIn("ferner Termin", tagesteil)

    def test_ungueltiges_datum(self):
        from projekte import Fehler
        with self.assertRaises(Fehler):
            prompt.bauen("bewerbung", datum="2026-13-01")


class WarnungenTest(Basis):
    def test_grenze_ueberschritten(self):
        os.environ["CLAU_FRONTIER_GRENZE"] = "50"
        self.schreibe("lage.md", text="x" * 400)
        ergebnis = prompt.bauen("bewerbung", datum="2026-12-20")
        self.assertTrue(any("Grenze" in w for w in ergebnis["warnungen"]))

    def test_unter_der_grenze_keine_warnung(self):
        self.assertEqual(prompt.bauen("bewerbung", datum="2026-12-20")["warnungen"], [])

    def test_grenze_ungueltiger_wert(self):
        os.environ["CLAU_FRONTIER_GRENZE"] = "sehr viel"
        self.assertEqual(prompt.bauen("bewerbung", datum="2026-12-20")["warnungen"], [])

    def test_schluessel_warnt_ohne_wert(self):
        geheim = "sk-geheim-9f3a1c"
        self.schreibe("vorgaben.md", text="Erste Zeile\napi_key = %s\n" % geheim)
        self.schreibe("projekte", "bewerbung", "prozesse", "ablauf.md",
                      text="# Ablauf\nPasswort: %s\n" % geheim)
        warnungen = prompt.bauen("bewerbung", datum="2026-12-20")["warnungen"]
        self.assertEqual(len(warnungen), 2)
        self.assertTrue(any(w.startswith("vorgaben.md:2") for w in warnungen), warnungen)
        self.assertTrue(any(w.startswith("prozesse/ablauf.md:2") for w in warnungen), warnungen)
        for w in warnungen:
            self.assertNotIn(geheim, w)

    def test_ganz_zahl_zaehlt_hoeher_als_einzelne_bloecke(self):
        self.schreibe("lage.md", text="y" * 700)
        ergebnis = prompt.bauen("bewerbung", datum="2026-12-20")
        self.assertEqual(ergebnis["token"], sum(t for _, t in ergebnis["bloecke"]))
        self.assertGreater(ergebnis["token"], 0)


class AblegenTest(Basis):
    def test_ueberschreibt_nie(self):
        pfad = prompt.ablegen("bewerbung", "erster Prompt", "2026-12-20")
        self.assertEqual(pfad, os.path.join(self.ordner, "projekte", "bewerbung", "runden", "2026-12-20", "prompt.md"))
        with open(pfad, encoding="utf-8") as f:
            self.assertEqual(f.read(), "erster Prompt\n")
        zweiter = prompt.ablegen("bewerbung", "zweiter Prompt", "2026-12-20")
        self.assertTrue(zweiter.endswith("prompt-2.md"))
        dritter = prompt.ablegen("bewerbung", "dritter Prompt", "2026-12-20")
        self.assertTrue(dritter.endswith("prompt-3.md"))
        with open(pfad, encoding="utf-8") as f:
            self.assertEqual(f.read(), "erster Prompt\n")

    def test_anderes_datum_eigener_ordner(self):
        prompt.ablegen("bewerbung", "heute", "2026-12-20")
        pfad = prompt.ablegen("bewerbung", "morgen", "2026-12-21")
        self.assertIn(os.path.join("runden", "2026-12-21", "prompt.md"), pfad)

    def test_ungueltiger_name(self):
        from projekte import Fehler
        with self.assertRaises(Fehler):
            prompt.ablegen("Bewerbung", "x", "2026-12-20")


if __name__ == "__main__":
    unittest.main()
