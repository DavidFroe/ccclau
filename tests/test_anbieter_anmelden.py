#!/usr/bin/env python3
"""Tests für das Anmelden von Anbietern (Phase 3) — ohne Netz nach außen.

Wegwerf-HOME/XDG, Attrappen-Server für /models. Prüft u. a. dass der Schlüssel
in keiner Ausgabe (stdout/stderr) auftaucht und die Rechte stimmen (600/700).
Aufruf: python3 tests/test_anbieter_anmelden.py
"""
import contextlib
import io
import json
import os
import shutil
import stat
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)

from anbieter import anmelden  # noqa: E402


class MockUpstream(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.0"

    def log_message(self, *a):
        pass

    def do_GET(self):
        if self.path.endswith("/models"):
            exp = self.server.expect_auth
            got = self.headers.get("Authorization", "")
            if exp and got != exp:
                body = json.dumps({"error": "abgelehnt"}).encode()
                self.send_response(401)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            body = json.dumps({"data": [
                {"id": "m1", "name": "M1", "context_window": 100},
                {"id": "m2", "name": "M2", "context_window": 200},
            ]}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        else:
            self.send_response(404)
            self.end_headers()


def start_mock(expect_auth=""):
    srv = ThreadingHTTPServer(("127.0.0.1", 0), MockUpstream)
    srv.expect_auth = expect_auth
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, srv.server_address[1]


def modus(pfad):
    return stat.S_IMODE(os.stat(pfad).st_mode)


class Basis(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.mkdtemp(prefix="clau-anb-anm.")
        self.addCleanup(shutil.rmtree, self.t, ignore_errors=True)
        self._env = {}
        for k in ("HOME", "XDG_CONFIG_HOME", "CLAU_ANBIETER_FILE", "CLAU_GLOBAL_CONF"):
            self._env[k] = os.environ.get(k)
            os.environ.pop(k, None)
        self.addCleanup(self._env_zurueck)
        os.environ["HOME"] = self.t
        os.environ["XDG_CONFIG_HOME"] = self.t + "/cfg"
        os.environ["CLAU_GLOBAL_CONF"] = self.t + "/leere.conf"
        self.mock, self.port = start_mock(expect_auth="Bearer sk-test")
        self.base = f"http://127.0.0.1:{self.port}/v1"
        self.json_pfad = self.t + "/cfg/clau/anbieter.json"

    def _env_zurueck(self):
        for k, v in self._env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v

    def _ausfuehren(self, fn, *a, **kw):
        """fn ausführen, stdout/stderr einfangen, Rückgabewert liefern."""
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            rc = fn(*a, **kw)
        return rc, out.getvalue(), err.getvalue()

    def _eintrag(self, id):
        if not os.path.exists(self.json_pfad):
            return None
        with open(self.json_pfad, encoding="utf-8") as f:
            roh = json.load(f)
        return next((e for e in roh["anbieter"] if e.get("id") == id), None)


class AnmeldenTest(Basis):
    def test_schluessel_rechte(self):
        rc, out, err = self._ausfuehren(
            anmelden.anmelden, "cerebras", schluessel="sk-test", basis=self.base)
        self.assertEqual(rc, 0)
        key_pfad = self.t + "/cfg/clau/anbieter/cerebras.key"
        self.assertEqual(modus(key_pfad), 0o600)
        self.assertEqual(modus(os.path.dirname(key_pfad)), 0o700)
        self.assertEqual(modus(self.json_pfad), 0o600)
        with open(key_pfad, encoding="utf-8") as f:
            self.assertEqual(f.read(), "sk-test")

    def test_schluessel_nicht_in_ausgabe(self):
        rc, out, err = self._ausfuehren(
            anmelden.anmelden, "cerebras", schluessel="sk-geheim-xyz", basis=self.base)
        self.assertEqual(rc, 0)
        self.assertNotIn("sk-geheim-xyz", out)
        self.assertNotIn("sk-geheim-xyz", err)

    def test_eintrag_inhalt(self):
        self._ausfuehren(anmelden.anmelden, "cerebras", schluessel="sk-test", basis=self.base)
        e = self._eintrag("cerebras")
        self.assertEqual(e["typ"], "openai_kompatibel")
        self.assertEqual(e["base_url"], self.base)
        self.assertTrue(e["schluessel_datei"].endswith("cerebras.key"))
        self.assertEqual(e["modelle"], [])

    def test_nicht_openai_nicht_nutzbar(self):
        # anthropic: api_stil anthropic → abgelehnt, kein Eintrag
        rc, out, err = self._ausfuehren(
            anmelden.anmelden, "anthropic", schluessel="sk-test", basis=self.base)
        self.assertNotEqual(rc, 0)
        self.assertIsNone(self._eintrag("anthropic"))
        self.assertIn("noch nicht unterstützt", err)

    def test_abo_hinweis(self):
        # github-copilot: nur abo_oauth (kein api_key) → Hinweis auf --abo
        rc, out, err = self._ausfuehren(
            anmelden.anmelden, "github-copilot", schluessel="sk-test", basis=self.base)
        self.assertNotEqual(rc, 0)
        self.assertIn("--abo", err)

    def test_unbekannt(self):
        rc, out, err = self._ausfuehren(
            anmelden.anmelden, "zzz-keiner", schluessel="sk-test", basis=self.base)
        self.assertNotEqual(rc, 0)
        self.assertIn("Unbekannt", err)

    def test_qwenplan_warnung(self):
        rc, out, err = self._ausfuehren(
            anmelden.anmelden, "qwenplan", schluessel="sk-test")
        self.assertEqual(rc, 0)
        self.assertIn("nur interaktiv", out + err)
        e = self._eintrag("qwenplan")
        self.assertTrue(e["base_url"].startswith("https://"))

    def test_ollama_lokal_key_optional(self):
        rc, out, err = self._ausfuehren(
            anmelden.anmelden, "ollama", schluessel="", basis="http://127.0.0.1:11434/v1")
        self.assertEqual(rc, 0)
        e = self._eintrag("ollama")
        self.assertIsNone(e["schluessel_datei"])
        self.assertFalse(os.path.exists(self.t + "/cfg/clau/anbieter/ollama.key"))


class TestenTest(Basis):
    def _anmelden(self, key="sk-test"):
        self._ausfuehren(anmelden.anmelden, "cerebras", schluessel=key, basis=self.base)

    def test_testen_ok(self):
        self._anmelden()
        rc, out, err = self._ausfuehren(anmelden.testen, "cerebras")
        self.assertEqual(rc, 0)
        self.assertIn("ok", out)
        self.assertIn("2 Modelle", out)

    def test_testen_401(self):
        self._anmelden(key="sk-falsch")
        rc, out, err = self._ausfuehren(anmelden.testen, "cerebras")
        self.assertNotEqual(rc, 0)
        self.assertIn("fehler", out)

    def test_testen_modelle_uebernehmen(self):
        self._anmelden()
        rc, out, err = self._ausfuehren(anmelden.testen, "cerebras", modelle=True)
        self.assertEqual(rc, 0)
        e = self._eintrag("cerebras")
        self.assertEqual(len(e["modelle"]), 2)
        self.assertEqual(e["modelle"][0]["id"], "m1")

    def test_testen_nicht_angemeldet(self):
        rc, out, err = self._ausfuehren(anmelden.testen, "cerebras")
        self.assertNotEqual(rc, 0)
        self.assertIn("nicht angemeldet", err)


class EntfernenTest(Basis):
    def test_entfernen_loescht_beedes(self):
        self._ausfuehren(anmelden.anmelden, "cerebras", schluessel="sk-test", basis=self.base)
        key_pfad = self.t + "/cfg/clau/anbieter/cerebras.key"
        self.assertTrue(os.path.exists(key_pfad))
        rc, out, err = self._ausfuehren(anmelden.entfernen, "cerebras", ja=True)
        self.assertEqual(rc, 0)
        self.assertIsNone(self._eintrag("cerebras"))
        self.assertFalse(os.path.exists(key_pfad))

    def test_entfernen_ohne_bestaetigung_abbruch(self):
        self._ausfuehren(anmelden.anmelden, "cerebras", schluessel="sk-test", basis=self.base)
        key_pfad = self.t + "/cfg/clau/anbieter/cerebras.key"
        rc, out, err = self._ausfuehren(anmelden.entfernen, "cerebras", ja=False, eingabe=lambda *a: "nein")
        self.assertNotEqual(rc, 0)
        self.assertIsNotNone(self._eintrag("cerebras"))
        self.assertTrue(os.path.exists(key_pfad))


class KatalogTest(Basis):
    def test_suche_treffer(self):
        rc, out, err = self._ausfuehren(anmelden.katalog_suche, "groq")
        self.assertEqual(rc, 0)
        self.assertIn("groq", out)
        self.assertIn("ja", out)

    def test_suche_kein_treffer(self):
        rc, out, err = self._ausfuehren(anmelden.katalog_suche, "zzz-keiner")
        self.assertEqual(rc, 0)
        self.assertEqual(out.strip(), "")

    def test_nicht_openai_nein(self):
        rc, out, err = self._ausfuehren(anmelden.katalog_suche, "anthropic")
        self.assertEqual(rc, 0)
        zeile = next(l for l in out.splitlines() if l.startswith("anthropic"))
        self.assertTrue(zeile.endswith("nein"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
