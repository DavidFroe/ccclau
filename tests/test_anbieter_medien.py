#!/usr/bin/env python3
"""Tests für Medien im Gateway (Phase 2) — ohne Netz nach außen.

Attrappen-Upstream als lokaler HTTP-Server (127.0.0.1, Port 0, Thread).
Prüft: Bild-JSON, TTS byte-genau, multipart-Transkription (boundary + model),
Embeddings, fehlende Fähigkeit → 400, Upload zu groß → 413, Upstream-500
kommt als 500 an, Schlüssel bleibt in den Ausgaben fern.
Aufruf: python3 tests/test_anbieter_medien.py
"""
import json
import os
import shutil
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)

import clau_gateway  # noqa: E402
from anbieter import OpenAIKompatibel, Register  # noqa: E402
from anbieter.basis import MEDIEN  # noqa: E402

TTS_BLOB = b"\xff\xf3ID3" + b"clau-tts" * 64     # byte-genauer Audio-Prüfwert
BOUNDARY = "----clau-test-grenze"


def _multipart_body():
    return (
        f"--{BOUNDARY}\r\n"
        f'Content-Disposition: form-data; name="model"\r\n\r\n'
        f"gpt-x\r\n"
        f"--{BOUNDARY}\r\n"
        f'Content-Disposition: form-data; name="file"; filename="a.wav"\r\n'
        f"Content-Type: audio/wav\r\n\r\n"
        f"RAWWAVBYTES\r\n"
        f"--{BOUNDARY}--\r\n"
    ).encode("utf-8")


class MockUpstream(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.0"

    def log_message(self, *a):
        pass

    def _antworte(self, code, ct, daten):
        self.send_response(code)
        self.send_header("Content-Type", ct)
        self.send_header("Content-Length", str(len(daten)))
        self.end_headers()
        self.wfile.write(daten)

    def do_POST(self):
        n = int(self.headers.get("Content-Length", 0))
        body = self.rfile.read(n)
        ct = self.headers.get("Content-Type", "") or ""
        self.server.seen.append({
            "path": self.path, "body": body, "ct": ct,
            "auth": self.headers.get("Authorization", ""),
        })
        p = self.path
        if p.endswith("/images/generations"):
            d = json.loads(body)
            if d.get("model") == "err500":
                return self._antworte(500, "application/json",
                                       json.dumps({"error": {"message": "boom"}}).encode())
            return self._antworte(200, "application/json",
                                   json.dumps({"data": [{"url": "http://x/bild.png"}],
                                               "model": d.get("model")}).encode())
        if p.endswith("/audio/speech"):
            return self._antworte(200, "audio/mpeg", TTS_BLOB)
        if p.endswith("/audio/transcriptions"):
            # multipart: model + boundary-Präsenz melden
            model = None
            if b'name="model"' in body:
                seg = body.split(b'name="model"')[1].partition(b"\r\n\r\n")[2]
                model = seg.split(b"\r\n")[0].decode("utf-8", "replace")
            return self._antworte(200, "application/json",
                                   json.dumps({"model": model,
                                               "boundary_present": BOUNDARY.encode() in body,
                                               "text": "hallo"}).encode())
        if p.endswith("/embeddings"):
            d = json.loads(body)
            return self._antworte(200, "application/json",
                                   json.dumps({"data": [{"embedding": [0.1, 0.2]}],
                                               "model": d.get("model")}).encode())
        if p.endswith("/video/generations"):
            return self._antworte(200, "application/json",
                                   json.dumps({"task": "ok"}).encode())
        if p.endswith("/err500"):
            return self._antworte(500, "application/json",
                                   json.dumps({"error": {"message": "boom"}}).encode())
        return self._antworte(404, "application/json", b'{"error":{"message":"?"}}')


def start_mock():
    srv = ThreadingHTTPServer(("127.0.0.1", 0), MockUpstream)
    srv.seen = []
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, srv.server_address[1]


class Basis(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.mkdtemp(prefix="clau-med.")
        self.addCleanup(shutil.rmtree, self.t, ignore_errors=True)
        self._env = {}
        for k in ("CLAU_ANBIETER_FILE", "CLAU_PROVIDERS_FILE", "CLAU_BACKENDS_FILE",
                  "OWL_BASE_URL", "CLAU_QQ_USER", "CLAU_GLOBAL_CONF", "TEST_KEY"):
            self._env[k] = os.environ.get(k)
            os.environ.pop(k, None)
        self.addCleanup(self._env_zurueck)
        os.environ["CLAU_GLOBAL_CONF"] = self.t + "/leere.conf"
        self.mock, self.port = start_mock()
        self.base = f"http://127.0.0.1:{self.port}/v1"

    def _env_zurueck(self):
        for k, v in self._env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v

    def anbieter_json(self, eintraege):
        pfad = self.t + "/anbieter.json"
        with open(pfad, "w", encoding="utf-8") as f:
            json.dump({"anbieter": eintraege}, f)
        os.chmod(pfad, 0o600)
        return pfad

    def _reg(self, faehigkeiten=("bild", "tts", "stt", "embeddings", "video")):
        pfad = self.anbieter_json([
            {"id": "oa", "typ": "openai_kompatibel", "base_url": self.base,
             "schluessel_env": "TEST_KEY", "modelle": [{"id": "gpt-x", "ctx": 1000}]}])
        os.environ["TEST_KEY"] = "sk-test"
        r = Register(anbieter_pfad=pfad, ubernahme=False)
        r.anbieter["oa"].faehigkeiten |= set(faehigkeiten)
        return r

    def _server(self, reg):
        clau_gateway.TOKEN = ""
        clau_gateway.Handler.register = reg
        srv = clau_gateway.Gateway(("127.0.0.1", 0), clau_gateway.Handler)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)
        return srv.server_address[1]

    def _req(self, port, path, body, ct):
        r = urllib.request.Request("http://127.0.0.1:%d%s" % (port, path),
                                   data=body, headers={"Content-Type": ct}, method="POST")
        try:
            with urllib.request.urlopen(r, timeout=15) as resp:
                return resp.status, resp.headers.get("Content-Type", ""), resp.read()
        except urllib.error.HTTPError as e:
            return e.code, e.headers.get("Content-Type", ""), e.read()


class DirektMedien(unittest.TestCase):
    """medien() auf Anbieter-Ebene (ohne Gateway)."""

    def setUp(self):
        self.mock, self.port = start_mock()
        self.base = f"http://127.0.0.1:{self.port}/v1"
        self.a = OpenAIKompatibel("oa", "OpenAI", self.base, key="sk-test",
                                  modelle=[{"id": "gpt-x"}])

    def test_tts_bytegenau(self):
        status, ct, daten = self.a.medien("/audio/speech",
                                          json.dumps({"model": "gpt-x"}).encode(),
                                          "application/json")
        self.assertEqual(status, 200)
        self.assertEqual(ct, "audio/mpeg")
        self.assertEqual(daten, TTS_BLOB)

    def test_fehler_status_wert(self):
        status, ct, daten = self.a.medien("/err500", b"{}", "application/json")
        self.assertEqual(status, 500)
        self.assertIn(b"boom", daten)


class GatewayMedien(Basis):
    def test_bild_json_durchgereicht(self):
        port = self._server(self._reg())
        st, ct, roh = self._req(port, "/v1/images/generations",
                                json.dumps({"model": "gpt-x", "prompt": "Katze"}).encode(),
                                "application/json")
        self.assertEqual(st, 200)
        self.assertEqual(ct, "application/json")
        self.assertEqual(json.loads(roh)["data"][0]["url"], "http://x/bild.png")

    def test_tts_bytes_bytegenau(self):
        port = self._server(self._reg())
        st, ct, roh = self._req(port, "/v1/audio/speech",
                                json.dumps({"model": "gpt-x", "input": "hallo"}).encode(),
                                "application/json")
        self.assertEqual(st, 200)
        self.assertEqual(ct, "audio/mpeg")
        self.assertEqual(roh, TTS_BLOB)

    def test_multipart_transkription(self):
        port = self._server(self._reg())
        body = _multipart_body()
        st, ct, roh = self._req(port, "/v1/audio/transcriptions", body,
                                "multipart/form-data; boundary=" + BOUNDARY)
        self.assertEqual(st, 200)
        ant = json.loads(roh)
        self.assertEqual(ant["model"], "gpt-x")            # model erkannt
        self.assertTrue(ant["boundary_present"])           # boundary unverändert angekommen
        # Upstream hat den Body byte-identisch erhalten (gleiche Länge → kein Umbau)
        self.assertEqual(self.mock.seen[-1]["body"], body)

    def test_embeddings(self):
        port = self._server(self._reg())
        st, ct, roh = self._req(port, "/v1/embeddings",
                                json.dumps({"model": "gpt-x", "input": "x"}).encode(),
                                "application/json")
        self.assertEqual(st, 200)
        self.assertEqual(json.loads(roh)["data"][0]["embedding"], [0.1, 0.2])

    def test_faehigkeit_fehlt_400(self):
        port = self._server(self._reg(faehigkeiten=()))   # oa ohne Medien-Fähigkeit
        st, ct, roh = self._req(port, "/v1/embeddings",
                                json.dumps({"model": "gpt-x"}).encode(), "application/json")
        self.assertEqual(st, 400)
        self.assertIn("kann embeddings nicht", roh.decode())

    def test_upload_zu_gross_413(self):
        alt = clau_gateway.MAX_UPLOAD
        clau_gateway.MAX_UPLOAD = 10
        self.addCleanup(setattr, clau_gateway, "MAX_UPLOAD", alt)
        port = self._server(self._reg())
        st, ct, roh = self._req(port, "/v1/embeddings",
                                json.dumps({"model": "gpt-x", "input": "sehr lang…"}).encode(),
                                "application/json")
        self.assertEqual(st, 413)

    def test_upstream_500_kommt_an(self):
        port = self._server(self._reg())
        st, ct, roh = self._req(port, "/v1/images/generations",
                                json.dumps({"model": "oa:err500"}).encode(), "application/json")
        self.assertEqual(st, 500)
        self.assertIn(b"boom", roh)

    def test_schluessel_nie_in_ausgaben(self):
        port = self._server(self._reg())
        st, ct, roh = self._req(port, "/v1/audio/speech",
                                json.dumps({"model": "gpt-x"}).encode(), "application/json")
        self.assertIn("Bearer sk-test", self.mock.seen[-1]["auth"])   # Upstream hat Key
        self.assertNotIn(b"sk-test", roh)                             # …nicht in der Antwort


if __name__ == "__main__":
    unittest.main(verbosity=2)
