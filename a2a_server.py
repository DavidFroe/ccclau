#!/usr/bin/env python3
"""a2a_server.py — HTTP-Zugang (A2A 1.0, JSON-RPC-Bindung) zum Postfach der ccclau-Agenten.

Damit können fremde A2A-Clients (oder ein Overlord-Server über einen SSH-Tunnel) Aufgaben an die Agenten dieses
Rechners schicken. Die Agenten selbst nutzen a2a_mcp.py und brauchen diesen Dienst nicht.

  GET  /.well-known/agent-card.json                 Karte des Agenten CLAU_A2A_NAME (Standard master), öffentlich
  GET  /agents/<name>/.well-known/agent-card.json   Karte eines Agenten, öffentlich
  POST /agents/<name>/a2a                           JSON-RPC: SendMessage, GetTask, ListTasks, CancelTask
Nicht unterstützt (Fehler -32004/-32003): Streaming, Push-Benachrichtigungen.

Sicherheit: bindet nur 127.0.0.1 (Standard). Alles außer den Karten verlangt "Authorization: Bearer <Token>";
das Token liegt in ~/.config/clau/a2a.token (0600) und wird nie ausgegeben. Absender-Name über Kopfzeile
X-A2A-Sender (Namensregel, Standard "extern"); er darf nie ein angemeldeter Agent dieses Rechners sein.
Anfragen höchstens 256 KB. Vergleich des Tokens zeitkonstant.

Start: python3 a2a_server.py [--port 17878] [--host 127.0.0.1]
"""
import argparse
import hmac
import json
import os
import secrets
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import a2a_store as st  # noqa: E402

MAX_BODY = 256 * 1024
WARTE_MAX = 120


def token_pfad():
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config")
    return os.environ.get("CLAU_A2A_TOKEN_DATEI") or os.path.join(base, "clau", "a2a.token")


def token():
    p = token_pfad()
    try:
        with open(p) as f:
            t = f.read().strip()
            if t:
                return t
    except OSError:
        pass
    os.makedirs(os.path.dirname(p), mode=0o700, exist_ok=True)
    t = secrets.token_urlsafe(32)
    fd = os.open(p, os.O_CREAT | os.O_WRONLY | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write(t + "\n")
    return t


def _teile(msg):
    return "".join(p.get("text", "") for p in (msg or {}).get("parts", []) if isinstance(p, dict))


def _aus_task(t):
    """Task so ausgeben, wie ihn ein A2A-Client erwartet (ohne interne Metadaten über den Absender)."""
    return {k: v for k, v in t.items() if k != "metadata"} | {"metadata": {"von": t["metadata"]["von"]}}


class Handler(BaseHTTPRequestHandler):
    server_version = "ccclau-a2a/1.0"

    def log_message(self, *a):
        pass

    def _json(self, code, obj):
        b = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/a2a+json")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def _basis(self):
        return "http://%s:%d" % (self.server.server_address[0], self.server.server_address[1])

    def do_GET(self):
        p = self.path.split("?")[0]
        try:
            if p == "/.well-known/agent-card.json":
                return self._json(200, st.agentenkarte(os.environ.get("CLAU_A2A_NAME") or "master", self._basis()))
            teile = p.strip("/").split("/")
            if len(teile) == 4 and teile[0] == "agents" and teile[2:] == [".well-known", "agent-card.json"]:
                return self._json(200, st.agentenkarte(teile[1], self._basis()))
        except st.A2AFehler as e:
            return self._json(404, {"error": str(e)})
        self._json(404, {"error": "nicht gefunden"})

    def _auth(self):
        auth = self.headers.get("Authorization", "")
        return auth.startswith("Bearer ") and hmac.compare_digest(auth[7:].strip(), self.server.token)

    def do_POST(self):
        teile = self.path.split("?")[0].strip("/").split("/")
        if not (len(teile) == 3 and teile[0] == "agents" and teile[2] == "a2a"):
            return self._json(404, {"error": "nicht gefunden"})
        if not self._auth():
            return self._json(401, {"error": "Anmeldung fehlt oder falsch"})
        try:
            n = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            n = -1
        if n < 0 or n > MAX_BODY:
            return self._json(413, {"error": "Anfrage zu groß"})
        try:
            req = json.loads(self.rfile.read(n) or b"{}")
        except ValueError:
            return self._rpc_fehler(None, -32700, "Invalid JSON payload")
        if not isinstance(req, dict) or req.get("jsonrpc") != "2.0" or not isinstance(req.get("method"), str):
            return self._rpc_fehler(req.get("id") if isinstance(req, dict) else None, -32600, "Request payload validation error")
        ver = (self.headers.get("A2A-Version") or "").strip()
        if ver and not ver.startswith("1."):
            return self._rpc_fehler(req.get("id"), -32009, "Version not supported")
        sender = self.headers.get("X-A2A-Sender") or "extern"
        try:
            st._pruefe_name(sender, "X-A2A-Sender")
            if st.agent(sender):
                raise st.A2AFehler("X-A2A-Sender darf kein angemeldeter Agent sein")
            res = self._methode(teile[1], sender, req["method"], req.get("params") or {})
        except st.A2AFehler as e:
            return self._rpc_fehler(req.get("id"), e.code, str(e))
        except (KeyError, TypeError, ValueError) as e:
            return self._rpc_fehler(req.get("id"), -32602, "Invalid parameters: %s" % e)
        self._json(200, {"jsonrpc": "2.0", "id": req.get("id"), "result": res})

    def _rpc_fehler(self, i, code, text):
        self._json(200, {"jsonrpc": "2.0", "id": i, "error": {"code": code, "message": text}})

    def _methode(self, ziel, sender, methode, p):
        if methode == "SendMessage":
            m = p["message"]
            text = _teile(m)
            if m.get("role") not in (None, "ROLE_USER"):
                raise st.A2AFehler("message.role muss ROLE_USER sein")
            t = st.senden(sender, ziel, text, m.get("taskId") or None, None, m.get("contextId") or None)
            cfg = p.get("configuration") or {}
            if not cfg.get("returnImmediately"):
                ende = time.time() + min(int(cfg.get("wartenSekunden") or 30), WARTE_MAX)
                while time.time() < ende:
                    t = st.aufgabe(t["id"])
                    if t["status"]["state"] in st.ENDZUSTAENDE + (st.FRAGE,):
                        break
                    time.sleep(0.5)
            return {"task": _aus_task(st.aufgabe(t["id"], sender, cfg.get("historyLength")))}
        if methode == "GetTask":
            return _aus_task(st.aufgabe(p["id"], sender, p.get("historyLength")))
        if methode == "ListTasks":
            z = p.get("status")
            liste = st.aufgaben(sender, "gesendet", z, p.get("contextId"))
            return {"tasks": [_aus_task(t) for t in liste[-int(p.get("pageSize") or 50):]], "nextPageToken": "",
                    "totalSize": len(liste)}
        if methode == "CancelTask":
            return _aus_task(st.abbrechen(sender, p["id"]))
        if methode in ("SendStreamingMessage", "SubscribeToTask"):
            raise st.A2AFehler("Streaming wird nicht unterstützt", -32004)
        if methode.startswith(("CreateTaskPushNotificationConfig", "GetTaskPushNotificationConfig",
                               "ListTaskPushNotificationConfigs", "DeleteTaskPushNotificationConfig")):
            raise st.A2AFehler("Push-Benachrichtigungen werden nicht unterstützt", -32003)
        raise st.A2AFehler("Method not found", -32601)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=17878)
    a = ap.parse_args()
    srv = ThreadingHTTPServer((a.host, a.port), Handler)
    srv.token = token()
    print("A2A-Dienst auf http://%s:%d (Token: %s)" % (a.host, a.port, token_pfad()), flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
