#!/usr/bin/env python3
"""Tests für die Anbieter-Schicht (Phase 1) und das Gateway — ohne Netz nach außen.

Attrappen-Upstreams laufen als lokale HTTP-Server (127.0.0.1, Port 0, Thread).
Die echte Konfiguration wird hermetisch abgegrenzt (Wegwerf-Pfade).
Aufruf: python3 tests/test_anbieter.py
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

import backends  # noqa: E402
import clau_gateway  # noqa: E402
import providers  # noqa: E402
from anbieter import OpenAIKompatibel, Register, UpstreamFehler  # noqa: E402

SSE = b'data: {"id":"1","choices":[{"delta":{"content":"hallo"}}]}\n\ndata: [DONE]\n\n'


class MockUpstream(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.0"

    def log_message(self, *a):
        pass

    def do_GET(self):
        if self.path.endswith("/models"):
            body = json.dumps({"data": [{"id": "gpt-x", "name": "GPT X", "context_window": 1000}]}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        else:
            self.send_response(404)
            self.end_headers()

    def do_POST(self):
        n = int(self.headers.get("Content-Length", 0))
        body = json.loads(self.rfile.read(n))
        self.server.seen_auth.append(self.headers.get("Authorization", ""))
        m = body.get("model", "")
        if m in ("err400", "err429", "err500"):
            code = int(m[3:])
            data = json.dumps({"error": {"message": "falsch " + m, "code": code}}).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            return
        if body.get("stream"):
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()
            self.wfile.write(SSE)
        else:
            data = json.dumps({"id": "1", "choices": [{"message": {"content": "hallo"}}], "model": m}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)


def start_mock():
    srv = ThreadingHTTPServer(("127.0.0.1", 0), MockUpstream)
    srv.seen_auth = []
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, srv.server_address[1]


class Basis(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.mkdtemp(prefix="clau-anb.")
        self.addCleanup(shutil.rmtree, self.t, ignore_errors=True)
        # hermetisch: echte Konfiguration abgrenzen
        self._env = {}
        for k in ("CLAU_ANBIETER_FILE", "CLAU_PROVIDERS_FILE", "CLAU_BACKENDS_FILE",
                  "OWL_BASE_URL", "CLAU_QQ_USER", "CLAU_GLOBAL_CONF", "TEST_KEY"):
            self._env[k] = os.environ.get(k)
            os.environ.pop(k, None)
        self.addCleanup(self._env_zurueck)
        os.environ["CLAU_GLOBAL_CONF"] = self.t + "/leere.conf"      # qq_url -> Platzhalter
        self._bp, self._pp = backends.PATH, providers.PATH
        backends.PATH = self.t + "/backends.json"
        providers.PATH = self.t + "/providers.json"
        self.addCleanup(self._pfade_zurueck)
        self.mock, self.port = start_mock()
        self.base = f"http://127.0.0.1:{self.port}/v1"

    def _env_zurueck(self):
        for k, v in self._env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v

    def _pfade_zurueck(self):
        backends.PATH, providers.PATH = self._bp, self._pp

    def anbieter_json(self, eintraege, modus=0o600):
        pfad = self.t + "/anbieter.json"
        with open(pfad, "w", encoding="utf-8") as f:
            json.dump({"anbieter": eintraege}, f)
        os.chmod(pfad, modus)
        return pfad


class RegisterTest(Basis):
    def test_modelle_vereinigen(self):
        pfad = self.anbieter_json([{"id": "oa", "typ": "openai_kompatibel", "name": "OpenAI",
                                    "base_url": self.base, "schluessel_env": "TEST_KEY",
                                    "modelle": [{"id": "gpt-x", "ctx": 1000}]}])
        os.environ["TEST_KEY"] = "sk-test"
        r = Register(anbieter_pfad=pfad, ubernahme=False)
        self.assertIn("gpt-x", {m["id"] for m in r.modelle()})
        self.assertTrue(any(m["owned_by"] == "oa" for m in r.modelle()))

    def test_routing_exakt(self):
        pfad = self.anbieter_json([{"id": "oa", "typ": "openai_kompatibel", "base_url": self.base,
                                    "modelle": [{"id": "gpt-x", "ctx": 1000}]}])
        r = Register(anbieter_pfad=pfad, ubernahme=False)
        a, up = r.auflösen("gpt-x")
        self.assertEqual((a.id, up), ("oa", "gpt-x"))

    def test_routing_präfix(self):
        pfad = self.anbieter_json([{"id": "oa", "typ": "openai_kompatibel", "base_url": self.base,
                                    "modelle": [{"id": "gpt-x", "ctx": 1000}]}])
        r = Register(anbieter_pfad=pfad, ubernahme=False)
        a, up = r.auflösen("oa:irgendwas")
        self.assertEqual((a.id, up), ("oa", "irgendwas"))

    def test_routing_fallback_quiteque(self):
        os.environ["OWL_BASE_URL"] = self.base
        pfad = self.anbieter_json([{"id": "oa", "typ": "openai_kompatibel", "base_url": self.base,
                                    "modelle": [{"id": "gpt-x", "ctx": 1000}]}])
        r = Register(anbieter_pfad=pfad, ubernahme=False)
        a, up = r.auflösen("141")
        self.assertEqual((a.id, up), ("qq", "141"))

    def test_anbieter_json_644_warnt(self):
        pfad = self.anbieter_json([{"id": "oa", "typ": "openai_kompatibel", "base_url": self.base,
                                    "modelle": [{"id": "gpt-x"}]}], modus=0o644)
        r = Register(anbieter_pfad=pfad, ubernahme=False)
        self.assertTrue(any("600" in w for w in r.warnungen))

    def test_ubernahme_backends(self):
        with open(backends.PATH, "w") as f:
            json.dump({"136": {"url": self.base, "model": "qwen3.8", "ctx": 9000, "name": "Brill"}}, f)
        r = Register(anbieter_pfad=self.t + "/keine.json", ubernahme=True)
        a, up = r.auflösen("d136")
        self.assertEqual(up, "qwen3.8")
        self.assertIn("d136", {m["id"] for m in r.modelle()})

    def test_ubernahme_providers(self):
        with open(providers.PATH, "w") as f:
            json.dump({"anbieter": {"openrouter": {"key": "sk-test",
                                                  "models": [{"model": "moonshotai/kimi-k3", "ctx": 1000000}]}}}, f)
        r = Register(anbieter_pfad=self.t + "/keine.json", ubernahme=True)
        self.assertIn("or-kimi-k3", {m["id"] for m in r.modelle()})


class ChatTest(Basis):
    def _anbieter(self):
        return OpenAIKompatibel("oa", "OpenAI", self.base, key="sk-test",
                                modelle=[{"id": "gpt-x", "ctx": 1000}])

    def test_nicht_stream(self):
        ant = self._anbieter().chat({"model": "gpt-x", "messages": []}, stream=False)
        self.assertEqual(ant["choices"][0]["message"]["content"], "hallo")

    def test_streaming_bytegenau(self):
        out = b"".join(self._anbieter().chat({"model": "gpt-x", "messages": []}, stream=True))
        self.assertEqual(out, SSE)

    def test_fehler_status(self):
        a = self._anbieter()
        for code in (400, 429, 500):
            with self.assertRaises(UpstreamFehler) as ctx:
                a.chat({"model": f"err{code}", "messages": []}, stream=False)
            self.assertEqual(ctx.exception.status, code)
            self.assertIsInstance(ctx.exception.body, dict)

    def test_schluessel_nur_upstream(self):
        ant = self._anbieter().chat({"model": "gpt-x", "messages": []}, stream=False)
        stream = b"".join(self._anbieter().chat({"model": "gpt-x", "messages": []}, stream=True))
        self.assertIn("Bearer sk-test", self.mock.seen_auth)      # Upstream hat den Key erhalten
        self.assertNotIn("sk-test", json.dumps(ant))              # …aber nicht in der Antwort
        self.assertNotIn("sk-test", stream.decode())              # …und nicht im Stream


class GatewayTest(Basis):
    def _server(self, reg, token=""):
        clau_gateway.TOKEN = token
        clau_gateway.Handler.register = reg
        srv = clau_gateway.Gateway(("127.0.0.1", 0), clau_gateway.Handler)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)
        return srv.server_address[1]

    def _reg(self):
        pfad = self.anbieter_json([{"id": "oa", "typ": "openai_kompatibel", "base_url": self.base,
                                    "schluessel_env": "TEST_KEY", "modelle": [{"id": "gpt-x", "ctx": 1000}]}])
        os.environ["TEST_KEY"] = "sk-test"
        return Register(anbieter_pfad=pfad, ubernahme=False)

    def _req(self, port, path, body=None, token=None):
        h = {"Content-Type": "application/json"}
        if token:
            h["Authorization"] = "Bearer " + token
        data = json.dumps(body).encode() if body is not None else None
        r = urllib.request.Request("http://127.0.0.1:%d%s" % (port, path), data=data, headers=h,
                                   method="POST" if body is not None else "GET")
        try:
            with urllib.request.urlopen(r, timeout=10) as resp:
                return resp.status, resp.read()
        except urllib.error.HTTPError as e:
            return e.code, e.read()

    def test_models(self):
        port = self._server(self._reg())
        st, roh = self._req(port, "/v1/models")
        self.assertEqual(st, 200)
        self.assertTrue(any(m["id"] == "gpt-x" for m in json.loads(roh)["data"]))

    def test_chat_durchgereicht(self):
        port = self._server(self._reg())
        st, roh = self._req(port, "/v1/chat/completions", {"model": "gpt-x", "messages": []})
        self.assertEqual(st, 200)
        self.assertEqual(json.loads(roh)["choices"][0]["message"]["content"], "hallo")

    def test_upstream_fehler_status(self):
        port = self._server(self._reg())
        st, roh = self._req(port, "/v1/chat/completions", {"model": "oa:err429", "messages": []})
        self.assertEqual(st, 429)
        self.assertIn("falsch err429", roh.decode())

    def test_token_an(self):
        port = self._server(self._reg(), token="sekret")
        self.assertEqual(self._req(port, "/v1/models")[0], 401)
        self.assertEqual(self._req(port, "/v1/models", token="sekret")[0], 200)

    def test_token_aus(self):
        port = self._server(self._reg())
        self.assertEqual(self._req(port, "/v1/models")[0], 200)


if __name__ == "__main__":
    unittest.main(verbosity=2)
