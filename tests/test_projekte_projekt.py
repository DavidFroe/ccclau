"""Tests für projekte/projekt.py (docs/PROJEKTE.md)."""
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from projekte import Fehler, im_prompt, listen, projekt  # noqa: E402


class ProjektTest(unittest.TestCase):
    def setUp(self):
        self.ordner = tempfile.mkdtemp(prefix="clau-projekt-")
        os.environ["CLAU_DATEN_DIR"] = self.ordner
        os.environ["CLAU_GLOBAL_CONF"] = os.path.join(self.ordner, "clau.conf")

    def tearDown(self):
        shutil.rmtree(self.ordner, ignore_errors=True)

    def pfad(self, *teile):
        return os.path.join(self.ordner, *teile)

    def lesen_datei(self, *teile):
        with open(self.pfad(*teile), encoding="utf-8") as f:
            return f.read()

    # --- anlegen, liste, lesen ---

    def test_anlegen_und_lesen(self):
        projekt.anlegen("bewerbung", "Bewerbung", "Unterlagen fertig machen")
        ordner = self.pfad("projekte", "bewerbung")
        text = self.lesen_datei("projekte", "bewerbung", "superprompt.md")
        self.assertTrue(text.startswith("# Bewerbung\n"))
        self.assertIn("Unterlagen fertig machen", text)
        self.assertIn("## Woran wir Erfolg erkennen", text)
        for unter in ("prozesse", "anhang", "runden"):
            self.assertTrue(os.path.isdir(os.path.join(ordner, unter)))
        info = projekt.lesen("bewerbung")
        self.assertEqual(info["name"], "bewerbung")
        self.assertEqual(info["titel"], "Bewerbung")
        self.assertEqual(info["superprompt"], text)
        self.assertEqual(info["prozesse"], [])
        self.assertEqual(info["anhaenge"], [])
        self.assertEqual(info["letzte_runde"], "")

    def test_vorlage_aendert_nicht_anderswo(self):
        projekt.anlegen("p1", "Erste {titel}", "{ziel}")
        text = self.lesen_datei("projekte", "p1", "superprompt.md")
        self.assertIn("Erste {titel}", text)
        self.assertIn("{ziel}", text)

    def test_doppelt_anlegen_gibt_fehler(self):
        projekt.anlegen("bewerbung", "Bewerbung")
        with self.assertRaises(Fehler):
            projekt.anlegen("bewerbung", "Bewerbung")

    def test_ungueltige_namen(self):
        for name in ("Bewerbung", "../x", "", "a b", "x" * 41, "-start"):
            with self.assertRaises(Fehler):
                projekt.anlegen(name, "Titel")
        self.assertEqual(projekt.liste(), [])

    def test_liste_mit_offenen_aufgaben(self):
        projekt.anlegen("bewerbung", "Bewerbung")
        projekt.anlegen("umzug", "Umzug")
        listen.anlegen("aufgaben", prio=1, projekt="bewerbung", text="Unterlagen")
        listen.anlegen("aufgaben", prio=2, projekt="bewerbung", text="Anruf", erledigt=True)
        listen.anlegen("aufgaben", prio=3, text="ohne Projekt")
        self.assertEqual(projekt.liste(), [
            {"name": "bewerbung", "titel": "Bewerbung", "prozesse": 0,
             "offene_aufgaben": 1, "letzte_runde": ""},
            {"name": "umzug", "titel": "Umzug", "prozesse": 0,
             "offene_aufgaben": 0, "letzte_runde": ""}])

    def test_lesen_von_fehlendem_projekt(self):
        with self.assertRaises(Fehler):
            projekt.lesen("gibtsnicht")

    # --- superprompt und prozesse ---

    def test_superprompt_schreiben(self):
        projekt.anlegen("p1", "Titel")
        projekt.superprompt_schreiben("p1", "# Neuer Titel\n\nNeuer Text\n")
        info = projekt.lesen("p1")
        self.assertEqual(info["titel"], "Neuer Titel")
        self.assertEqual(info["superprompt"], "# Neuer Titel\n\nNeuer Text\n")

    def test_prozess_mit_im_prompt_nein(self):
        projekt.anlegen("p1", "Titel")
        projekt.prozess_schreiben("p1", "recherche", "im_prompt: nein\n\nGeheim\n")
        projekt.prozess_schreiben("p1", "plan", "Normaler Prozess\n")
        self.assertFalse(im_prompt(projekt.prozess_lesen("p1", "recherche")))
        self.assertTrue(im_prompt(projekt.prozess_lesen("p1", "plan")))
        self.assertEqual(projekt.lesen("p1")["prozesse"], [("plan", True), ("recherche", False)])
        self.assertEqual(projekt.liste()[0]["prozesse"], 2)

    def test_prozess_lesen_fehlend(self):
        projekt.anlegen("p1", "Titel")
        self.assertEqual(projekt.prozess_lesen("p1", "gibtsnicht"), "")

    # --- Anhänge ---

    def test_anhang_text(self):
        projekt.anlegen("p1", "Titel")
        name = projekt.anhang_text("p1", "notiz.md", "Inhalt")
        self.assertEqual(name, "notiz.md")
        self.assertEqual(self.lesen_datei("projekte", "p1", "anhang", "notiz.md"), "Inhalt")
        self.assertEqual(projekt.lesen("p1")["anhaenge"], ["notiz.md"])

    def test_anhang_wird_nicht_ueberschrieben(self):
        projekt.anlegen("p1", "Titel")
        projekt.anhang_text("p1", "notiz.md", "erste")
        name = projekt.anhang_text("p1", "notiz.md", "zweite")
        self.assertEqual(name, "notiz-2.md")
        self.assertEqual(self.lesen_datei("projekte", "p1", "anhang", "notiz.md"), "erste")
        self.assertEqual(self.lesen_datei("projekte", "p1", "anhang", "notiz-2.md"), "zweite")

    def test_anhang_falsche_endung(self):
        projekt.anlegen("p1", "Titel")
        for datei in ("notiz.pdf", "notiz", "notiz.exe.md.exe"):
            with self.assertRaises(Fehler):
                projekt.anhang_text("p1", datei, "Inhalt")
        self.assertEqual(projekt.lesen("p1")["anhaenge"], [])

    def test_anhang_zu_gross(self):
        projekt.anlegen("p1", "Titel")
        with self.assertRaises(Fehler):
            projekt.anhang_text("p1", "gross.md", "x" * (projekt.MAX_ANHANG + 1))
        self.assertEqual(projekt.lesen("p1")["anhaenge"], [])

    def test_anhang_datei_kopiert(self):
        projekt.anlegen("p1", "Titel")
        quelle = self.pfad("quelldatei.txt")
        with open(quelle, "w", encoding="utf-8") as f:
            f.write("aus einer Datei")
        name = projekt.anhang_datei("p1", quelle)
        self.assertEqual(name, "quelldatei.txt")
        self.assertEqual(self.lesen_datei("projekte", "p1", "anhang", "quelldatei.txt"), "aus einer Datei")
        name = projekt.anhang_datei("p1", quelle)
        self.assertEqual(name, "quelldatei-2.txt")
        self.assertEqual(projekt.lesen("p1")["anhaenge"], ["quelldatei-2.txt", "quelldatei.txt"])

    def test_anhang_datei_falsche_endung(self):
        projekt.anlegen("p1", "Titel")
        quelle = self.pfad("quelldatei.pdf")
        with open(quelle, "w", encoding="utf-8") as f:
            f.write("x")
        with self.assertRaises(Fehler):
            projekt.anhang_datei("p1", quelle)

    # --- Symlink aus dem Projektordner hinaus ---

    def test_symlink_hinaus_abgelehnt(self):
        projekt.anlegen("p1", "Titel")
        aussen = tempfile.mkdtemp(prefix="clau-aussen-")
        self.addCleanup(shutil.rmtree, aussen, ignore_errors=True)
        os.rmdir(self.pfad("projekte", "p1", "anhang"))
        os.symlink(aussen, self.pfad("projekte", "p1", "anhang"))
        with self.assertRaises(Fehler):
            projekt.anhang_text("p1", "notiz.md", "Inhalt")
        self.assertEqual(os.listdir(aussen), [])

    def test_symlink_prozess_hinaus_abgelehnt(self):
        projekt.anlegen("p1", "Titel")
        aussen = tempfile.mkdtemp(prefix="clau-aussen-")
        self.addCleanup(shutil.rmtree, aussen, ignore_errors=True)
        os.symlink(os.path.join(aussen, "geheim.md"),
                   self.pfad("projekte", "p1", "prozesse", "geheim.md"))
        with self.assertRaises(Fehler):
            projekt.prozess_schreiben("p1", "geheim", "Inhalt")
        self.assertEqual(os.listdir(aussen), [])

    # --- Verlauf, Entscheidungen, Runden ---

    def test_notieren_haengt_an(self):
        projekt.anlegen("p1", "Titel")
        projekt.notieren("p1", "verlauf", "Erste Notiz", "2026-12-20")
        projekt.notieren("p1", "verlauf", "Zweite Notiz", "2026-12-21")
        projekt.notieren("p1", "entscheidungen", "Entschieden", "2026-12-21")
        self.assertEqual(self.lesen_datei("projekte", "p1", "verlauf.md"),
                         "## 2026-12-20\n\nErste Notiz\n\n## 2026-12-21\n\nZweite Notiz\n")
        self.assertEqual(self.lesen_datei("projekte", "p1", "entscheidungen.md"),
                         "## 2026-12-21\n\nEntschieden\n")

    def test_notieren_unbekannte_art(self):
        projekt.anlegen("p1", "Titel")
        with self.assertRaises(Fehler):
            projekt.notieren("p1", "tagebuch", "x", "2026-12-20")

    def test_notieren_ungueltiges_datum(self):
        projekt.anlegen("p1", "Titel")
        with self.assertRaises(Fehler):
            projekt.notieren("p1", "verlauf", "x", "20.12.2026")

    def test_zweite_antwort_ueberschreibt_nicht(self):
        projekt.anlegen("p1", "Titel")
        pfad1 = projekt.antwort_ablegen("p1", "erste Antwort", "2026-12-20")
        pfad2 = projekt.antwort_ablegen("p1", "zweite Antwort", "2026-12-20")
        self.assertEqual(os.path.basename(pfad1), "antwort.md")
        self.assertEqual(os.path.basename(pfad2), "antwort-2.md")
        self.assertEqual(self.lesen_datei("projekte", "p1", "runden", "2026-12-20", "antwort.md"), "erste Antwort")
        self.assertEqual(self.lesen_datei("projekte", "p1", "runden", "2026-12-20", "antwort-2.md"), "zweite Antwort")
        self.assertEqual(projekt.lesen("p1")["letzte_runde"], "2026-12-20")

    def test_antwort_ungueltiges_datum(self):
        projekt.anlegen("p1", "Titel")
        with self.assertRaises(Fehler):
            projekt.antwort_ablegen("p1", "x", "2026-13-45")


if __name__ == "__main__":
    unittest.main()