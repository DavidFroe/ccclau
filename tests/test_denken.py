#!/usr/bin/env python3
"""Genau EIN Rettungsversuch je Anfrage, danach klare Meldung; Messzeile im Log.   Aufruf: python3 tests/test_denken.py

Echter owl_proxy.py gegen einen Attrappen-Server, der je Anfrage ein Drehbuch abspielt.
"""
import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
drehbuch, bodies = [], []


class Backend(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b'{"data":[]}')

    def do_POST(self):
        b = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        bodies.append(b)
        art = drehbuch.pop(0) if drehbuch else "text"
        if art == "http400":
            self.send_response(400)
            self.end_headers()
            self.wfile.write(b'{"error":"nein"}')
            return
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        teile = {"denken": [{"delta": {"reasoning_content": "hmm " * 40}}, {"delta": {}, "finish_reason": "length"}],
                 "leer": [{"delta": {}, "finish_reason": "stop"}],
                 "text": [{"delta": {"content": "FERTIG"}}, {"delta": {}, "finish_reason": "stop"}]}[art]
        for c in teile:
            self.wfile.write(b"data: " + json.dumps({"choices": [c]}).encode() + b"\n\n")
        usage = {"prompt_tokens": 10, "completion_tokens": 160 if art == "denken" else 2,
                 "completion_tokens_details": {"reasoning_tokens": 150}} if art == "denken" else {"prompt_tokens": 10, "completion_tokens": 2}
        self.wfile.write(b"data: " + json.dumps({"choices": [], "usage": usage}).encode() + b"\n\n")
        self.wfile.write(b"data: [DONE]\n\n")


class Denken(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = ThreadingHTTPServer(("127.0.0.1", 0), Backend)
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()

    def anfrage(self, modell, ablauf):
        drehbuch[:] = ablauf
        bodies.clear()
        s = socket.socket()
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
        s.close()
        self.logdatei = tempfile.NamedTemporaryFile("w+", suffix=".log", delete=False)
        self.addCleanup(os.unlink, self.logdatei.name)
        env = {"PATH": os.environ["PATH"], "HOME": tempfile.gettempdir(), "OWL_MODEL": modell,
               "OWL_BASE_URL": "http://127.0.0.1:%d/v1" % self.srv.server_port}
        p = subprocess.Popen([sys.executable, REPO + "/owl_proxy.py", str(port)], env=env, stdout=subprocess.DEVNULL,
                             stderr=self.logdatei)
        self.addCleanup(lambda: (p.kill(), p.wait()))
        for _ in range(100):
            try:
                urllib.request.urlopen("http://127.0.0.1:%d/health" % port, timeout=1)
                break
            except Exception:
                time.sleep(0.1)
        req = urllib.request.Request("http://127.0.0.1:%d/v1/messages" % port, json.dumps({
            "model": "m", "stream": True, "max_tokens": 50, "messages": [{"role": "user", "content": "hi"}]}).encode())
        antwort = urllib.request.urlopen(req, timeout=30).read().decode()
        time.sleep(0.3)
        return antwort, open(self.logdatei.name).read()

    def test_rettung_gelingt_fuer_jedes_modell(self):
        for modell in ("137", "999", "aber-nicht-qwen"):
            antwort, log = self.anfrage(modell, ["denken", "text"])
            self.assertIn("FERTIG", antwort)
            self.assertEqual(len(bodies), 2, modell)
            self.assertIs(bodies[1]["chat_template_kwargs"]["enable_thinking"], False, modell)
            self.assertIn("rettung=ja", log)

    def test_zweiter_versuch_leer_gibt_meldung_ohne_dritten(self):
        antwort, log = self.anfrage("999", ["denken", "denken", "text"])
        self.assertIn("hat nur gedacht, keine Antwort, Anfrage abgebrochen", antwort)
        self.assertEqual(len(bodies), 2, "es darf keinen dritten Versuch geben")
        self.assertNotIn("FERTIG", antwort)

    def test_nur_ein_versuch_auch_bei_gemischten_faellen(self):
        for ablauf in (["leer", "denken", "text"], ["denken", "leer", "text"], ["leer", "leer", "text"]):
            antwort, _ = self.anfrage("999", ablauf)
            self.assertEqual(len(bodies), 2, ablauf)
            self.assertNotIn("FERTIG", antwort, ablauf)
            self.assertIn("message_stop", antwort)

    def test_rettung_abgelehnt(self):
        antwort, log = self.anfrage("999", ["denken", "http400"])
        self.assertEqual(len(bodies), 2)
        self.assertIn("hat nur gedacht", antwort)
        self.assertIn("Rettungsversuch abgelehnt: HTTP 400", log)

    def test_messzeile(self):
        _, log = self.anfrage("999", ["denken", "text"])
        zeilen = [z for z in log.splitlines() if "Messung" in z or "erster Versuch" in z]
        self.assertTrue(any("erster Versuch denk_token=150 antwort_token=10 finish=length rettung=nein" in z for z in zeilen), zeilen)
        self.assertTrue(any("Messung (model=999): denk_token=~0 antwort_token=2 finish=stop rettung=ja" in z for z in zeilen), zeilen)
        _, log = self.anfrage("999", ["text"])
        self.assertIn("denk_token=~0 antwort_token=2 finish=stop rettung=nein", log)


if __name__ == "__main__":
    unittest.main(verbosity=2)
