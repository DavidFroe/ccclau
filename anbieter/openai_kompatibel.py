"""Generischer Anbieter für jede OpenAI-kompatible API.

Deckt OpenAI, OpenRouter, Google (OpenAI-Modus), Alibaba/Qwen, DeepSeek,
lokale vLLM/Ollama … ab — alles, was POST {base}/chat/completions im
OpenAI-Format versteht. Nur Standardbibliothek (urllib), mit Zeitlimits und
zeilenweisem Streaming (SSE wird Byte-genau durchgereicht).
"""
import json
import urllib.error
import urllib.request

from .basis import Anbieter

# Endpunkte relativ zur Basis (die auf …/v1 endet)
CHAT_PFAD = "/chat/completions"
MODELL_PFAD = "/models"

# Medien: Zeitlimit pro Aufruf und Obergrenze für die Antwortgröße.
MEDIEN_TIMEOUT = 600            # Sekunden
MEDIEN_ANTWORT_MAX = 200 * 1024 * 1024   # 200 MB


class UpstreamFehler(Exception):
    """Der Upstream hat mit einem Fehler-Status geantwortet.

    status: HTTP-Status (z. B. 400, 429, 500)
    body:   geparstes JSON (dict) oder Roh-Text, wenn kein JSON
    """

    def __init__(self, status, body):
        super().__init__(f"Upstream {status}")
        self.status = status
        self.body = body


class NetzFehler(Exception):
    """Keine Verbindung zum Upstream (DNS, Timeout, …)."""

    def __init__(self, detail):
        super().__init__(detail)
        self.detail = detail


class OpenAIKompatibel(Anbieter):
    """Ein OpenAI-kompatibler Endpunkt als Anbieter."""

    def __init__(self, id, name, base_url, key="", extra_headers=None,
                 max_tokens=0, ctx=128000, modelle=None, timeout=300,
                 art="api_key", faehigkeiten=("text", "stream"), key_resolver=None, verhalten=None):
        super().__init__(id, name, art=art, faehigkeiten=faehigkeiten)
        self.base_url = base_url.rstrip("/")
        self.key = key or ""
        self.key_resolver = key_resolver
        self.extra_headers = dict(extra_headers or {})
        self.max_tokens = int(max_tokens or 0)
        self.ctx = int(ctx or 0)
        self.modelle_conf = list(modelle or [])
        self.timeout = timeout
        self.verhalten_conf = dict(verhalten or {})   # Anbieter-weites Verhalten (anbieter/verhalten.py)

    # ── Vertrag ──────────────────────────────────────────────────────────
    def modelle(self):
        out = []
        for m in self.modelle_conf:
            mid = str(m.get("id") or m.get("model") or "")
            if not mid:
                continue
            out.append({
                "id": mid,
                "name": m.get("name") or mid,
                "ctx": int(m.get("ctx") or self.ctx),
                "model": m.get("model") or mid,   # Upstream-Name (für die Auflösung)
                **({"verhalten": m["verhalten"]} if isinstance(m.get("verhalten"), dict) else {}),
            })
        return out

    def _header(self):
        h = {"Content-Type": "application/json",
             "User-Agent": "clau-gateway/1.0"}
        key = self.key
        if self.key_resolver is not None:
            try:
                key = self.key_resolver() or key
            except Exception:
                pass   # kein frisches Token → auf den (leeren) Key zurückfallen
        if key:
            h["Authorization"] = "Bearer " + key
        h.update(self.extra_headers)
        return h

    def _payload(self, payload):
        p = dict(payload)
        if self.max_tokens:
            mt = p.get("max_tokens")
            if mt is not None and int(mt) > self.max_tokens:
                p["max_tokens"] = self.max_tokens
        return p

    def chat(self, payload, stream=False, timeout=None):
        body = self._payload(payload)
        body["stream"] = bool(stream)
        daten = json.dumps(body).encode("utf-8")
        req = urllib.request.Request(self.base_url + CHAT_PFAD, data=daten,
                                     headers=self._header(), method="POST")
        try:
            resp = urllib.request.urlopen(req, timeout=timeout or self.timeout)
        except urllib.error.HTTPError as e:
            raise UpstreamFehler(e.code, _lesen_fehler(e)) from None
        except (urllib.error.URLError, OSError) as e:
            raise NetzFehler(str(getattr(e, "reason", e))) from None

        if stream:
            return _zeilen(resp)
        try:
            return json.loads(resp.read().decode("utf-8"))
        finally:
            resp.close()

    def gesundheit(self):
        """Leichter Check über /models (Standard bei OpenAI-kompatiblen)."""
        req = urllib.request.Request(self.base_url + MODELL_PFAD,
                                     headers=self._header(), method="GET")
        try:
            with urllib.request.urlopen(req, timeout=10) as r:
                data = json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            if e.code in (401, 403):
                return {"status": "fehler", "detail": "Schlüssel abgelehnt"}
            return {"status": "fehler", "detail": f"HTTP {e.code}"}
        except (urllib.error.URLError, OSError) as e:
            return {"status": "offline", "detail": str(getattr(e, "reason", e))}
        n = len(data.get("data") or [])
        return {"status": "ok", "detail": f"{n} Modelle"}

    # ── Phase 2 ──────────────────────────────────────────────────────────
    def medien(self, endpunkt, body, content_type):
        """Medien-Aufruf: POST base_url + endpunkt mit dem Body unverändert.

        Der Content-Type wird samt boundary durchgereicht (auch multipart).
        Antwort (Status, Content-Type, Bytes) wird 1:1 zurückgegeben — auch
        bei 4xx/5xx als Wert, nicht als Exception. Netzfehler werfen NetzFehler.
        """
        h = self._header()
        h["Content-Type"] = content_type
        req = urllib.request.Request(self.base_url + endpunkt, data=body,
                                     headers=h, method="POST")
        try:
            resp = urllib.request.urlopen(req, timeout=MEDIEN_TIMEOUT)
        except urllib.error.HTTPError as e:
            try:
                daten = e.read()
            except Exception:
                daten = b""
            return (e.code, e.headers.get("Content-Type", "") or "", daten)
        except (urllib.error.URLError, OSError) as e:
            raise NetzFehler(str(getattr(e, "reason", e))) from None
        try:
            ok, daten = _begrenzt_lesen(resp, MEDIEN_ANTWORT_MAX)
            ct = resp.headers.get("Content-Type", "") or ""
            if not ok:
                return (502, "text/plain", "Antwort zu groß (über 200 MB)".encode("utf-8"))
            return (resp.status, ct, daten)
        finally:
            resp.close()


def _lesen_fehler(err):
    """Body eines HTTP-Fehlers: JSON wenn möglich, sonst Text."""
    try:
        roh = err.read()
    except Exception:
        return ""
    try:
        return json.loads(roh.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return roh.decode("utf-8", "replace")


def _zeilen(resp):
    """SSE zeilenweise als Bytes ausliefern (inkl. Zeilenumbruch, unverändert)."""
    try:
        while True:
            zeile = resp.readline()
            if not zeile:
                break
            yield zeile
    finally:
        resp.close()


def _begrenzt_lesen(resp, max_bytes):
    """Bytes lesen, aber nie mehr als max_bytes + 1.

    -> (ok:bool, daten:bytes). ok=False, wenn die Grenze überschritten wurde
    (in dem Fall werden max_bytes+1 zurückgegeben, um es erkennbar zu machen).
    """
    buf = bytearray()
    while True:
        chunk = resp.read(65536)
        if not chunk:
            break
        buf += chunk
        if len(buf) > max_bytes:
            return False, bytes(buf[:max_bytes + 1])
    return True, bytes(buf)
