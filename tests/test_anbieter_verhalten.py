#!/usr/bin/env python3
"""Verhalten je Anbieter/Modell (anbieter/verhalten.py): Standard = bisherige owl_proxy-Werte, Rangfolge,
Qwen-Regel, Umgebung, backends.json-Durchreichen und Wirkung im Gateway (Temperatur, Wartezeit).
Wegwerf-Ordner, gespielter Anbieter auf 127.0.0.1, kein echtes Netz.
Aufruf: python3 tests/test_anbieter_verhalten.py"""
import json
import os
import sys
import threading
import time
import unittest
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HIER = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HIER)
sys.path.insert(0, REPO)
sys.path.insert(0, HIER)

import backends  # noqa: E402
import clau_gateway  # noqa: E402
from anbieter import Register  # noqa: E402
from anbieter import verhalten as V  # noqa: E402
from test_anbieter import Basis  # noqa: E402

OWL_VARS = ("OWL_PROXY_TIMEOUT", "OWL_STREAM_IDLE", "OWL_PROXY_HEARTBEAT", "OWL_STREAM_RETRIES",
            "OWL_UEBERLAST_RETRIES", "OWL_REASONING_EFFORT", "OWL_QWEN_TEMP_MIN", "OWL_SLOT_LIMITS")


class Merker(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.0"

    def log_message(self, *a):
        pass

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))))
        self.server.gesehen.append(body)
        if body.get("model") == "langsam":
            time.sleep(2.5)
        data = json.dumps({"id": "1", "choices": [{"message": {"content": "ok"}}], "model": body.get("model")}).encode()
        try:
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
        except OSError:
            pass


class Verhalten(Basis):
    def setUp(self):
        super().setUp()
        alt = {k: os.environ.pop(k, None) for k in OWL_VARS}
        self.addCleanup(lambda: [os.environ.__setitem__(k, v) for k, v in alt.items() if v is not None])
        self.addCleanup(lambda: [os.environ.pop(k, None) for k in OWL_VARS if alt[k] is None])

    def reg(self, eintraege, verhalten_art=None):
        pfad = self.anbieter_json(eintraege)
        if verhalten_art:
            with open(pfad) as f:
                d = json.load(f)
            d["verhalten_art"] = verhalten_art
            with open(pfad, "w") as f:
                json.dump(d, f)
        return Register(anbieter_pfad=pfad, ubernahme=True)

    def test_standard_wie_owl_proxy(self):
        """Ohne Einstellungen ändert sich nichts gegenüber den festen owl_proxy-Werten."""
        with open(os.path.join(REPO, "owl_proxy.py"), encoding="utf-8") as f:
            q = f.read()
        for feld, var, wert in (("timeout", "OWL_PROXY_TIMEOUT", "1800"), ("stream_idle", "OWL_STREAM_IDLE", "300"),
                                ("heartbeat", "OWL_PROXY_HEARTBEAT", "15"), ("stream_retries", "OWL_STREAM_RETRIES", "6"),
                                ("ueberlast_retries", "OWL_UEBERLAST_RETRIES", "10")):
            self.assertEqual(V.STANDARD[feld], float(wert) if feld == "heartbeat" else int(wert))
            self.assertRegex(q, r'%s"\)? ?(or|,) ?"?%s' % (var, wert))
        import re
        m = re.search(r"QWEN_LOKAL = \{([^}]*)\}", q)
        self.assertEqual(set(re.findall(r'"(\d+)"', m.group(1))), V.QWEN_LOKAL)
        w, quellen = V.zusammensetzen("gpt-x")
        self.assertEqual(w, V.STANDARD)
        self.assertEqual(set(quellen.values()), {"standard"})

    def test_qwen_regel_nur_lokal(self):
        os.environ["OWL_BASE_URL"] = self.base
        r = self.reg([])
        w, q, aid = r.verhalten("141")
        self.assertEqual((w["temp_min"], w["denken_aus"], aid), (0.6, True, "qq"))
        self.assertEqual(q["temp_min"], "regel:qwen-lokal")
        w, _, _ = r.verhalten("279")
        self.assertIsNone(w["temp_min"])
        self.assertFalse(w["denken_aus"])

    def test_rangfolge_und_umgebung(self):
        r = self.reg([{"id": "lok", "typ": "openai_kompatibel", "base_url": self.base, "art": "lokal",
                       "verhalten": {"stream_retries": 3, "slots": 2},
                       "modelle": [{"id": "m1", "verhalten": {"slots": 1, "reasoning_effort": "low"}}, {"id": "m2"}]}],
                     verhalten_art={"lokal": {"timeout": 3600, "stream_retries": 9}})
        w, q, _ = r.verhalten("m1")
        self.assertEqual((w["timeout"], q["timeout"]), (3600, "art:lokal"))
        self.assertEqual((w["stream_retries"], q["stream_retries"]), (3, "anbieter"))
        self.assertEqual((w["slots"], q["slots"]), (1, "modell"))
        self.assertEqual(w["reasoning_effort"], "low")
        self.assertEqual(r.verhalten("m2")[0]["slots"], 2)
        os.environ["OWL_PROXY_TIMEOUT"] = "900"
        os.environ["OWL_SLOT_LIMITS"] = "m2=5"
        self.assertEqual(r.verhalten("m1")[0]["timeout"], 900)
        self.assertEqual(r.verhalten("m2")[0]["slots"], 5)
        self.assertEqual(r.verhalten("m1")[0]["slots"], 1)

    def test_unbrauchbare_werte_fallen_weg(self):
        w, _ = V.zusammensetzen("x", modell_conf={"timeout": "abc", "slots": -1, "reasoning_effort": "turbo",
                                                  "unbekannt": 1, "stream_idle": "0"})
        self.assertEqual(w["timeout"], 1800)
        self.assertEqual(w["slots"], 0)
        self.assertEqual(w["reasoning_effort"], "")
        self.assertEqual(w["stream_idle"], 0)
        self.assertNotIn("unbekannt", w)

    def test_backends_json_reicht_verhalten_durch(self):
        with open(backends.PATH, "w") as f:
            json.dump({"136": {"url": self.base, "model": "brill", "ctx": 1000, "verhalten": {"timeout": 2400}}}, f)
        r = Register(anbieter_pfad=self.t + "/keine.json", ubernahme=True)
        w, q, aid = r.verhalten("d136")
        self.assertEqual((w["timeout"], q["timeout"], aid), (2400, "modell", "direkt"))

    def test_anwenden(self):
        p = V.anwenden({"temperature": 0.2}, {"temp_min": 0.6, "reasoning_effort": ""})
        self.assertEqual(p["temperature"], 0.6)
        p = V.anwenden({}, dict(V.STANDARD))                  # ohne Regel: nichts hinzufügen (279 lehnt temperature ab)
        self.assertNotIn("temperature", p)
        p = V.anwenden({"reasoning_effort": "high"}, {"temp_min": None, "reasoning_effort": "low"})
        self.assertEqual(p["reasoning_effort"], "high")


class GatewayVerhalten(Verhalten):
    def merker(self):
        srv = ThreadingHTTPServer(("127.0.0.1", 0), Merker)
        srv.gesehen = []
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)
        return srv, "http://127.0.0.1:%d/v1" % srv.server_address[1]

    def gateway(self, reg):
        clau_gateway.TOKEN = ""
        clau_gateway.Handler.register = reg
        srv = clau_gateway.Gateway(("127.0.0.1", 0), clau_gateway.Handler)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)
        return srv.server_address[1]

    def chat(self, port, modell, **extra):
        body = json.dumps(dict({"model": modell, "messages": [{"role": "user", "content": "hi"}]}, **extra)).encode()
        r = urllib.request.Request("http://127.0.0.1:%d/v1/chat/completions" % port, data=body,
                                   headers={"Content-Type": "application/json"}, method="POST")
        try:
            with urllib.request.urlopen(r, timeout=30) as resp:
                return resp.status
        except urllib.error.HTTPError as e:
            return e.code

    def test_temperatur_und_denktiefe_kommen_an(self):
        srv, base = self.merker()
        reg = self.reg([{"id": "lok", "typ": "openai_kompatibel", "base_url": base, "art": "lokal",
                         "modelle": [{"id": "q", "verhalten": {"temp_min": 0.6, "reasoning_effort": "low"}}, {"id": "frei"}]}])
        port = self.gateway(reg)
        self.assertEqual(self.chat(port, "q", temperature=0.1), 200)
        self.assertEqual(self.chat(port, "frei"), 200)
        self.assertEqual(srv.gesehen[0]["temperature"], 0.6)
        self.assertEqual(srv.gesehen[0]["reasoning_effort"], "low")
        self.assertNotIn("temperature", srv.gesehen[1])

    def test_wartezeit_je_modell(self):
        srv, base = self.merker()
        reg = self.reg([{"id": "lok", "typ": "openai_kompatibel", "base_url": base, "art": "lokal",
                         "modelle": [{"id": "kurz", "model": "langsam", "verhalten": {"timeout": 1}},
                                     {"id": "lang", "model": "langsam"}]}])
        port = self.gateway(reg)
        self.assertEqual(self.chat(port, "kurz"), 502)     # 1 s reicht nicht für 2,5 s
        self.assertEqual(self.chat(port, "lang"), 200)     # Standard 1800 s wie owl_proxy (vorher fest 300 s)


if __name__ == "__main__":
    unittest.main()
