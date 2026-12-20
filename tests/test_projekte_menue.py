"""projekte/menue.py: das Nummern-Menü, mit eingespielten Eingaben und lokaler Gegenstelle (docs/PROJEKTE.md)."""
import contextlib
import datetime
import io
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from projekte import Fehler, abgleich, listen, menue, projekt  # noqa: E402
from tests import test_projekte_dienste  # noqa: E402


class MenueTest(test_projekte_dienste.Basis):
    def setUp(self):
        super().setUp()
        self.einrichten()

    def spiele(self, *eingaben, editor=None):
        """Menü mit diesen Eingaben durchlaufen; gibt die Ausgabe zurück. Danach ist die Eingabe zu Ende."""
        folge = iter(eingaben)

        def eingabe(text=""):
            print(text, end="")
            try:
                return next(folge)
            except StopIteration:
                raise EOFError

        aus = io.StringIO()
        with contextlib.redirect_stdout(aus), mock.patch("builtins.input", eingabe), \
                mock.patch.object(menue, "_editor", editor or (lambda text, name: None)):
            self.assertEqual(menue.starten(), 0)
        return aus.getvalue()

    def test_projekt_anlegen_und_aufgabe_darin(self):
        aus = self.spiele("n", "Umzug für Öl", "", "Alles drin", "2", "n", "Kartons", "1", "24.12.2030", "30m",
                          "0", "0", "0")
        self.assertIn("umzug-fuer-oel", aus)
        e = listen.lesen("aufgaben")[0][0]
        self.assertEqual((e["text"], e["prio"], e["frist"], e["projekt"]),
                         ("Kartons", 1, "2030-12-24", "umzug-fuer-oel"))
        self.assertEqual(self.aus("rev-list", "--count", "@{u}..HEAD"), "0")

    def test_aufgabe_aendern_erledigen_loeschen(self):
        for text in ("eins", "zwei", "drei"):
            listen.anlegen("aufgaben", prio={"eins": 1, "zwei": 2, "drei": 3}[text], text=text)
        self.spiele("a", "1", "1", "EINS", "3", "2030-01-02", "0", "e2", "d2", "0", "0")
        stand = {e["text"]: e for e in listen.lesen("aufgaben")[0]}
        self.assertEqual(stand["EINS"]["frist"], "2030-01-02")
        self.assertTrue(stand["zwei"]["erledigt"])
        self.assertNotIn("drei", stand)

    def test_frist_leeren(self):
        listen.anlegen("aufgaben", prio=1, frist="2030-01-02", text="x")
        self.spiele("a", "1", "3", "-")
        self.assertFalse(listen.lesen("aufgaben")[0][0]["frist"])

    def test_ueberschneidung_wird_gefragt(self):
        listen.anlegen("kalender", datum="2030-01-02", zeit="10:00", dauer="1h", text="A")
        neu = ("n", "B", "2.1.2030", "10:30", "1h", "")
        self.spiele("k", *neu, "n")
        self.assertEqual(len(listen.lesen("kalender")[0]), 1)
        self.spiele("k", *neu, "j")
        self.assertEqual(len(listen.lesen("kalender")[0]), 2)

    def test_superprompt_bearbeiten(self):
        projekt.anlegen("demo", "Demo")
        aus = self.spiele("1", "1", editor=lambda text, name: text + "\nNeu dazu\n")
        self.assertIn("✅", aus)
        self.assertIn("Neu dazu", projekt.lesen("demo")["superprompt"])
        self.assertIn("Nichts geändert", self.spiele("1", "1", editor=lambda text, name: text))

    def test_gleichzeitige_aenderung_wird_nicht_still_ueberschrieben(self):
        projekt.anlegen("demo", "Demo")

        def editor(text, name):
            projekt.superprompt_schreiben("demo", "vom Handy\n")
            return "von hier\n"
        aus = self.spiele("1", "1", "n", editor=editor)
        self.assertIn("woanders geändert", aus)
        self.assertEqual(projekt.lesen("demo")["superprompt"], "vom Handy\n")

    def test_prozess_anlegen_und_loeschen(self):
        projekt.anlegen("demo", "Demo")
        self.spiele("1", "3", "n", "ablauf", editor=lambda text, name: "# Ablauf\n")
        self.assertEqual(projekt.lesen("demo")["prozesse"], [("ablauf", True)])
        self.spiele("1", "3", "d1")
        self.assertEqual(projekt.lesen("demo")["prozesse"], [])
        with self.assertRaises(Fehler):
            projekt.datei_entfernen("demo", "prozesse/../superprompt.md")

    def test_master_prompt_ansehen_und_ablegen(self):
        projekt.anlegen("demo", "Demo")
        aus = self.spiele("1", "7", "Was zuerst?", "1", "2")
        self.assertIn("# Auftrag", aus)
        self.assertIn("Was zuerst?", aus)
        self.assertTrue(os.listdir(os.path.join(self.daten, "projekte", "demo", "runden")))

    def test_falsche_eingaben_beenden_nichts(self):
        aus = self.spiele("99", "a", "d7", "n", "Text", "9", "", "", "", "0", "0")
        self.assertIn("Das gibt es hier nicht: 99", aus)
        self.assertIn("❌ Wichtigkeit ungültig", aus)

    def test_datum_eingabe(self):
        heute = datetime.date(2026, 12, 20)
        for text, soll in (("heute", "2026-12-20"), ("Morgen", "2026-12-21"), ("24.12.", "2026-12-24"),
                           ("3.1", "2027-01-03"), ("3.1.27", "2027-01-03"), ("2026-12-24", "2026-12-24"),
                           ("29.2.", None), ("31.2.2027", None)):
            if soll:
                self.assertEqual(menue.datum_eingabe(text, heute), soll)
            else:
                with self.assertRaises(Fehler):
                    menue.datum_eingabe(text, heute)


class OhneRepo(test_projekte_dienste.Basis):
    spiele = MenueTest.spiele

    def test_einrichten_aus_dem_menue(self):
        self.assertIn("noch keins eingerichtet", self.spiele(""))
        self.spiele("file://" + self.gegen, "0")
        self.assertTrue(abgleich.zustand()["eingerichtet"])


if __name__ == "__main__":
    unittest.main()
