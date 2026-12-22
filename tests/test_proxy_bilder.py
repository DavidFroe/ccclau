#!/usr/bin/env python3
"""Bilder durch owl_proxy.py: Anthropic-Bildblöcke (Nutzer-Nachricht und Tool-Ergebnis) kommen als image_url beim Backend an;
Modelle ohne Bildsicht bekommen einen Hinweistext statt eines stillen Verlusts. Aufruf: python3 tests/test_proxy_bilder.py"""
import json, os, socket, subprocess, sys, tempfile, threading, time, unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)
import owl_proxy as p  # noqa: E402
GES = []
IMG = {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": "iVBORw0KGgo="}}


class B(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        self.send_response(200); self.end_headers(); self.wfile.write(b'{"data":[]}')

    def do_POST(self):
        GES.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
        self.send_response(200); self.send_header("Content-Type", "text/event-stream"); self.end_headers()
        c = lambda d: self.wfile.write(b"data: " + json.dumps(d).encode() + b"\n\n")
        c({"choices": [{"delta": {"content": "ok"}}]}); c({"choices": [{"delta": {}, "finish_reason": "stop"}]})
        self.wfile.write(b"data: [DONE]\n\n"); self.wfile.flush()


MSGS = [{"role": "user", "content": [{"type": "text", "text": "Was siehst du?"}, IMG]},
        {"role": "assistant", "content": [{"type": "tool_use", "id": "t1", "name": "Read", "input": {"file_path": "a.png"}}]},
        {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "t1", "content": [{"type": "text", "text": "Bild a.png"}, IMG]}]}]


class T(unittest.TestCase):
    def test_echter_proxy_reicht_bilder_durch(self):
        GES.clear()
        srv = ThreadingHTTPServer(("127.0.0.1", 0), B)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.shutdown)
        s = socket.socket(); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close()
        t = tempfile.mkdtemp(prefix="clau-bild.")
        env = {"PATH": os.environ["PATH"], "HOME": t, "OWL_MODEL": "141", "OWL_STATUS_FILE": t + "/st.json",
               "OWL_BASE_URL": "http://127.0.0.1:%d/v1" % srv.server_port}
        pr = subprocess.Popen([sys.executable, REPO + "/owl_proxy.py", str(port)], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.addCleanup(lambda: (pr.kill(), pr.wait()))
        for _ in range(100):
            try:
                socket.create_connection(("127.0.0.1", port), timeout=1).close(); break
            except OSError:
                time.sleep(0.1)
        b = json.dumps({"model": "m", "stream": True, "max_tokens": 20, "messages": MSGS}).encode()
        c = socket.create_connection(("127.0.0.1", port), timeout=30)
        c.sendall(b"POST /v1/messages HTTP/1.1\r\nHost: x\r\nContent-Type: application/json\r\nContent-Length: %d\r\n\r\n" % len(b) + b)
        roh = b""
        while b"message_stop" not in roh:
            d = c.recv(4096)
            if not d:
                break
            roh += d
        m = GES[-1]["messages"]
        urls = [t["image_url"]["url"] for x in m if isinstance(x.get("content"), list) for t in x["content"] if t.get("type") == "image_url"]
        self.assertEqual(len(urls), 2, json.dumps(m)[:600])
        self.assertTrue(all(u.startswith("data:image/png;base64,iVBOR") for u in urls))
        self.assertEqual([x["role"] for x in m], ["user", "assistant", "tool", "user"])      # Tool-Bild als Nutzer-Nachricht dahinter
        self.assertIsInstance(m[2]["content"], str)                                          # Tool-Nachricht bleibt Text

    def test_ohne_bildsicht_steht_ein_hinweis(self):
        m = p.messages_ant_to_oai(MSGS, bilder=False)
        text = json.dumps(m, ensure_ascii=False)
        self.assertNotIn("iVBOR", text)
        self.assertEqual(text.count("Bild nicht übertragen"), 2)

    def test_nur_text_unveraendert(self):
        m = p.messages_ant_to_oai([{"role": "user", "content": [{"type": "text", "text": "hi"}]}])
        self.assertEqual(m, [{"role": "user", "content": "hi"}])

    def test_bildsicht_nach_faehigkeiten(self):
        import modelle_live
        alt = modelle_live.modelle
        try:
            for f, erw in (([], True), (["denken", "tools"], True), (["vision"], True), (["text"], False)):
                p._BILD_OK.clear()
                modelle_live.modelle = lambda **kw: {"modelle": [{"faehigkeiten": f}]}
                self.assertEqual(p._bildsicht("x"), erw, f)
        finally:
            modelle_live.modelle = alt
            p._BILD_OK.clear()


if __name__ == "__main__":
    unittest.main()
