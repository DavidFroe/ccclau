#!/usr/bin/env python3
"""Backend schliesst den Stream sauber, aber ohne Inhalt und ohne finish_reason: der Proxy fragt neu an (statt "Stream endete ohne Antwort").
Echter owl_proxy.py gegen einen Attrappen-Server: 1. Anfrage leer (nur eine Rolle-Zeile), 2. Anfrage mit Antwort.
Aufruf: python3 tests/test_stream_leer_wiederholt.py"""
import json, os, socket, subprocess, sys, tempfile, threading, time, unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ANFRAGEN = []


class Backend(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        self.send_response(200); self.end_headers(); self.wfile.write(b'{"data":[]}')

    def do_POST(self):
        self.rfile.read(int(self.headers["Content-Length"]))
        ANFRAGEN.append(1)
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        c = lambda d: self.wfile.write(b"data: " + json.dumps(d).encode() + b"\n\n")
        c({"choices": [{"delta": {"role": "assistant"}}]})
        if len(ANFRAGEN) >= 2:
            c({"choices": [{"delta": {"content": "Hallo Welt"}}]})
            c({"choices": [{"delta": {}, "finish_reason": "stop"}]})
            self.wfile.write(b"data: [DONE]\n\n")
        self.wfile.flush()                               # Anfrage 1: sauber zu, ohne Inhalt und ohne Ende


class T(unittest.TestCase):
    def test_leer_dann_antwort(self):
        ANFRAGEN.clear()
        srv = ThreadingHTTPServer(("127.0.0.1", 0), Backend)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.shutdown)
        s = socket.socket(); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close()
        t = tempfile.mkdtemp(prefix="clau-leer.")
        env = {"PATH": os.environ["PATH"], "HOME": t, "OWL_MODEL": "137", "OWL_STATUS_FILE": t + "/st.json",
               "OWL_BASE_URL": "http://127.0.0.1:%d/v1" % srv.server_port}
        p = subprocess.Popen([sys.executable, REPO + "/owl_proxy.py", str(port)], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.addCleanup(lambda: (p.kill(), p.wait()))
        for _ in range(100):
            try:
                socket.create_connection(("127.0.0.1", port), timeout=1).close(); break
            except OSError:
                time.sleep(0.1)
        body = json.dumps({"model": "m", "stream": True, "max_tokens": 50, "messages": [{"role": "user", "content": "hi"}]}).encode()
        c = socket.create_connection(("127.0.0.1", port), timeout=30)
        c.sendall(b"POST /v1/messages HTTP/1.1\r\nHost: x\r\nContent-Type: application/json\r\nContent-Length: %d\r\n\r\n" % len(body) + body)
        roh = b""
        while b"message_stop" not in roh:
            teil = c.recv(4096)
            if not teil:
                break
            roh += teil
        text = roh.decode("utf-8", "replace")
        self.assertIn("Hallo Welt", text)
        self.assertNotIn("endete ohne Antwort", text)
        self.assertGreaterEqual(len(ANFRAGEN), 2)


if __name__ == "__main__":
    unittest.main()
