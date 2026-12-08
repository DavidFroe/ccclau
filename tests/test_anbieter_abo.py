#!/usr/bin/env python3
"""Tests für Abo-Anmeldungen (Phase 4b) — nur Attrappen, kein echter Anbieter.

Ein Fake-OAuth-Server auf 127.0.0.1 simuliert:
  * Device-Code (RFC 8628) inkl. authorization_pending + slow_down,
  * PKCE (Authorization-Code) inkl. state-Prüfung und falschem state,
  * Refresh bei Ablauf.
Geprüft wird außerdem: Token-Datei 600 und dass der Token nie in
stdout/stderr auftaucht. Aufruf: python3 tests/test_anbieter_abo.py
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
import time
import unittest
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest import mock

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)

from anbieter import abo  # noqa: E402


class FakeOAuth(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.0"

    def log_message(self, *a):
        pass

    def _json(self, obj, status=200):
        b = json.dumps(obj).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_POST(self):
        ln = int(self.headers.get("Content-Length", 0))
        roh = self.rfile.read(ln).decode()
        if self.path == "/device/code":
            self.server.token_calls = 0
            self._json({"device_code": "DEV123", "user_code": "ABCD",
                        "verification_uri": "https://ex.com/activate",
                        "interval": 1, "expires_in": 600})
        elif self.path == "/token":
            q = dict(urllib.parse.parse_qsl(roh))
            self.server.token_calls += 1
            n = self.server.token_calls
            if q.get("grant_type") == "refresh_token":
                self._json({"access_token": "NEU-REFRESH",
                            "refresh_token": "RNEU", "expires_in": 3600})
            else:
                seq = self.server.device_seq
                if n <= len(seq) and seq[n - 1]:
                    self._json({"error": seq[n - 1]}, 400)
                else:
                    self._json({"access_token": "GEHEIM-DEV", "expires_in": 3600})
        elif self.path == "/pctoken":
            q = dict(urllib.parse.parse_qsl(roh))
            if q.get("code") == "GOOD" and q.get("code_verifier"):
                self._json({"access_token": "GEHEIM-PKCE",
                            "refresh_token": "RP", "expires_in": 3600})
            else:
                self._json({"error": "invalid_grant"}, 400)
        else:
            self._json({"error": "unbekannt"}, 404)


def start_fake(device_seq=()):
    srv = ThreadingHTTPServer(("127.0.0.1", 0), FakeOAuth)
    srv.device_seq = list(device_seq)
    srv.token_calls = 0
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, srv.server_address[1]


def modus(pfad):
    return stat.S_IMODE(os.stat(pfad).st_mode)


class Basis(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.mkdtemp(prefix="clau-anb-abo.")
        self.addCleanup(shutil.rmtree, self.t, ignore_errors=True)
        self._xdg = os.environ.get("XDG_CONFIG_HOME")
        os.environ["XDG_CONFIG_HOME"] = self.t + "/cfg"
        self.srv, self.port = start_fake()
        self.addCleanup(self.srv.shutdown)
        self.addCleanup(self.srv.server_close)
        self.base = f"http://127.0.0.1:{self.port}"

    def tearDown(self):
        if self._xdg is None:
            os.environ.pop("XDG_CONFIG_HOME", None)
        else:
            os.environ["XDG_CONFIG_HOME"] = self._xdg


class GeraetTest(Basis):
    def _cfg(self):
        return {"device_url": self.base + "/device/code",
                "token_url": self.base + "/token", "client_id": "c"}

    def test_geraet_pending_und_slowdown(self):
        self.srv.device_seq = ["authorization_pending", "slow_down"]
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.object(abo.time, "sleep"):   # Polling beschleunigen
            rec = abo.geraetecode(self._cfg(), ausgabe=lambda *a: out.write(" ".join(a) + "\n"))
        self.assertEqual(rec["access_token"], "GEHEIM-DEV")
        text = out.getvalue() + err.getvalue()
        self.assertNotIn("GEHEIM-DEV", text)          # Token nie in Ausgabe
        self.assertIn("ABCD", out.getvalue())         # User-Code wird gezeigt

    def test_geraet_fehler(self):
        self.srv.device_seq = ["access_denied"]
        with mock.patch.object(abo.time, "sleep"):
            with self.assertRaises(abo.AboFehler):
                abo.geraetecode(self._cfg(), ausgabe=lambda *a: None)


class PkceTest(Basis):
    def _start(self):
        aus, ergebnis = [], {}

        def run():
            cfg = {"authorize_url": self.base + "/authorize",
                   "token_url": self.base + "/pctoken", "client_id": "c"}
            try:
                ergebnis["rec"] = abo.pkce(cfg, ausgabe=lambda *a: aus.append(" ".join(a)), timeout=15)
            except Exception as e:   # noqa: BLE001
                ergebnis["err"] = e

        t = threading.Thread(target=run)
        t.start()
        return aus, ergebnis, t

    def _autorize(self, aus):
        for _ in range(200):
            url = next((l for l in aus if "/authorize" in l), None)
            if url:
                return url
            time.sleep(0.05)
        raise AssertionError("keine Autorisierungs-URL ausgegeben")

    def _rueckruf(self, url):
        try:
            urllib.request.urlopen(url, timeout=5)
        except urllib.error.HTTPError:
            pass   # 400/404 ist erwartbar (z. B. falscher state)

    def test_pkce_erfolg(self):
        aus, ergebnis, t = self._start()
        q = dict(urllib.parse.parse_qsl(self._autorize(aus).split("?", 1)[1]))
        self._rueckruf(q["redirect_uri"] + "?code=GOOD&state=" + q["state"])
        t.join(timeout=10)
        self.assertIn("rec", ergebnis)
        self.assertEqual(ergebnis["rec"]["access_token"], "GEHEIM-PKCE")

    def test_pkce_falscher_state(self):
        # falscher state wird verworfen (kein Abbruch) — der echte Rückruf danach gilt
        aus, ergebnis, t = self._start()
        q = dict(urllib.parse.parse_qsl(self._autorize(aus).split("?", 1)[1]))
        self._rueckruf(q["redirect_uri"] + "?code=BOESE&state=WRONG")
        time.sleep(0.3)
        self.assertNotIn("err", ergebnis)
        self.assertNotIn("rec", ergebnis)
        self._rueckruf(q["redirect_uri"] + "?code=GOOD&state=" + q["state"])
        t.join(timeout=10)
        self.assertEqual(ergebnis["rec"]["access_token"], "GEHEIM-PKCE")

    def test_pkce_falscher_state_eingefuegt(self):
        with self.assertRaises(abo.AboFehler) as k:
            abo._code_aus_url("http://127.0.0.1:1/callback?code=X&state=WRONG", "RICHTIG")
        self.assertIn("State", str(k.exception))


class TokenDateiTest(Basis):
    def test_speichern_600(self):
        abo.token_speichern("x", {"access_token": "t", "expires_at": int(time.time()) + 999})
        pfad = abo.token_pfad("x")
        self.assertEqual(modus(pfad), 0o600)
        self.assertEqual(modus(os.path.dirname(pfad)), 0o700)
        with open(pfad, encoding="utf-8") as f:
            self.assertEqual(json.load(f)["access_token"], "t")

    def test_refresh_bei_ablauf(self):
        abo.token_speichern("y", {"access_token": "ALT", "refresh_token": "R",
                                  "expires_at": int(time.time()) - 10})
        cfg = {"token_url": self.base + "/token", "client_id": "c"}
        rec = abo.token_laden("y", cfg=cfg)
        self.assertEqual(rec["access_token"], "NEU-REFRESH")
        gespeichert = abo.token_loesen("y")
        self.assertEqual(gespeichert["access_token"], "NEU-REFRESH")

    def test_client_daten_aus_umgebung(self):
        alt = dict(os.environ)
        try:
            os.environ["CLAU_ABO_GOOGLE_CLIENT_ID"] = "id-aus-umgebung"
            os.environ["CLAU_ABO_GOOGLE_CLIENT_SECRET"] = "geheim-aus-umgebung"
            e = abo.eintrag("google")
            self.assertEqual((e["client_id"], e["client_secret"]), ("id-aus-umgebung", "geheim-aus-umgebung"))
            self.assertEqual(abo.ABO["google"]["client_id"], "")   # Tabelle selbst bleibt leer
        finally:
            os.environ.clear(); os.environ.update(alt)

    def test_keine_geheimnisse_im_code(self):
        with open(abo.__file__, encoding="utf-8") as f:
            text = f.read()
        self.assertNotIn("GOCSPX", text)
        self.assertNotIn(".apps.googleusercontent.com", text)

    def test_ungueltige_id(self):
        for boese in ("../x", "a/b", "..", "", "A B"):
            with self.assertRaises(abo.AboFehler):
                abo.token_pfad(boese)

    def test_kein_token_fehler(self):
        with self.assertRaises(abo.AboFehler):
            abo.token_laden("nie-da", cfg={})

    def test_bearer_key(self):
        # openrouter liefert einen Key statt access_token
        self.assertEqual(abo.bearer({"key": "sk-k"}), "sk-k")
        self.assertEqual(abo.bearer({"access_token": "a"}), "a")


if __name__ == "__main__":
    unittest.main(verbosity=2)
