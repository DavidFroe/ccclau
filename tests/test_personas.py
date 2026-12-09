#!/usr/bin/env python3
"""Personas: Härtungsklausel überall, kurz genug, Fremdvorlagen mit Lizenz belegt."""
import os, re, unittest

R = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
P = os.path.join(R, "personas")
V = os.path.join(R, "subagenten", "vorlagen")


def lies(p):
    with open(p, encoding="utf-8") as f:
        return f.read()


class Personas(unittest.TestCase):
    def namen(self):
        return [n for n in sorted(os.listdir(P)) if n.endswith(".md") and n[0] not in "_R"]

    def test_vorhanden(self):
        self.assertTrue({"archivar.md", "posteingang.md", "verwalter.md", "tutor.md", "fristen.md", "tagesueberblick.md", "recherche.md", "sparring.md", "haushalt.md"} <= set(self.namen()))

    def test_haertung_wortgleich(self):
        h = lies(os.path.join(P, "_haertung.md")).strip()
        for n in self.namen():
            self.assertIn(h, lies(os.path.join(P, n)), n)

    def test_laenge_und_aufbau(self):
        for n in self.namen():
            t = lies(os.path.join(P, n))
            # Nutzer sehen den Text ohne <!-- nur-admin -->-Abschnitte: der muss kurz bleiben (Kontext klein)
            nutzer = re.sub(r"<!-- nur-admin -->.*?<!-- /nur-admin -->", "", t, flags=re.S)
            self.assertLess(len(nutzer.split()), 400, n)
            # gesamt inkl. nur-admin-Abschnitt (verwalter ist mit der Admin-Anleitung länger); Nutzer-Text oben < 400
            self.assertLess(len(t.split()), 1100, n)
            self.assertIn("## Beispiele", t, n)
            self.assertIn("## Darf", t, n)

    def test_keine_geheimnisse(self):
        for n in self.namen():
            t = lies(os.path.join(P, n))
            self.assertIsNone(re.search(r"\b(?:\d{1,3}\.){3}\d{1,3}\b|ghp_|sk-[A-Za-z0-9]{8}", t), n)


class SubagentenHaertung(unittest.TestCase):
    def test_klausel_in_jeder_vorlage(self):
        h = lies(os.path.join(V, "_haertung_subagent.md")).strip()
        skip = {"LICENSE", "NOTICE", "README.md", "LIZENZEN.md", "SHA256SUMS-UPSTREAM", "_haertung_subagent.md"}
        n = 0
        for d, _, fs in os.walk(V):
            for f in fs:
                if f.endswith(".md") and f not in skip:
                    n += 1
                    self.assertIn(h, lies(os.path.join(d, f)), os.path.join(d, f))
        self.assertGreater(n, 10)
        for a in ("triage", "datenschutz", "doku", "uebersetzung", "review"):
            self.assertIn(h, lies(os.path.join(R, "subagenten", "subagent_%s.md" % a)), a)


class Kurzfassungen(unittest.TestCase):
    def test_kurz_und_gehaertet(self):
        h = lies(os.path.join(V, "_haertung_subagent.md")).strip()
        K = os.path.join(R, "subagenten", "kurz")
        namen = [n for n in sorted(os.listdir(K)) if n.endswith("_kurz.md")]
        self.assertEqual(len(namen), 7)
        for n in namen:
            t = lies(os.path.join(K, n))
            self.assertLess(len(t.split()), 400, n)
            self.assertIn(h, t, n)
            for k in ("## Beispiel", "## Wenn nichts zu finden ist", "## Abgabe", "rechte:"):
                self.assertIn(k, t, n)


class Lizenzen(unittest.TestCase):
    def test_jeder_ordner_hat_lizenz_und_eintrag(self):
        tabelle = lies(os.path.join(V, "LIZENZEN.md"))
        for d in sorted(os.listdir(V)):
            pfad = os.path.join(V, d)
            if os.path.isdir(pfad):
                self.assertTrue(os.path.isfile(os.path.join(pfad, "LICENSE")), d)
                self.assertIn("`%s/`" % d, tabelle, d)


if __name__ == "__main__":
    unittest.main()
