#!/usr/bin/env python3
"""Bausteine 1-2 des Second Brain: Eingang und Wiki-Compiler.   Aufruf: python3 tests/test_secondbrain.py

Wegwerf-Verzeichnis (kein echtes Repo), Attrappen-QuiteQue als lokaler HTTP-Server,
der die fünf Pflicht-Header prüft und fehlende mit 400 ablehnt.
"""
import json
import os
import shutil
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)

import brain.compile as compile_mod  # noqa: E402
import brain.ingang as ingang_mod    # noqa: E402
import brain.qq as qq                # noqa: E402

PF_LICHT = ("X-OwlTrail-User", "X-User", "X-Agent-Tool", "X-Request-Context", "X-Project")


class Attrappe(BaseHTTPRequestHandler):
    """Lokaler QuiteQue: prüft die fünf Header, liefert eine feste Chat-Antwort."""
    port = None
    auftrag = {}          # letzter empfangener User-Text pro Test
    fehler = None         # gesetzt, wenn ein Pflicht-Header fehlt

    def log_message(self, *a):
        pass

    def do_POST(self):
        if self.path != "/v1/chat/completions":
            self.send_response(404)
            self.end_headers()
            return
        missing = [h for h in PF_LICHT if not self.headers.get(h)]
        if missing:
            Attrappe.fehler = missing
            self.send_response(400)
            self.end_headers()
            self.wfile.write(b'{"error": "fehlende Pflicht-Header"}')
            return
        laenge = int(self.headers.get("Content-Length", 0))
        body = json.loads(self.rfile.read(laenge).decode())
        Attrappe.auftrag = body["messages"][-1]["content"]
        # Antwort je nach Inhalt: Notiz mit 'Kaffee' → Seite kaffee, sonst allg
        thema = "kaffee" if "Kaffee" in Attrappe.auftrag else "allgemein"
        antwort = json.dumps({
            "thema": thema, "titel": "Kaffee" if thema == "kaffee" else "Allgemein",
            "zusammenfassung": "Zusammenfassung über " + thema + ".",
            "links": ["tee"] if thema == "kaffee" else [],
        }, ensure_ascii=False)
        data = json.dumps({"choices": [{"message": {"content": antwort}}]}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(data)


class Basis(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.mkdtemp(prefix="brain-test.")
        self.addCleanup(shutil.rmtree, self.t, ignore_errors=True)
        ingang_mod.RAW = self.t + "/raw"
        compile_mod.REPO = self.t
        compile_mod.WIKI = self.t + "/wiki"
        os.makedirs(ingang_mod.RAW, exist_ok=True)
        # Attrappen-Server
        Attrappe.fehler = None
        self.srv = HTTPServer(("127.0.0.1", 0), Attrappe)
        self.port = self.srv.server_address[1]
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.addCleanup(self.srv.shutdown)
        os.environ["OWL_BASE_URL"] = f"http://127.0.0.1:{self.port}"
        os.environ["CLAU_QQ_USER"] = "ccclau"

    def wiki_pfad(self, name):
        return os.path.join(compile_mod.WIKI, name + ".md")

    def lies(self, pfad):
        with open(pfad, encoding="utf-8") as f:
            return f.read()


class Eingang(Basis):
    def test_text_wird_roh_abgelegt(self):
        pfad = ingang_mod.add_text("Kaffee ist gut. Tee auch. Beides warm.")
        self.assertTrue(os.path.isfile(pfad))
        self.assertIn("Kaffee", self.lies(pfad))
        self.assertIn("quelle:", self.lies(pfad))

    def test_leerer_text_wird_abgelehnt(self):
        with self.assertRaises(ValueError):
            ingang_mod.add_text("   ")

    def test_neu_listet_nur_unkompilierte(self):
        p1 = ingang_mod.add_text("Erste Notiz")
        p2 = ingang_mod.add_text("Zweite Notiz")
        self.assertEqual(set(ingang_mod.neu()), {p1, p2})
        open(p1 + ".done", "w").close()
        self.assertEqual(ingang_mod.neu(), [p2])


class Compiler(Basis):
    def _roh(self, text):
        return ingang_mod.add_text(text)

    def test_drei_notizen_werden_zusammengefasst(self):
        roh = self._roh("Kaffee ist gut.\nTee ist gut.\nBeides ist warm.")
        pfad, diff, d = compile_mod.kompilieren(roh)
        self.assertTrue(os.path.isfile(pfad))
        text = self.lies(pfad)
        self.assertIn("# ", text)
        self.assertIn("Zusammenfassung", text)
        self.assertIn("## Quellen", text)
        self.assertIn(os.path.basename(roh), text)          # Quelle steht drin
        self.assertTrue(os.path.exists(roh + ".done"))      # als erledigt markiert

    def test_zweite_notiz_ergaenzt_statt_ueberschreiben(self):
        r1 = self._roh("Kaffee: schwarz, morgens.")
        pfad, _, _ = compile_mod.kompilieren(r1)
        stand1 = self.lies(pfad)
        r2 = self._roh("Kaffee: mit Milch, abends.")
        pfad2, diff, _ = compile_mod.kompilieren(r2)
        self.assertEqual(pfad, pfad2)                        # dieselbe Seite
        stand2 = self.lies(pfad)
        self.assertIn("[[tee]]", stand2)                             # alter Link bleibt
        self.assertIn("Zusammenfassung über kaffee.", stand2)        # alter Inhalt bleibt
        self.assertGreater(len(stand2), len(stand1))         # Seite wächst
        self.assertGreaterEqual(stand2.count("### "), 2)     # zwei Ergänzungsblöcke
        # beide Quellen gelistet
        self.assertIn(os.path.basename(r1), stand2)
        self.assertIn(os.path.basename(r2), stand2)

    def test_leere_antwort_wird_gemeldet(self):
        roh = self._roh("irgendwas")
        with self.assertRaises(compile_mod.KompilierFehler):
            compile_mod.parse_antwort("")
        # und eine 'nur Denken'-Antwort ohne JSON
        with self.assertRaises(compile_mod.KompilierFehler):
            compile_mod.parse_antwort("Ich denke kurz darüber nach …")

    def test_links_werden_verbunden(self):
        roh = self._roh("Kaffee und Tee gehören zusammen.")
        pfad, _, d = compile_mod.kompilieren(roh)
        self.assertIn("[[tee]]", self.lies(pfad))


class Header(Basis):
    def test_fuenf_plicht_header_werden_gesendet(self):
        antwort = qq.chat("Hallo", request_context="brain-compile")
        self.assertIsNone(Attrappe.fehler, f"Pflicht-Header fehlten: {Attrappe.fehler}")
        self.assertIn("Hallo", Attrappe.auftrag)

    def test_fehlender_header_fuehrt_zu_fehler(self):
        # Attrappe wird direkt ohne X-Project angesprochen → 400
        import urllib.request
        req = urllib.request.Request(
            f"http://127.0.0.1:{self.port}/v1/chat/completions",
            data=b'{"model":"1","messages":[{"role":"user","content":"x"}]}',
            headers={"Content-Type": "application/json", "X-OwlTrail-User": "ccclau"}, method="POST")
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            urllib.request.urlopen(req)
        self.assertEqual(ctx.exception.code, 400)
        self.assertIn("X-Project", Attrappe.fehler)


if __name__ == "__main__":
    unittest.main(verbosity=2)
