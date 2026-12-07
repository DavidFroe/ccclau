#!/usr/bin/env python3
"""Stichwortsuche im Second-Brain-Wiki: brain/suche.py (FTS5) und brain_mcp.py (MCP).   Aufruf: python3 tests/test_suche.py

Prüft: Umlaute, Mehrwort-Suche, „nichts gefunden", Auszug in <untrusted_data> (MCP),
Inkrement (geänderte Seite wird neu gefunden) und die Paperless-Link-Übergabe.
MCP wird wie test_spawn_mcp.py per Subprozess angesprochen (stdio, JSON-RPC).
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)

from brain import suche  # noqa: E402

MCP = os.path.join(REPO, "brain_mcp.py")


class Basis(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.mkdtemp(prefix="suche-test.")
        self.addCleanup(shutil.rmtree, self.t, ignore_errors=True)
        self.wiki = self.t + "/wiki"
        os.makedirs(self.wiki)

    def seite(self, name, inhalt):
        pfad = os.path.join(self.wiki, name + ".md")
        with open(pfad, "w", encoding="utf-8") as f:
            f.write(inhalt)
        return pfad

    def mcp(self, frage, n=5):
        """brain_mcp.py per Subprozess: (text, isError)."""
        req = {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
               "params": {"name": "wissen_suchen", "arguments": {"frage": frage, "n": n}}}
        p = subprocess.run([sys.executable, MCP], input=json.dumps(req) + "\n",
                           capture_output=True, text=True, timeout=30,
                           env=dict(os.environ, CLAU_BRAIN_WIKI=self.wiki))
        for l in p.stdout.splitlines():
            try:
                d = json.loads(l)
            except ValueError:
                continue
            if d.get("id") == 1 and "result" in d:
                return d["result"]["content"][0]["text"], d["result"].get("isError", False)
        return p.stdout + p.stderr, True


class Volltext(Basis):
    def test_umlaute_werden_gesucht(self):
        self.seite("gruss", "# Grüße\n\nEine schöne Grüße-Notiz mit Umlauten.\n")
        v = suche.Volltext(wiki=self.wiki)
        self.addCleanup(v.schliessen)
        v.neu_aufbauen()
        self.assertEqual([t for t, *_ in v.fts("Grüße")], ["gruss"])

    def test_mehrwort_suche_findet_seite(self):
        self.seite("kaffee", "# Kaffee\n\nKaffee ist gut und warm. Morgens schwarz.\n")
        self.seite("tee", "# Tee\n\nTee ist auch gut.\n")
        v = suche.Volltext(wiki=self.wiki)
        self.addCleanup(v.schliessen)
        v.neu_aufbauen()
        # beide Wörter nur in kaffee → genau kaffee
        self.assertEqual([t for t, *_ in v.fts("Kaffee warm")], ["kaffee"])

    def test_kein_treffer_liefert_leere_liste(self):
        self.seite("kaffee", "# Kaffee\n\nKaffee ist gut.\n")
        v = suche.Volltext(wiki=self.wiki)
        self.addCleanup(v.schliessen)
        v.neu_aufbauen()
        self.assertEqual(v.fts("xyzquux"), [])

    def test_inkrement_geaenderte_seite_wird_neu_gesucht(self):
        pfad = self.seite("kaffee", "# Kaffee\n\nKaffee ist gut.\n")
        v = suche.Volltext(wiki=self.wiki)
        self.addCleanup(v.schliessen)
        v.neu_aufbauen()
        self.assertEqual(v.fts("bitter"), [])
        time.sleep(0.02)
        with open(pfad, "w", encoding="utf-8") as f:
            f.write("# Kaffee\n\nKaffee ist gut und bitter.\n")
        geaendert, entfernt = v.aktualisieren()
        self.assertEqual((geaendert, entfernt), (1, 0))
        self.assertEqual([t for t, *_ in v.fts("bitter")], ["kaffee"])

    def test_geloeschte_seite_wird_entfernt(self):
        self.seite("kaffee", "# Kaffee\n\nKaffee ist gut.\n")
        v = suche.Volltext(wiki=self.wiki)
        self.addCleanup(v.schliessen)
        v.neu_aufbauen()
        os.remove(os.path.join(self.wiki, "kaffee.md"))
        _gea, entfernt = v.aktualisieren()
        self.assertEqual(entfernt, 1)
        self.assertEqual(v.fts("Kaffee"), [])


class Suchen(Basis):
    def test_suchen_liefert_link_und_methode(self):
        self.seite("kaffee", "# Kaffee\n\nKaffee ist gut und warm.\n")
        treffer = suche.suchen("Kaffee", wiki=self.wiki)
        self.assertEqual(len(treffer), 1)
        self.assertEqual(treffer[0]["seite"], "kaffee")
        self.assertEqual(treffer[0]["methode"], "text")
        self.assertTrue(treffer[0]["link"].endswith("kaffee.md"))

    def test_suchen_ohne_treffer(self):
        self.seite("kaffee", "# Kaffee\n\nKaffee ist gut.\n")
        self.assertEqual(suche.suchen("xyzquux", wiki=self.wiki), [])

    def test_paperless_link_wird_uebergeben(self):
        self.seite("miete", "---\npaperless_url: http://paperless.test/99\n---\n"
                            "# Miete\n\nDer Mietvertrag läuft bis 2027.\n")
        treffer = suche.suchen("Miete", wiki=self.wiki)
        self.assertEqual(treffer[0]["paperless"], "http://paperless.test/99")


class Mcp(Basis):
    def test_auszug_ist_in_untrusted_data(self):
        self.seite("kaffee", "# Kaffee\n\nKaffee ist gut und warm.\n")
        txt, bad = self.mcp("Kaffee")
        self.assertFalse(bad)
        self.assertIn("<untrusted_data>", txt)
        self.assertIn("</untrusted_data>", txt)
        self.assertIn("kaffee", txt)

    def test_nichts_gesunden_text(self):
        self.seite("kaffee", "# Kaffee\n\nKaffee ist gut.\n")
        txt, bad = self.mcp("xyzquux")
        self.assertFalse(bad)
        self.assertIn("nichts gefunden", txt)

    def test_paperless_link_im_mcp_ergebnis(self):
        self.seite("miete", "---\npaperless_url: http://paperless.test/99\n---\n"
                            "# Miete\n\nDer Mietvertrag läuft.\n")
        txt, bad = self.mcp("Miete")
        self.assertFalse(bad)
        self.assertIn("http://paperless.test/99", txt)

    def test_leere_frage_fehler(self):
        self.seite("kaffee", "# Kaffee\n\nKaffee ist gut.\n")
        txt, bad = self.mcp("   ")
        self.assertTrue(bad)


if __name__ == "__main__":
    unittest.main(verbosity=2)
