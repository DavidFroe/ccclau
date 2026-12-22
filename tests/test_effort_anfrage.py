#!/usr/bin/env python3
"""--effort bei Subagenten: Proxy bildet output_config.effort auf reasoning_effort ab; der Spawn erbt die Denktiefe des Masters nicht.
Aufruf: python3 tests/test_effort_anfrage.py"""
import json, os, re, socket, subprocess, sys, tempfile, threading, time, unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)
import owl_proxy as p  # noqa: E402
GESEHEN = []


class Backend(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        self.send_response(200); self.end_headers(); self.wfile.write(b'{"data":[]}')

    def do_POST(self):
        GESEHEN.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
        self.send_response(200); self.send_header("Content-Type", "text/event-stream"); self.end_headers()
        c = lambda d: self.wfile.write(b"data: " + json.dumps(d).encode() + b"\n\n")
        c({"choices": [{"delta": {"content": "ok"}}]})
        c({"choices": [{"delta": {}, "finish_reason": "stop"}]})
        self.wfile.write(b"data: [DONE]\n\n"); self.wfile.flush()


class T(unittest.TestCase):
    def test_abbildung(self):
        f = p._effort_aus_anfrage
        self.assertEqual(f({"output_config": {"effort": "low"}}), "low")
        self.assertEqual(f({"output_config": {"effort": "HIGH"}}), "high")
        self.assertEqual(f({"output_config": {"effort": "max"}}), "xhigh")
        self.assertEqual(f({"output_config": {"effort": "xhigh"}}), "xhigh")
        for leer in ({}, {"output_config": None}, {"output_config": {"effort": 3}}, {"output_config": {"effort": "wild"}}):
            self.assertIsNone(f(leer))

    def _senden(self, env_extra, effort):
        GESEHEN.clear()
        srv = ThreadingHTTPServer(("127.0.0.1", 0), Backend)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.shutdown)
        s = socket.socket(); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close()
        t = tempfile.mkdtemp(prefix="clau-eff.")
        env = {"PATH": os.environ["PATH"], "HOME": t, "OWL_MODEL": "137", "OWL_STATUS_FILE": t + "/st.json",
               "OWL_BASE_URL": "http://127.0.0.1:%d/v1" % srv.server_port, **env_extra}
        pr = subprocess.Popen([sys.executable, REPO + "/owl_proxy.py", str(port)], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.addCleanup(lambda: (pr.kill(), pr.wait()))
        for _ in range(100):
            try:
                socket.create_connection(("127.0.0.1", port), timeout=1).close(); break
            except OSError:
                time.sleep(0.1)
        req = {"model": "m", "stream": True, "max_tokens": 50, "messages": [{"role": "user", "content": "hi"}]}
        if effort:
            req["output_config"] = {"effort": effort}
        body = json.dumps(req).encode()
        c = socket.create_connection(("127.0.0.1", port), timeout=30)
        c.sendall(b"POST /v1/messages HTTP/1.1\r\nHost: x\r\nContent-Type: application/json\r\nContent-Length: %d\r\n\r\n" % len(body) + body)
        roh = b""
        while b"message_stop" not in roh:
            d = c.recv(4096)
            if not d:
                break
            roh += d
        self.assertTrue(GESEHEN)
        return GESEHEN[-1].get("reasoning_effort")

    def test_proxy_reicht_effort_der_anfrage_weiter(self):
        self.assertEqual(self._senden({}, "max"), "xhigh")
        self.assertEqual(self._senden({}, "low"), "low")
        self.assertIsNone(self._senden({}, None))

    def test_umgebung_der_sitzung_hat_vorrang(self):
        self.assertEqual(self._senden({"OWL_REASONING_EFFORT": "medium"}, "max"), "medium")

    def test_spawn_erbt_denktiefe_nicht(self):
        sh = open(os.path.join(REPO, "clau.sh"), encoding="utf-8").read()
        self.assertRegex(sh, r'CLAU_SPAWN_DETACH:-0\}" != "1" \]\] \|\| echo \'unset OWL_REASONING_EFFORT OWL_THINKING\'')


if __name__ == "__main__":
    unittest.main()
