"""Tests für projekte/listen.py (docs/PROJEKTE.md)."""
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from projekte import Fehler, listen  # noqa: E402


class ListenTest(unittest.TestCase):
    def setUp(self):
        self.ordner = tempfile.mkdtemp(prefix="clau-listen-")
        os.environ["CLAU_DATEN_DIR"] = self.ordner
        os.environ["CLAU_GLOBAL_CONF"] = os.path.join(self.ordner, "clau.conf")
        if not os.path.exists(os.environ["CLAU_GLOBAL_CONF"]):
            open(os.environ["CLAU_GLOBAL_CONF"], "w").close()

    def tearDown(self):
        shutil.rmtree(self.ordner, ignore_errors=True)

    def pfad(self, name):
        return os.path.join(self.ordner, name)

    def lesen_datei(self, name):
        with open(self.pfad(name), encoding="utf-8") as f:
            return f.read()

    # --- Hin- und Rückweg aller drei Listen ---

    def test_aufgaben_hin_rueck(self):
        eintrag = listen.anlegen("aufgaben", prio=2, frist="2026-12-22", dauer="30m",
                                 projekt="bewerbung", text="Unterlagen abschicken")
        self.assertRegex(eintrag["id"], r"^a[a-z0-9]{4}$")
        eintraege, kaputt = listen.lesen("aufgaben")
        self.assertEqual(kaputt, [])
        self.assertEqual(eintraege, [{
            "id": eintrag["id"], "erledigt": False, "prio": 2, "frist": "2026-12-22",
            "dauer": 30, "projekt": "bewerbung", "text": "Unterlagen abschicken"}])
        self.assertEqual(self.lesen_datei("aufgaben.md"),
                         "- [ ] %s | P2 | 2026-12-22 | 30m | bewerbung | Unterlagen abschicken\n" % eintrag["id"])

    def test_erledigter_wunsch_bleibt_erledigt(self):
        w = listen.anlegen("wuensche", prio=3, text="x")
        listen.aendern("wuensche", w["id"], erledigt=True)
        self.assertTrue(listen.lesen("wuensche")[0][0]["erledigt"])

    def test_pflichtfelder_auch_beim_aendern(self):
        t = listen.anlegen("kalender", datum="2026-12-22", zeit="10:00", dauer="1h", text="x")
        for felder in ({"datum": ""}, {"text": " "}):
            with self.assertRaises(Fehler):
                listen.aendern("kalender", t["id"], **felder)

    def test_einfache_haken_ohne_felder_sind_freitext(self):
        with open(self.pfad("aufgaben.md"), "w", encoding="utf-8") as f:
            f.write("- [ ] Milch\n- [ ] a1 | kaputt\n")
        self.assertEqual([k[0] for k in listen.lesen("aufgaben")[1]], [2])

    def test_wuensche_hin_rueck(self):
        eintrag = listen.anlegen("wuensche", prio=3, text="Fortschritt auch im Web zeigen")
        self.assertRegex(eintrag["id"], r"^w[a-z0-9]{4}$")
        eintraege, kaputt = listen.lesen("wuensche")
        self.assertEqual(kaputt, [])
        self.assertEqual(eintraege, [{"id": eintrag["id"], "erledigt": False, "prio": 3,
                                      "projekt": "", "text": "Fortschritt auch im Web zeigen"}])
        self.assertEqual(self.lesen_datei("wuensche.md"),
                         "- [ ] %s | P3 | - | Fortschritt auch im Web zeigen\n" % eintrag["id"])

    def test_kalender_hin_rueck(self):
        eintrag = listen.anlegen("kalender", datum="2026-12-22", zeit="10:00", dauer="1h",
                                 projekt="bewerbung", text="Gespräch")
        self.assertRegex(eintrag["id"], r"^t[a-z0-9]{4}$")
        eintraege, kaputt = listen.lesen("kalender")
        self.assertEqual(kaputt, [])
        self.assertEqual(eintraege, [{"id": eintrag["id"], "datum": "2026-12-22", "zeit": "10:00",
                                      "dauer": 60, "projekt": "bewerbung", "text": "Gespräch"}])
        self.assertEqual(self.lesen_datei("kalender.md"),
                         "- %s | 2026-12-22 10:00 | 1h | bewerbung | Gespräch\n" % eintrag["id"])

    def test_kalender_ohne_uhrzeit(self):
        eintrag = listen.anlegen("kalender", datum="2026-12-22", dauer="-", text="Urlaub")
        eintraege, _ = listen.lesen("kalender")
        self.assertEqual(eintraege[0]["zeit"], "")
        self.assertEqual(eintraege[0]["dauer"], 0)
        self.assertEqual(self.lesen_datei("kalender.md"),
                         "- %s | 2026-12-22 | - | - | Urlaub\n" % eintrag["id"])

    def test_text_mit_senkrechtem_strich(self):
        listen.anlegen("aufgaben", prio=1, text="a | b | c")
        eintraege, kaputt = listen.lesen("aufgaben")
        self.assertEqual(kaputt, [])
        self.assertEqual(eintraege[0]["text"], "a | b | c")

    def test_aendern_und_entfernen(self):
        eintrag = listen.anlegen("aufgaben", prio=1, text="erst")
        listen.aendern("aufgaben", eintrag["id"], erledigt=True, text="zweit")
        eintraege, _ = listen.lesen("aufgaben")
        self.assertEqual(eintraege[0]["erledigt"], True)
        self.assertEqual(eintraege[0]["text"], "zweit")
        self.assertEqual(self.lesen_datei("aufgaben.md"), "- [x] %s | P1 | - | - | - | zweit\n" % eintrag["id"])
        listen.entfernen("aufgaben", eintrag["id"])
        self.assertEqual(listen.lesen("aufgaben"), ([], []))

    # --- Fremde Zeilen bleiben bytegleich an ihrem Platz ---

    def test_fremde_zeilen_bleiben(self):
        inhalt = "# Aufgaben\n\nFreitext mit | senkrechtem | Strich\n- [ ] a1111 | P1 | - | - | - | erste\n"
        with open(self.pfad("aufgaben.md"), "w", encoding="utf-8") as f:
            f.write(inhalt)
        listen.anlegen("aufgaben", prio=2, text="zweite")
        self.assertTrue(self.lesen_datei("aufgaben.md").startswith(inhalt))
        eintraege, kaputt = listen.lesen("aufgaben")
        self.assertEqual(kaputt, [])
        self.assertEqual([e["text"] for e in eintraege], ["erste", "zweite"])

    # --- Kaputte Zeilen und doppelte Kennungen ---

    def test_kaputte_zeilen_in_kaputt_und_datei(self):
        inhalt = "- [ ] a1111 | P9 | - | - | - | kaputte Prio\n"
        with open(self.pfad("aufgaben.md"), "w", encoding="utf-8") as f:
            f.write(inhalt)
        eintraege, kaputt = listen.lesen("aufgaben")
        self.assertEqual(eintraege, [])
        self.assertEqual(len(kaputt), 1)
        self.assertEqual(kaputt[0][0], 1)
        self.assertEqual(kaputt[0][1], inhalt.rstrip("\n"))
        listen.anlegen("aufgaben", prio=1, text="neue")
        self.assertTrue(self.lesen_datei("aufgaben.md").startswith(inhalt))

    def test_doppelte_kennung(self):
        inhalt = "- [ ] a1111 | P1 | - | - | - | erste\n- [ ] a1111 | P2 | - | - | - | zweite\n"
        with open(self.pfad("aufgaben.md"), "w", encoding="utf-8") as f:
            f.write(inhalt)
        eintraege, kaputt = listen.lesen("aufgaben")
        self.assertEqual(len(eintraege), 1)
        self.assertEqual(len(kaputt), 1)
        self.assertIn("doppelte", kaputt[0][2])

    # --- Ungültige Werte: Fehler, nichts ändert sich ---

    def test_ungueltiges_datum(self):
        vor = self.lesen_datei("kalender.md") if os.path.exists(self.pfad("kalender.md")) else None
        with self.assertRaises(Fehler):
            listen.anlegen("kalender", datum="2026-02-30", text="x")
        self.assertFalse(os.path.exists(self.pfad("kalender.md")))

    def test_ungueltige_prio(self):
        with self.assertRaises(Fehler):
            listen.anlegen("aufgaben", prio=9, text="x")
        self.assertFalse(os.path.exists(self.pfad("aufgaben.md")))

    def test_zeilenumbruch_im_text(self):
        with self.assertRaises(Fehler):
            listen.anlegen("wuensche", prio=1, text="zeile1\nzeile2")
        self.assertFalse(os.path.exists(self.pfad("wuensche.md")))

    def test_aendern_mit_ungueltigem_wert_andaert_nicht(self):
        eintrag = listen.anlegen("aufgaben", prio=1, text="ok")
        inhalt = self.lesen_datei("aufgaben.md")
        with self.assertRaises(Fehler):
            listen.aendern("aufgaben", eintrag["id"], prio=9)
        self.assertEqual(self.lesen_datei("aufgaben.md"), inhalt)

    # --- Überschneidung von Terminen ---

    def test_ueberschneidung(self):
        listen.anlegen("kalender", datum="2026-12-22", zeit="10:00", dauer="1h", text="Gespräch")
        with self.assertRaises(Fehler) as ctx:
            listen.anlegen("kalender", datum="2026-12-22", zeit="10:30", dauer="1h", text="Konflikt")
        self.assertIn("Gespräch", str(ctx.exception))

    def test_ueber_mitternacht(self):
        listen.anlegen("kalender", datum="2026-12-22", zeit="23:30", dauer="1h", text="spaet")
        with self.assertRaises(Fehler):
            listen.anlegen("kalender", datum="2026-12-23", zeit="00:00", dauer="30m", text="frueh")

    def test_angrenzende_termine_erlaubt(self):
        listen.anlegen("kalender", datum="2026-12-22", zeit="10:00", dauer="1h", text="eins")
        listen.anlegen("kalender", datum="2026-12-22", zeit="11:00", dauer="1h", text="zwei")
        self.assertEqual(len(listen.lesen("kalender")[0]), 2)

    def test_aendern_kollidiert_nicht_mit_sich_selbst(self):
        eintrag = listen.anlegen("kalender", datum="2026-12-22", zeit="10:00", dauer="1h", text="eins")
        listen.aendern("kalender", eintrag["id"], zeit="10:15")
        self.assertEqual(len(listen.lesen("kalender")[0]), 1)

    def test_trotzdem_true(self):
        listen.anlegen("kalender", datum="2026-12-22", zeit="10:00", dauer="1h", text="Gespräch")
        eintrag = listen.anlegen("kalender", trotzdem=True, datum="2026-12-22",
                                 zeit="10:30", dauer="1h", text="Konflikt")
        self.assertEqual(len(listen.lesen("kalender")[0]), 2)
        self.assertEqual(eintrag["text"], "Konflikt")

    def test_termine_ohne_uhrzeit_ueberschneiden_nicht(self):
        listen.anlegen("kalender", datum="2026-12-22", text="ganztägig")
        listen.anlegen("kalender", datum="2026-12-22", text="auch ganztägig")
        self.assertEqual(len(listen.lesen("kalender")[0]), 2)

    # --- anstehend() an den Grenzen ---

    def test_anstehend_grenzen(self):
        listen.anlegen("kalender", datum="2026-12-19", zeit="10:00", dauer="1h", text="vorbei")
        listen.anlegen("kalender", datum="2026-12-20", zeit="10:00", dauer="1h", text="heute")
        listen.anlegen("kalender", datum="2026-12-22", zeit="10:00", dauer="1h", text="grenze")
        listen.anlegen("kalender", datum="2026-12-23", zeit="10:00", dauer="1h", text="draussen")
        listen.anlegen("aufgaben", prio=1, frist="2026-12-19", text="vergaengen")
        listen.anlegen("aufgaben", prio=2, frist="2026-12-20", text="heute_frist")
        listen.anlegen("aufgaben", prio=3, frist="2026-12-22", text="grenze_frist")
        listen.anlegen("aufgaben", prio=4, frist="2026-12-23", text="draussen_frist")
        listen.anlegen("aufgaben", prio=1, frist="2026-12-21", text="erledigt", erledigt=True)
        ergebnis = listen.anstehend(2, "2026-12-20")
        self.assertEqual([t["text"] for t in ergebnis["termine"]], ["heute", "grenze"])
        self.assertEqual([a["text"] for a in ergebnis["aufgaben"]], ["heute_frist", "grenze_frist"])
        self.assertEqual([a["text"] for a in ergebnis["ueberfaellig"]], ["vergaengen"])

    def test_anstehend_sortierung(self):
        listen.anlegen("aufgaben", prio=5, frist="2026-12-20", text="spaat_p5")
        listen.anlegen("aufgaben", prio=1, frist="2026-12-20", text="frueh_p1")
        listen.anlegen("aufgaben", prio=3, frist="2026-12-21", text="spaeter")
        ergebnis = listen.anstehend(1, "2026-12-20")
        self.assertEqual([a["text"] for a in ergebnis["aufgaben"]], ["frueh_p1", "spaat_p5", "spaeter"])

    # --- Fehlende Datei ---

    def test_fehlende_datei_leere_liste(self):
        self.assertEqual(listen.lesen("aufgaben"), ([], []))
        self.assertEqual(listen.lesen("kalender"), ([], []))


if __name__ == "__main__":
    unittest.main()