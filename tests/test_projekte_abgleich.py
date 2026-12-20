#!/usr/bin/env python3
"""projekte/abgleich.py: Daten-Repo einrichten, holen, ändern, schieben, Privatsphäre-Prüfung.

Ohne Netz: als Gegenstelle dient ein lokales `git init --bare`, die HTTP-Antwort von
ist_privat wird eingesetzt. Jeder Test läuft in einem Wegwerf-Ordner mit gesetztem
CLAU_DATEN_DIR und CLAU_GLOBAL_CONF auf eine nicht vorhandene Datei.

   Aufruf: python3 -m unittest tests.test_projekte_abgleich
"""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import urllib.error
from unittest import mock

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)

from projekte import Fehler, abgleich  # noqa: E402

UMGEBUNG = ("GIT_CONFIG_GLOBAL", "GIT_CONFIG_SYSTEM", "GIT_CONFIG", "GIT_AUTHOR_NAME", "GIT_AUTHOR_EMAIL",
            "GIT_COMMITTER_NAME", "GIT_COMMITTER_EMAIL", "GIT_AUTHOR_DATE", "GIT_COMMITTER_DATE",
            "GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "CLAU_DATEN_PRIVAT_OK", "CLAU_DATEN_DIR",
            "CLAU_GLOBAL_CONF")


def sauber():
    """Umgebung ohne git-Erbteile: Tests dürfen nicht von der Shell abhängen, die sie startet."""
    return {name: value for name, value in os.environ.items() if name not in UMGEBUNG}


def git_(*args, cwd):
    """git einer Gegenstelle oder eines zweiten Klons, mit eigener Test-Identität."""
    r = subprocess.run(["git", "-c", "user.name=Test", "-c", "user.email=test@example.invalid", *args],
                       cwd=cwd, env=sauber(), capture_output=True, text=True)
    assert r.returncode == 0, " ".join(args) + "\n" + r.stdout + r.stderr
    return r.stdout


def lies(pfad):
    with open(pfad, encoding="utf-8") as f:
        return f.read()


def schreib(pfad, text):
    with open(pfad, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)


class Antwort:
    """Antwort einer HTTP-Anfrage, die als Kontext benutzt wird."""

    def __init__(self, code):
        self.status = code

    def __enter__(self):
        return self

    def __exit__(self, *argen):
        return False


def http_fehler(code):
    return urllib.error.HTTPError("https://api.github.com/x", code, "f", {}, None)


class Basis(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.mkdtemp(prefix="clau-abgleich.")
        self.addCleanup(shutil.rmtree, self.t, ignore_errors=True)
        self.daten = os.path.join(self.t, "daten")
        self.gegen = os.path.join(self.t, "gegen.git")
        git_("init", "--bare", "-b", "main", self.gegen, cwd=self.t)
        umfeld = sauber()
        umfeld["CLAU_DATEN_DIR"] = self.daten
        umfeld["CLAU_GLOBAL_CONF"] = os.path.join(self.t, "keine-clau.conf")
        self.penv = mock.patch.dict(os.environ, umfeld, clear=True)
        self.penv.start()
        self.addCleanup(self.penv.stop)

    # --- Handreichungen über die echte Modul-Funktion git hinweg

    def aus(self, *args):
        rc, out, err = abgleich.git(*args)
        assert rc == 0, " ".join(args) + "\n" + out + err
        return out.strip()

    def zweig(self):
        return self.aus("symbolic-ref", "--short", "HEAD")

    def kopf(self, rev="HEAD"):
        return self.aus("rev-parse", rev)

    def protokoll(self, rev="HEAD"):
        return self.aus("log", "--format=%s", rev)

    def titel(self, rev="HEAD"):
        return self.protokoll(rev).splitlines()[0]

    def ordner_da(self, *teile):
        return os.path.isdir(os.path.join(*teile))

    def datei_da(self, *teile):
        return os.path.isfile(os.path.join(*teile))

    def offen(self):
        """Änderungen im Arbeitsordner (leere Liste = alles gesichert)."""
        return [zeile for zeile in self.aus("status", "--porcelain=v1", "--untracked-files=all").splitlines() if zeile]

    # --- Gegenstelle und zweite Maschine

    def einrichten(self):
        return abgleich.einrichten("file://" + self.gegen)

    def klon(self, name):
        pfad = os.path.join(self.t, name)
        git_("clone", "-q", self.gegen, pfad, cwd=self.t)
        return pfad

    def anhaengen(self, ordner, datei, zeile, nachricht):
        with open(os.path.join(ordner, datei), "a", encoding="utf-8", newline="\n") as f:
            f.write(zeile + "\n")
        git_("add", "-A", cwd=ordner)
        git_("-c", "commit.gpgsign=false", "commit", "-q", "-m", nachricht, cwd=ordner)

    def schieben(self, ordner):
        git_("push", "-q", "origin", "HEAD", cwd=ordner)

    def gegen_refs(self):
        r = subprocess.run(["git", "for-each-ref", "--format=%(refname)"], cwd=self.gegen, env=sauber(),
                           capture_output=True, text=True)
        assert r.returncode == 0, r.stderr
        return r.stdout.split()


class Einrichten(Basis):
    def test_leeres_repo_bekommt_grundgeruest(self):
        self.assertEqual(self.einrichten(), "file://" + self.gegen)
        for teil in (".gitattributes", "kalender.md", "aufgaben.md", "wuensche.md", "lage.md", "vorgaben.md"):
            self.assertTrue(self.datei_da(self.daten, teil), teil)
        self.assertTrue(self.ordner_da(self.daten, "projekte"))
        self.assertEqual(git_("rev-list", "--count", "main", cwd=self.gegen).strip(), "1")
        self.assertEqual(git_("show", "main:.gitattributes", cwd=self.gegen), lies(os.path.join(self.daten, ".gitattributes")))
        self.assertEqual(self.aus("remote", "get-url", "origin"), "file://" + self.gegen)
        self.assertEqual(abgleich._upstream(), "origin/" + self.zweig())
        self.assertEqual(self.offen(), [])

    def test_gitattributes_hat_union_fuer_die_listen(self):
        self.einrichten()
        text = lies(os.path.join(self.daten, ".gitattributes"))
        for teil in ("kalender.md", "aufgaben.md", "wuensche.md", "projekte/*/verlauf.md", "projekte/*/entscheidungen.md"):
            self.assertIn(teil + " merge=union", text, teil)

    def test_vorhandener_fremder_ordner_bleibt_unberuehrt(self):
        os.makedirs(self.daten)
        schreib(os.path.join(self.daten, "wichtige-notiz.md"), "Handarbeit\n")
        with self.assertRaises(Fehler) as e:
            self.einrichten()
        self.assertIn("existiert schon", str(e.exception))
        self.assertEqual(os.listdir(self.daten), ["wichtige-notiz.md"])
        self.assertEqual(lies(os.path.join(self.daten, "wichtige-notiz.md")), "Handarbeit\n")
        self.assertFalse(self.ordner_da(self.daten, ".git"))
        self.assertEqual(self.gegen_refs(), [])                           # Gegenstelle ist noch leer

    def test_einrichten_ist_wiederholbar_und_fremde_adresse_wehrt_sich(self):
        self.einrichten()
        stand = self.kopf()
        self.assertEqual(self.einrichten(), "file://" + self.gegen)
        self.assertEqual(self.kopf(), stand)
        with self.assertRaises(Fehler):
            abgleich.einrichten("file://" + self.gegen + "/anderes")
        self.assertEqual(self.kopf(), stand)

    def test_datei_an_stelle_des_ordners_bleibt_unberuehrt(self):
        schreib(self.daten, "Handarbeit\n")
        with self.assertRaises(Fehler):
            self.einrichten()
        self.assertEqual(lies(self.daten), "Handarbeit\n")

    def test_ohne_adresse_ist_fehler(self):
        with self.assertRaises(Fehler):
            abgleich.einrichten("  ")


class Holen(Basis):
    def test_beide_klene_haengen_gleichzeitig_an(self):
        self.einrichten()
        zweiter = self.klon("zweiter")
        self.anhaengen(self.daten, "aufgaben.md", "- [ ] a1x2y | P2 | - | - | - | Erste Aufgabe", "a von maschine eins")
        self.anhaengen(zweiter, "aufgaben.md", "- [ ] b3z4w | P3 | - | - | - | Zweite Aufgabe", "b von maschine zwei")
        self.schieben(zweiter)
        self.assertEqual(abgleich.holen(), "ok")
        text = lies(os.path.join(self.daten, "aufgaben.md"))
        self.assertIn("Erste Aufgabe", text)
        self.assertIn("Zweite Aufgabe", text)
        self.assertEqual(self.offen(), [])
        self.assertFalse(self.ordner_da(self.daten, ".git", "rebase-merge"))
        self.assertFalse(self.ordner_da(self.daten, ".git", "rebase-apply"))

    def test_gleiche_zeile_konflikt_ohne_offenen_rebase(self):
        self.einrichten()
        zweiter = self.klon("zweiter")                      # beide stehen noch auf demselben Stand
        schreib(os.path.join(self.daten, "lage.md"), "Status: maschine eins\n")
        git_("add", "-A", cwd=self.daten)
        git_("-c", "commit.gpgsign=false", "commit", "-q", "-m", "lage von maschine eins", cwd=self.daten)
        schreib(os.path.join(zweiter, "lage.md"), "Status: maschine zwei\n")
        git_("add", "-A", cwd=zweiter)
        git_("-c", "commit.gpgsign=false", "commit", "-q", "-m", "lage von maschine zwei", cwd=zweiter)
        self.schieben(zweiter)

        self.assertEqual(abgleich.holen(), "konflikt")
        self.assertEqual(self.titel(), "lage von maschine eins")         # lokaler Commit noch da
        self.assertIn("Status: maschine eins", self.aus("show", "HEAD:lage.md"))
        self.assertIn("Status: maschine zwei", self.aus("show", "origin/main:lage.md"))   # fremde Arbeit auch da
        self.assertEqual(self.offen(), [])                               # kein halber Merge im Arbeitsordner
        self.assertFalse(self.ordner_da(self.daten, ".git", "rebase-merge"))
        self.assertFalse(self.ordner_da(self.daten, ".git", "rebase-apply"))
        aufgerufen = []
        ergebnis, status = abgleich.aendern(lambda: aufgerufen.append(1), "soll nicht laufen")
        self.assertEqual(status, "konflikt")
        self.assertEqual(aufgerufen, [1])   # läuft trotzdem, wird lokal gesichert

    def test_bei_konflikt_geht_die_aenderung_nicht_verloren(self):
        abgleich.einrichten(self.gegen)
        lage = os.path.join(self.daten, "lage.md")
        zweiter = os.path.join(self.t, "zweiter")
        git_("clone", "-q", self.gegen, zweiter, cwd=self.t)
        schreib(os.path.join(zweiter, "lage.md"), "# Lage B\n")
        git_("commit", "-qam", "b", cwd=zweiter)
        git_("push", "-q", cwd=zweiter)
        schreib(lage, "# Lage A\n")
        neu = os.path.join(self.daten, "wuensche.md")
        ergebnis, status = abgleich.aendern(lambda: schreib(neu, "# neu\n") or "fertig", "Wunsch")
        self.assertEqual((ergebnis, status), ("fertig", "konflikt"))
        self.assertEqual(git_("show", "HEAD:wuensche.md", cwd=self.daten), "# neu\n")
        self.assertEqual(git_("status", "--porcelain", cwd=self.daten), "")

    def test_oeffentliches_repo_wird_nicht_eingerichtet(self):
        with mock.patch.object(abgleich, "ist_privat", return_value=False):
            with self.assertRaises(Fehler):
                abgleich.einrichten(self.gegen)
        self.assertFalse(os.path.exists(self.daten))

    def test_gegenstelle_weg_status_offline_und_spaeter_nachgeschoben(self):
        self.einrichten()
        os.rename(self.gegen, os.path.join(self.t, "zu"))

        def andern():
            with open(os.path.join(self.daten, "aufgaben.md"), "a", encoding="utf-8", newline="\n") as f:
                f.write("- [ ] c5v6u | P1 | - | - | - | Nachholen\n")
            return "erledigt"

        ergebnis, status = abgleich.aendern(andern, "Aufgabe angelegt")
        self.assertEqual((ergebnis, status), ("erledigt", "offline"))
        self.assertIn("Nachholen", lies(os.path.join(self.daten, "aufgaben.md")))
        self.assertEqual(self.titel(), "Aufgabe angelegt")
        self.assertEqual(abgleich.zustand()["nicht_geschoben"], 1)

        os.rename(os.path.join(self.t, "zu"), self.gegen)
        self.assertEqual(abgleich.schieben(), "ok")
        self.assertEqual(abgleich.zustand()["nicht_geschoben"], 0)
        self.assertIn("Nachholen", git_("show", "main:aufgaben.md", cwd=self.gegen))

    def test_aendern_ohne_aenderung_ist_unveraendert(self):
        self.einrichten()
        self.assertEqual(abgleich.aendern(lambda: "nichts", "leer"), ("nichts", "unveraendert"))
        self.assertEqual(len(self.protokoll().splitlines()), 1)


class Aendern(Basis):
    def test_wirft_die_funktion_sind_ihre_halben_aenderungen_weg(self):
        self.einrichten()
        schreib(os.path.join(self.daten, "nutzer.md"), "Handarbeit\n")
        stand = self.kopf()

        def halbfertig():
            with open(os.path.join(self.daten, "aufgaben.md"), "a", encoding="utf-8", newline="\n") as f:
                f.write("- [ ] d7b8c | P2 | - | - | - | Halb geschrieben\n")
            schreib(os.path.join(self.daten, "neu.md"), "Halb geschrieben\n")
            raise ValueError("Die Funktion wirft.")

        with self.assertRaises(ValueError):
            abgleich.aendern(halbfertig, "sollte nicht committet werden")
        self.assertNotIn("Halb geschrieben", lies(os.path.join(self.daten, "aufgaben.md")))
        self.assertFalse(self.datei_da(self.daten, "neu.md"))
        self.assertTrue(self.datei_da(self.daten, "nutzer.md"))
        self.assertEqual(lies(os.path.join(self.daten, "nutzer.md")), "Handarbeit\n")
        self.assertIn("nutzer.md", self.aus("show", "--name-only", "HEAD"))   # Handarbeit ist als Commit gesichert
        self.assertNotIn("sollte nicht committet werden", self.protokoll())
        self.assertIn("Offene Änderungen vor clau", self.protokoll())
        self.assertNotEqual(self.kopf(), stand)
        self.assertEqual(self.offen(), [])


class Privat(Basis):
    def test_github_antworten(self):
        self.einrichten()
        url = "https://github.com/vorn-hinten/daten"
        with mock.patch("urllib.request.urlopen", return_value=Antwort(200)) as hol:
            self.assertIs(abgleich.ist_privat(url), False)
        self.assertIn("/repos/vorn-hinten/daten", hol.call_args[0][0].full_url)
        with mock.patch("urllib.request.urlopen", side_effect=http_fehler(404)):
            self.assertIs(abgleich.ist_privat(url), True)
        with mock.patch("urllib.request.urlopen", side_effect=http_fehler(403)):
            self.assertIs(abgleich.ist_privat("https://github.com/vorn-hinten/andere"), None)
        with mock.patch("urllib.request.urlopen", side_effect=OSError("kein Netz")):
            self.assertIs(abgleich.ist_privat("https://github.com/vorn-hinten/netz"), None)

    def test_privates_gilt_eine_stunde(self):
        self.einrichten()
        url = "https://github.com/vorn-hinten/daten.git"
        with mock.patch("urllib.request.urlopen", side_effect=http_fehler(404)):
            self.assertIs(abgleich.ist_privat(url), True)
        with mock.patch("urllib.request.urlopen", side_effect=OSError("kein Netz")):
            self.assertIs(abgleich.ist_privat(url), True)                 # Zwischenspeicher im .git-Ordner
        self.assertTrue(self.datei_da(self.daten, ".git", abgleich.PRIVAT_DATEI))
        self.assertNotIn(abgleich.PRIVAT_DATEI, self.aus("ls-files"))
        os.utime(os.path.join(self.daten, ".git", abgleich.PRIVAT_DATEI), (0, 0))
        with mock.patch("urllib.request.urlopen", side_effect=OSError("kein Netz")):
            self.assertIs(abgleich.ist_privat(url), None)                 # nach einer Stunde wird wieder gefragt

    def test_oertliche_gegenstelle_und_andere_server(self):
        self.assertIs(abgleich.ist_privat("file://" + self.gegen), True)
        self.assertIs(abgleich.ist_privat(self.gegen), True)
        with mock.patch.dict(os.environ, {"CLAU_DATEN_PRIVAT_OK": ""}):
            self.assertIs(abgleich.ist_privat("https://git.example.org/daten.git"), None)
            self.assertIs(abgleich.ist_privat("git@example.org:daten.git"), None)
            self.assertIs(abgleich.ist_privat(""), None)
        with mock.patch.dict(os.environ, {"CLAU_DATEN_PRIVAT_OK": "1"}):
            self.assertIs(abgleich.ist_privat("https://git.example.org/daten.git"), True)


class Schieben(Basis):
    def test_oeffentlich_es_wird_nicht_geschoben(self):
        self.einrichten()
        with mock.patch.object(abgleich, "ist_privat", return_value=False):
            def andern():
                schreib(os.path.join(self.daten, "lage.md"), "Status: privat gedacht\n")
            ergebnis, status = abgleich.aendern(andern, "Lage geändert")
        self.assertEqual(status, "nicht_privat")
        self.assertEqual(self.titel(), "Lage geändert")                  # Commit bleibt lokal
        self.assertEqual(git_("rev-list", "--count", "main", cwd=self.gegen).strip(), "1")
        self.assertNotIn("privat gedacht", git_("show", "main:lage.md", cwd=self.gegen))
        self.assertEqual(abgleich.zustand()["nicht_geschoben"], 1)

    def test_pruefung_offen_wird_nicht_geschoben(self):
        self.einrichten()
        with mock.patch.object(abgleich, "ist_privat", return_value=None):
            def andern():
                schreib(os.path.join(self.daten, "lage.md"), "Status | offen\n")
            _, status = abgleich.aendern(andern, "Lage")
        self.assertEqual(status, "pruefung_offen")
        self.assertEqual(git_("rev-list", "--count", "main", cwd=self.gegen).strip(), "1")

    def test_ohne_remote_wird_nichts_versucht(self):
        self.einrichten()
        self.aus("remote", "remove", "origin")
        self.assertEqual(abgleich.schieben(), "ohne_remote")
        self.assertEqual(abgleich.holen(), "ohne_remote")


class Zustand(Basis):
    def test_ohne_einrichtung_ist_nichts_zu_machen(self):
        leer = abgleich.zustand()
        self.assertEqual(leer["eingerichtet"], False)
        self.assertEqual(leer["url"], "")
        self.assertEqual(leer["nicht_geschoben"], 0)
        self.assertEqual(leer["letzter_stand"], "")
        self.assertEqual(leer["ordner"], self.daten)
        for befehl in (abgleich.holen, abgleich.schieben):
            with self.assertRaises(Fehler):
                befehl()
        with self.assertRaises(Fehler):
            abgleich.aendern(lambda: None, "nichts")
        with self.assertRaises(Fehler):
            abgleich.aendern("keine Funktion", "nichts")

    def test_zustand_nach_dem_einrichten(self):
        self.einrichten()
        gefuellt = abgleich.zustand()
        self.assertEqual(gefuellt["eingerichtet"], True)
        self.assertEqual(gefuellt["url"], "file://" + self.gegen)
        self.assertIs(gefuellt["privat"], True)
        self.assertEqual(gefuellt["nicht_geschoben"], 0)
        self.assertRegex(gefuellt["letzter_stand"], r"^\d{4}-\d{2}-\d{2}T")

    def test_sperre_liegt_im_git_ordner_und_wird_nicht_committet(self):
        self.einrichten()
        self.assertFalse(self.datei_da(self.daten, abgleich.SPERRDATEI))
        with abgleich._sperre():
            self.assertTrue(self.datei_da(self.daten, ".git", abgleich.SPERRDATEI))
        self.assertNotIn(abgleich.SPERRDATEI, self.aus("ls-files"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
