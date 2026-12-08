#!/usr/bin/env python3
"""clau_gateway.py — lokales OpenAI-kompatibles Gateway.

Routet POST /v1/chat/completions nach Modell-ID zu den konfigurierten
Anbietern (QuiteQue, OpenAI, OpenRouter, lokal …). Läuft nur auf 127.0.0.1.

Endpunkte:
  GET  /v1/models            vereinigte Modell-Liste (id, name, owned_by, context_window)
  POST /v1/chat/completions  stream + nicht-stream; Upstream-Fehler mit Status + JSON durch
  GET  /health               {status: ok, anbieter: n}

Optionaler lokaler Schutz: CLAU_GATEWAY_TOKEN (Authorization: Bearer …).

Aufruf:
  clau_gateway.py [run]      im Vordergrund (für Tests/Handbetrieb)
  clau_gateway.py start      als Daemon (PID-Datei unter ${XDG_RUNTIME_DIR:-/tmp})
  clau_gateway.py stop       Daemon beenden
  clau_gateway.py status     Zustand melden
  (auch via: clau --gateway start|stop|status)
"""
import hmac
import json
import os
import re
import signal
import socket
import subprocess
import sys
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from anbieter import NetzFehler, Register, UpstreamFehler  # noqa: E402
from anbieter.basis import MEDIEN  # noqa: E402
from anbieter import verhalten as verhalten_mod  # noqa: E402

PORT = int(os.environ.get("CLAU_GATEWAY_PORT", "7377"))
HOST = "127.0.0.1"
TOKEN = os.environ.get("CLAU_GATEWAY_TOKEN", "")
MAX_UPLOAD = int(os.environ.get("CLAU_GATEWAY_MAX_UPLOAD", 100 * 1024 * 1024))

# POST-Routen für Medien: Pfad (mit und ohne /v1) → (relativer Endpunkt, Fähigkeit)
MEDIEN_PFAD = {}
for _p, _f in MEDIEN.items():
    MEDIEN_PFAD["/v1" + _p] = (_p, _f)
    MEDIEN_PFAD[_p] = (_p, _f)
PID_FILE = os.path.join(os.environ.get("XDG_RUNTIME_DIR") or "/tmp", f"clau_gateway_{PORT}.pid")
LOG_DIR = os.environ.get("XDG_CACHE_HOME") or os.path.join(os.path.expanduser("~"), ".cache")
LOG_FILE = os.path.join(LOG_DIR, "clau", f"gateway_{PORT}.log")


# ── HTTP-Handler ─────────────────────────────────────────────────────────────
class Handler(BaseHTTPRequestHandler):
    server_version = "clau-gateway/1.0"
    register = None  # wird in main() gesetzt

    def log_message(self, fmt, *arg):
        sys.stderr.write("%s - %s\n" % (self.address_string(), fmt % arg))

    # ── Antwort-Helfer ────────────────────────────────────────────────────
    def _json(self, code, obj):
        roh = json.dumps(obj).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(roh)))
        self.end_headers()
        self.wfile.write(roh)

    def _verboten(self):
        self._json(401, {"error": {"message": "Token fehlt oder falsch", "type": "unauthorized"}})

    def _auth_ok(self):
        if not TOKEN:
            return True
        h = self.headers.get("Authorization", "")
        return hmac.compare_digest(h.encode(), ("Bearer " + TOKEN).encode())

    # ── GET ───────────────────────────────────────────────────────────────
    def do_GET(self):
        if not self._auth_ok():
            return self._verboten()
        if self.path in ("/v1/models", "/models"):
            return self._json(200, {"object": "list", "data": self.register.modelle()})
        if self.path == "/health":
            return self._json(200, {"status": "ok", "anbieter": len(self.register)})
        return self._json(404, {"error": {"message": "unbekannter Pfad", "type": "not_found"}})

    # ── POST /v1/chat/completions ─────────────────────────────────────────
    def do_POST(self):
        if not self._auth_ok():
            return self._verboten()
        if self.path in MEDIEN_PFAD:
            endpunkt, faehigkeit = MEDIEN_PFAD[self.path]
            return self._medien(endpunkt, faehigkeit)
        if self.path not in ("/v1/chat/completions", "/chat/completions"):
            return self._json(404, {"error": {"message": "unbekannter Pfad", "type": "not_found"}})
        laenge = self._laenge()
        if laenge is None:
            return self._json(400, {"error": {"message": "Content-Length fehlt/ungültig", "type": "invalid_request"}})
        if laenge > MAX_UPLOAD:
            return self._json(413, {"error": {"message": "Anfrage zu groß", "type": "too_large"}})
        try:
            payload = json.loads(self.rfile.read(laenge).decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            return self._json(400, {"error": {"message": "ungültiges JSON", "type": "invalid_request"}})

        modell = payload.get("model", "")
        try:
            anbieter, upstream = self.register.auflösen(modell)
        except KeyError as e:
            return self._json(400, {"error": {"message": str(e), "type": "unknown_model"}})
        payload["model"] = upstream
        stream = bool(payload.get("stream"))
        # Verhalten je Modell (anbieter/verhalten.py): Mindesttemperatur, Denktiefe, Wartezeit
        werte = self.register.verhalten(modell)[0]
        verhalten_mod.anwenden(payload, werte)
        zeit = werte["timeout"]

        try:
            if stream:
                self._stream(anbieter, payload, zeit)
            else:
                self._json(200, anbieter.chat(payload, stream=False, timeout=zeit))
        except UpstreamFehler as e:
            body = e.body if isinstance(e.body, dict) else {"error": {"message": str(e.body)}}
            return self._json(e.status, body)
        except NetzFehler as e:
            return self._json(502, {"error": {"message": f"Upstream nicht erreichbar: {e.detail}", "type": "upstream"}})
        except Exception as e:  # defensive: nie ohne Antwort abbrechen
            return self._json(500, {"error": {"message": str(e), "type": "gateway"}})

    def _stream(self, anbieter, payload, zeit=None):
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Connection", "close")
        self.end_headers()
        for zeile in anbieter.chat(payload, stream=True, timeout=zeit):
            self.wfile.write(zeile)
            self.wfile.flush()

    def _laenge(self):
        """Content-Length als nicht-negative Zahl, sonst None (kein Lesen bis EOF)."""
        try:
            n = int(self.headers.get("Content-Length", ""))
        except ValueError:
            return None
        return n if n >= 0 else None

    # ── POST Medien (Bild/Audio/Video/Embeddings) ─────────────────────────
    def _medien(self, endpunkt, faehigkeit):
        laenge = self._laenge()
        if laenge is None:
            return self._json(400, {"error": {"message": "Content-Length fehlt/ungültig", "type": "invalid_request"}})
        if laenge > MAX_UPLOAD:
            return self._json(413, {"error": {"message": "Upload zu groß", "type": "too_large"}})
        body = self.rfile.read(laenge)
        ct = self.headers.get("Content-Type", "") or ""
        ist_json = ct.lower().startswith("application/json")
        if ist_json:
            try:
                payload = json.loads(body.decode("utf-8"))
            except (ValueError, UnicodeDecodeError):
                return self._json(400, {"error": {"message": "ungültiges JSON", "type": "invalid_request"}})
            modell = payload.get("model", "")
        else:
            modell, m_start, m_end = _model_multipart(body, ct)
            if modell is None:
                return self._json(400, {"error": {"message": "Feld 'model' fehlt", "type": "invalid_request"}})
        try:
            anbieter, upstream = self.register.auflösen(modell)
        except KeyError as e:
            return self._json(400, {"error": {"message": str(e), "type": "unknown_model"}})
        if faehigkeit not in anbieter.faehigkeiten:
            return self._json(400, {"error": {"message": f"Anbieter {anbieter.name} kann {faehigkeit} nicht", "type": "capability"}})
        # Upstream-Modellname einsetzen
        if ist_json:
            payload["model"] = upstream
            body = json.dumps(payload).encode("utf-8")
        elif len(upstream) == len(modell):
            body = body[:m_start] + upstream.encode("utf-8") + body[m_end:]
        # multipart mit anderer Länge: unverändert lassen (siehe docs/ANBIETER.md)
        try:
            status, ant_ct, daten = anbieter.medien(endpunkt, body, ct)
        except NetzFehler as e:
            return self._json(502, {"error": {"message": f"Upstream nicht erreichbar: {e.detail}", "type": "upstream"}})
        except Exception as e:  # defensive: nie ohne Antwort abbrechen
            return self._json(500, {"error": {"message": str(e), "type": "gateway"}})
        # 1:1 weitergeben (Status, Content-Type, Bytes, Content-Length)
        self.send_response(status)
        self.send_header("Content-Type", ant_ct or "application/octet-stream")
        self.send_header("Content-Length", str(len(daten)))
        self.end_headers()
        self.wfile.write(daten)

def _model_multipart(body, content_type):
    """Nur das Formularfeld 'model' aus einem multipart-Body herauslesen.

    -> (wert:str|None, start:int, end:int). start/end markieren den Wert im
    Body, damit der Upstream-Name bei gleicher Länge an Ort und Stelle ersetzt
    werden kann. Kein cgi/email — ein kleiner gezielter Parser für genau dieses
    eine Feld.
    """
    m = re.search(r"boundary=(\"[^\"]+\"|[^;]+)", content_type)
    if not m:
        return None, 0, 0
    boundary = m.group(1).strip().strip('"')
    trenner = ("--" + boundary).encode("utf-8")
    pos = 0
    for teil in body.split(trenner):
        teil_start = pos
        pos += len(teil) + len(trenner)
        kopf, sep, inhalt = teil.partition(b"\r\n\r\n")
        if not sep or b"content-disposition" not in kopf.lower():
            continue
        if not re.search(rb'(?i)\bname="model"', kopf):
            continue
        start = teil_start + len(kopf) + len(sep)
        ende = teil_start + len(teil)
        # abschließendes CRLF vor dem nächsten Trenner gehört nicht zum Wert
        if body[ende - 2:ende] == b"\r\n":
            ende -= 2
        return body[start:ende].decode("utf-8", "replace").strip(), start, ende
    return None, 0, 0


# ── Server ────────────────────────────────────────────────────────────────
class Gateway(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True


def main(argv):
    cmd = argv[1] if len(argv) > 1 else "run"
    if cmd == "start":
        return start()
    if cmd == "stop":
        return stop()
    if cmd == "status":
        return status()
    if cmd in ("run", "serve"):
        return run()
    print(__doc__)
    return 2


def run():
    reg = Register()
    for w in reg.warnungen:
        print(f"Warnung: {w}", file=sys.stderr)
    Handler.register = reg
    srv = Gateway((HOST, PORT), Handler)
    print(f"clau_gateway auf http://{HOST}:{PORT}/v1 ({len(reg)} Anbieter)", file=sys.stderr)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()
    return 0


# ── Daemon-Steuerung ─────────────────────────────────────────────────────────
def _les_pid():
    try:
        with open(PID_FILE) as f:
            return int(f.read().strip())
    except (OSError, ValueError):
        return None


def _lebendig(pid):
    if not pid:
        return False
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def start():
    if _lebendig(_les_pid()):
        print(f"läuft bereits (PID {_les_pid()})")
        return 0
    os.makedirs(os.path.dirname(LOG_FILE), exist_ok=True)
    with open(LOG_FILE, "a") as log:
        proc = subprocess.Popen(
            [sys.executable, os.path.abspath(__file__), "run"],
            stdout=log, stderr=log, stdin=subprocess.DEVNULL,
            start_new_session=True)
    with open(PID_FILE, "w") as f:
        f.write(str(proc.pid))
    time.sleep(0.5)
    print(f"gestartet (PID {proc.pid}), Log: {LOG_FILE}")
    return 0


def stop():
    pid = _les_pid()
    if not _lebendig(pid):
        print("läuft nicht")
        if os.path.exists(PID_FILE):
            os.unlink(PID_FILE)
        return 0
    os.kill(pid, signal.SIGTERM)
    for _ in range(20):
        if not _lebendig(pid):
            break
        time.sleep(0.1)
    if os.path.exists(PID_FILE):
        os.unlink(PID_FILE)
    print(f"gestoppt (PID {pid})")
    return 0


def status():
    pid = _les_pid()
    if not _lebendig(pid):
        print("läuft nicht")
        return 1
    # /health abfragen (mit Token, falls gesetzt)
    hdr = {"Authorization": "Bearer " + TOKEN} if TOKEN else {}
    try:
        req = urllib.request.Request(f"http://{HOST}:{PORT}/health", headers=hdr)
        with urllib.request.urlopen(req, timeout=3) as r:
            print(f"läuft (PID {pid}): {r.read().decode()}")
        return 0
    except Exception as e:
        print(f"läuft (PID {pid}) aber /health nicht erreichbar: {e}")
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
