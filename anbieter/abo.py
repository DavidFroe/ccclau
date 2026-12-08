"""Abo-Anmeldungen (OAuth) für Anbieter — nur Standardbibliothek.

Drei Arten:
  geraet  – RFC 8628 Device-Authorization-Grant (Code + URL anzeigen, pollen)
  pkce    – Authorization-Code + PKCE (S256); Rückruf per lokalem Server auf
            127.0.0.1 (Zufallsport) ODER manuelles Einfügen der Rückruf-URL,
            weil der Server selbst keinen Browser hat
  cli     – Brücke über ein externes CLI (anthropic über das offizielle `claude`)

OAuth-Konstanten (Endpunkte, client_id, scopes, Ablauf) stammen NUR aus
OpenClaw (MIT-Lizenz), extensions/*/… — die Herkunft steht je Anbieter in
der Tabelle ABO unten. Was dort nicht eindeutig feststeht, ist
art="unbekannt" mit Hinweis „Endpunkte fehlen“.

Regeln:
  * Zeitlimit 30 s je HTTP-Anfrage.
  * Token/Secrets nie in Ausgaben, Logs oder Fehlermeldungen.
  * Token-Datei ~/.config/clau/anbieter/<id>.token, Rechte 600.
"""
import base64
import hashlib
import json
import os
import re
import secrets
import socket
import socketserver
import stat
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler

ZEITLIMIT = 30          # Sekunden je HTTP-Anfrage
ABLAUF_PUFFER = 60      # s: darunter wird automatisch aufgefrischt


class AboFehler(Exception):
    """Anmeldung/Auffrischen fehlgeschlagen (ohne Token-Inhalt)."""


# ── kleine HTTP-Hilfen ───────────────────────────────────────────────────
def _parse(roh):
    try:
        return json.loads(roh.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return roh.decode("utf-8", "replace")


def _http(url, body=None, header=None, method=None, timeout=ZEITLIMIT):
    """Eine Anfrage; liefert (status, geparster-Body).

    body: dict → form-encoded, bytes/str → unverändert. Netzfehler werfen
    AboFehler; HTTP-Fehler (4xx/5xx) werden als Wert zurückgegeben, damit
    OAuth-Fehlercodes (authorization_pending, …) gelesen werden können.
    """
    h = dict(header or {})
    daten = None
    if body is not None:
        if isinstance(body, dict):
            daten = urllib.parse.urlencode(body).encode("utf-8")
            h.setdefault("Content-Type", "application/x-www-form-urlencoded")
        elif isinstance(body, str):
            daten = body.encode("utf-8")
        else:
            daten = body
    if method is None:
        method = "POST" if daten is not None else "GET"
    req = urllib.request.Request(url, data=daten, headers=h, method=method)
    try:
        resp = urllib.request.urlopen(req, timeout=timeout)
    except urllib.error.HTTPError as e:
        try:
            roh = e.read()
        except Exception:
            roh = b""
        return e.code, _parse(roh)
    except (urllib.error.URLError, OSError) as e:
        raise AboFehler(f"Netzfehler: {getattr(e, 'reason', e)}") from None
    try:
        roh = resp.read()
        return resp.status, _parse(roh)
    finally:
        resp.close()


def _discovery(url):
    """OpenID-Discovery-Dokument laden (leeres dict bei Fehler)."""
    if not url:
        return {}
    status, ant = _http(url, method="GET")
    if status >= 400 or not isinstance(ant, dict):
        return {}
    return ant


def _normalisieren(ant):
    """OAuth-Antwort → Token-Record; setzt expires_at (epoch) aus expires_in."""
    rec = dict(ant) if isinstance(ant, dict) else {}
    if "expires_at" not in rec and rec.get("expires_in"):
        try:
            rec["expires_at"] = int(time.time()) + int(rec["expires_in"])
        except (TypeError, ValueError):
            pass
    return rec


def bearer(rec):
    """Der für den Authorization-Header zu verwendende Wert (Token oder Key)."""
    if not isinstance(rec, dict):
        return ""
    return rec.get("access_token") or rec.get("key") or ""


# ── Token-Datei ──────────────────────────────────────────────────────────
def token_verzeichnis():
    cfg = os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config")
    return os.path.join(cfg, "clau", "anbieter")


_ID_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,63}$")


def token_pfad(id):
    # id landet im Dateinamen: nur einfache Namen, kein ../ oder /
    if not isinstance(id, str) or not _ID_RE.match(id) or ".." in id:
        raise AboFehler(f"Ungültige Anbieter-ID: {id!r}")
    return os.path.join(token_verzeichnis(), id + ".token")


def _geschuetzt_oeffnen(pfad):
    """Datei von Anfang an mit Rechten 600 anlegen (kein offenes Zeitfenster)."""
    try:
        os.unlink(pfad)
    except FileNotFoundError:
        pass
    fd = os.open(pfad, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    return os.fdopen(fd, "w", encoding="utf-8")


def token_speichern(id, daten):
    """Token-Record als JSON nach ~/.config/clau/anbieter/<id>.token (600)."""
    verz = token_verzeichnis()
    os.makedirs(verz, exist_ok=True)
    os.chmod(verz, 0o700)
    pfad = token_pfad(id)
    tmp = pfad + ".tmp"
    with _geschuetzt_oeffnen(tmp) as f:
        json.dump(daten, f, ensure_ascii=False)
    os.replace(tmp, pfad)
    os.chmod(pfad, 0o600)
    return pfad


def token_loesen(id):
    """Gespeicherten Token-Record lesen (dict) oder None, wenn nicht vorhanden."""
    pfad = token_pfad(id)
    if not os.path.exists(pfad):
        return None
    try:
        with open(pfad, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def token_loeschen(id):
    """Token-Datei entfernen (stille, wenn nicht vorhanden)."""
    try:
        os.remove(token_pfad(id))
        return True
    except FileNotFoundError:
        return False
    except OSError:
        return False


# ── Auffrischen ──────────────────────────────────────────────────────────
def auffrischen(cfg, token):
    """Neues Token per refresh_token holen; liefert neuen Token-Record.

    cfg: {token_url, client_id, client_secret?, scope?, json_body?,
          refresh_grant?, body_extra?}
    """
    grant = cfg.get("refresh_grant") or "refresh_token"
    body = {"grant_type": grant, "refresh_token": token.get("refresh_token", "")}
    if cfg.get("client_id"):
        body["client_id"] = cfg["client_id"]
    if cfg.get("client_secret"):
        body["client_secret"] = cfg["client_secret"]
    if cfg.get("scope"):
        body["scope"] = cfg["scope"]
    body.update(cfg.get("body_extra") or {})
    if cfg.get("json_body"):
        status, ant = _http(cfg["token_url"], body=json.dumps(body).encode(),
                            header={"Content-Type": "application/json"})
    else:
        status, ant = _http(cfg["token_url"], body=body)
    if status >= 400 or not bearer(ant):
        raise AboFehler("Auffrischen fehlgeschlagen (Token ungültig oder abgelaufen).")
    rec = _normalisieren(ant)
    # refresh_token kann weggelassen werden → alten behalten
    if not rec.get("refresh_token"):
        rec["refresh_token"] = token.get("refresh_token", "")
    return rec


def _abgelaufen_bald(rec, puffer=ABLAUF_PUFFER):
    if not isinstance(rec, dict) or not bearer(rec):
        return True
    exp = rec.get("expires_at")
    if not exp:
        return False   # kein Ablauf bekannt → gilt als gültig
    return time.time() >= (int(exp) - puffer)


def token_laden(id, cfg=None, ausgabe=None):
    """Frischen Token-Record für einen Anbieter liefern.

    Liest die Token-Datei; wenn der Ablauf näher als ABLAUF_PUFFER liegt,
    wird automatisch aufgefrischt und gespeichert. cfg wird für das
    Auffrischen verwendet (standardmäßig aus ABO). Liefert dict oder wirft
    AboFehler, wenn kein (gültiges) Token da ist.
    """
    rec = token_loesen(id)
    if rec is None:
        raise AboFehler(f"{id} ist nicht per Abo angemeldet (kein Token).")
    cfg = cfg if cfg is not None else (eintrag(id) or {})
    if _abgelaufen_bald(rec):
        if not rec.get("refresh_token"):
            raise AboFehler(f"{id}: Token abgelaufen und kein Refresh-Token vorhanden — bitte neu anmelden.")
        rec = auffrischen(cfg, rec)
        token_speichern(id, rec)
    if not bearer(rec):
        raise AboFehler(f"{id}: Token ohne nutzbaren Wert.")
    return rec


# ── RFC 8628: Device-Code ────────────────────────────────────────────────
def geraetecode(cfg, ausgabe=print):
    """Device-Flow: Code + URL anzeigen, dann Token-Endpunkt pollen.

    cfg: {device_url?, token_url?, discovery_url?, client_id, scope?,
          grant_type?, json_body?, body_extra?}
    Liefert den neuen Token-Record (dict).
    """
    device_url = cfg.get("device_url")
    token_url = cfg.get("token_url")
    if not device_url or not token_url:
        d = _discovery(cfg.get("discovery_url"))
        device_url = device_url or d.get("device_authorization_endpoint")
        token_url = token_url or d.get("token_endpoint")
    if not device_url or not token_url:
        raise AboFehler("Endpunkte fehlen (device_url/token_url).")

    body = {"client_id": cfg.get("client_id", "")}
    if cfg.get("scope"):
        body["scope"] = cfg["scope"]
    body.update(cfg.get("body_extra") or {})
    if cfg.get("json_body"):
        status, ant = _http(device_url, body=json.dumps(body).encode(),
                            header={"Content-Type": "application/json"})
    else:
        status, ant = _http(device_url, body=body)
    if not isinstance(ant, dict) or not ant.get("device_code"):
        raise AboFehler("Device-Code nicht erhalten.")

    device_code = ant["device_code"]
    user_code = ant.get("user_code")
    uri = ant.get("verification_uri_complete") or ant.get("verification_uri")
    interval = int(ant.get("interval", 5) or 5)
    expires_in = int(ant.get("expires_in", 600) or 600)

    ausgabe("Bitte in einem Browser anmelden:")
    if uri:
        ausgabe(f"  URL:  {uri}")
    if user_code:
        ausgabe(f"  Code: {user_code}")
    ausgabe("Warte auf Bestätigung …")

    grant = cfg.get("grant_type") or "urn:ietf:params:oauth:grant-type:device_code"
    ende = time.time() + expires_in
    while time.time() < ende:
        time.sleep(interval)
        tbody = {"client_id": cfg.get("client_id", ""), "device_code": device_code,
                "grant_type": grant}
        if cfg.get("json_body"):
            status, ant = _http(token_url, body=json.dumps(tbody).encode(),
                                header={"Content-Type": "application/json"})
        else:
            status, ant = _http(token_url, body=tbody)
        if isinstance(ant, dict) and bearer(ant):
            return _normalisieren(ant)
        err = ant.get("error") if isinstance(ant, dict) else None
        if err == "authorization_pending":
            continue
        if err == "slow_down":
            interval += 5
            continue
        if err in ("expired_token", "access_denied"):
            raise AboFehler(f"Anmeldung fehlgeschlagen ({err}).")
        raise AboFehler("Anmeldung fehlgeschlagen (unbekannter Fehler).")
    raise AboFehler("Zeitlimit: Device-Code ist abgelaufen.")


# ── PKCE ─────────────────────────────────────────────────────────────────
def _pkce_verifier():
    return base64.urlsafe_b64encode(secrets.token_bytes(32)).rstrip(b"=").decode("ascii")


def _pkce_challenge(verifier):
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")


def _zufallsport():
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]
    finally:
        s.close()


class _RueckrufHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        p = urllib.parse.urlparse(self.path)
        q = dict(urllib.parse.parse_qsl(p.query))
        if p.path != getattr(self.server, "pfad", "/callback"):
            self._antwort(404, "Unbekannt")
            return
        if q.get("state") != getattr(self.server, "state", None):
            # nur verwerfen, nicht abbrechen: sonst könnte jeder lokale Prozess die Anmeldung stören
            self._antwort(400, "State-Fehler")
            return
        if q.get("code"):
            self.server.ergebnis["code"] = q["code"]
            self._antwort(200, "Anmeldung erfolgreich — du kannst diesen Tab schließen.")
        else:
            self.server.ergebnis["fehler"] = q.get("error") or "Kein Code im Rückruf."
            self._antwort(400, "Fehler")

    def _antwort(self, status, text):
        self.send_response(status)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.end_headers()
        self.wfile.write(text.encode("utf-8"))

    def log_message(self, *a):
        pass


def _rueckruf_server(port, pfad, state, ergebnis):
    srv = socketserver.TCPServer(("127.0.0.1", port), _RueckrufHandler)
    srv.pfad = pfad
    srv.state = state
    srv.ergebnis = ergebnis
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


def _parse_url(zeile):
    return dict(urllib.parse.parse_qsl(urllib.parse.urlparse(zeile).query))


def _code_aus_url(zeile, state):
    q = _parse_url(zeile)
    if q.get("state") != state:
        raise AboFehler("State stimmt nicht überein — Rückruf verworfen.")
    if q.get("error"):
        raise AboFehler(f"Anmeldung abgelehnt ({q['error']}).")
    if not q.get("code"):
        raise AboFehler("Kein Code in der Rückruf-URL.")
    return q["code"]


def _rueckruf(port, pfad, state, eingabe, ausgabe, timeout=600):
    """Code per lokalem Rückruf ODER manuell eingegebener URL holen (state prüfen)."""
    ergebnis = {}
    srv = _rueckruf_server(port, pfad, state, ergebnis)
    interaktiv = eingabe is input
    try:
        ausgabe("Warte auf den Rückruf … "
                + ("(oder die komplette Rückruf-URL hier einfügen, Enter)" if interaktiv else ""))
        ende = time.time() + timeout
        while time.time() < ende:
            if "code" in ergebnis:
                return ergebnis["code"]
            if "fehler" in ergebnis:
                raise AboFehler(ergebnis["fehler"])
            if interaktiv:
                try:
                    import select
                    bereit, _, _ = select.select([sys.stdin], [], [], 1.0)
                except (OSError, ValueError, ImportError):
                    bereit = []
                if sys.stdin in bereit:
                    zeile = sys.stdin.readline().strip()
                    if zeile:
                        return _code_aus_url(zeile, state)
            else:
                zeile = eingabe().strip()
                if zeile:
                    return _code_aus_url(zeile, state)
        raise AboFehler("Zeitlimit erreicht (kein Rückruf).")
    finally:
        srv.shutdown()
        srv.server_close()


def pkce(cfg, ausgabe=print, eingabe=input, timeout=600):
    """Authorization-Code + PKCE (S256); liefert den neuen Token-Record.

    cfg: {authorize_url, token_url, client_id, scope?, redirect_port?,
          redirect_path?, client_secret?, json_body?, auth_extra?, body_extra?}
    """
    authorize_url = cfg["authorize_url"]
    token_url = cfg["token_url"]
    verifier = _pkce_verifier()
    state = secrets.token_urlsafe(24)
    port = cfg.get("redirect_port") or _zufallsport()
    pfad = cfg.get("redirect_path") or "/callback"
    redirect_uri = f"http://127.0.0.1:{port}{pfad}"

    params = {
        "client_id": cfg.get("client_id", ""),
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "state": state,
        "code_challenge": _pkce_challenge(verifier),
        "code_challenge_method": "S256",
    }
    if cfg.get("scope"):
        params["scope"] = cfg["scope"]
    params.update(cfg.get("auth_extra") or {})
    sep = "&" if "?" in authorize_url else "?"
    url = authorize_url + sep + urllib.parse.urlencode(params)

    ausgabe("Bitte in einem Browser anmelden:")
    ausgabe(f"  {url}")

    code = _rueckruf(port, pfad, state, eingabe, ausgabe, timeout=timeout)

    tbody = {
        "grant_type": "authorization_code",
        "client_id": cfg.get("client_id", ""),
        "code": code,
        "redirect_uri": redirect_uri,
        "code_verifier": verifier,
    }
    if cfg.get("client_secret"):
        tbody["client_secret"] = cfg["client_secret"]
    tbody.update(cfg.get("body_extra") or {})
    if cfg.get("json_body"):
        status, ant = _http(token_url, body=json.dumps(tbody).encode(),
                            header={"Content-Type": "application/json"})
    else:
        status, ant = _http(token_url, body=tbody)
    if not isinstance(ant, dict) or not bearer(ant):
        raise AboFehler("Token-Austausch fehlgeschlagen.")
    return _normalisieren(ant)


# ── Tabelle: alle Katalog-Anbieter mit Abo-Login ─────────────────────────
# Konstanten/Ablauf NUR aus OpenClaw (MIT). Herkunft je Anbieter im Kommentar.
ABO = {
    # extensions/github-copilot/login.ts — Device-Flow, kein Refresh-Token.
    "github-copilot": {
        "art": "geraet",
        "device_url": "https://github.com/login/device/code",
        "token_url": "https://github.com/login/oauth/access_token",
        "client_id": "Iv1.b507a08c87ecfe98",
        "scope": "read:user",
        "hinweis": "Kein Refresh-Token — bei Ablauf neu anmelden.",
    },
    # extensions/xai/xai-oauth.ts — Device-Flow, Endpunkte per Discovery.
    "xai": {
        "art": "geraet",
        "discovery_url": "https://auth.x.ai/.well-known/openid-configuration",
        "token_url": "https://auth.x.ai/oauth/token",
        "client_id": "b1a00492-073a-47ea-816f-4c329264a828",
        "scope": "openid profile email offline_access grok-cli:access api:access",
        "hinweis": "",
    },
    # extensions/radius/oauth.ts — Device-Flow (Katalog sagt „pkce“, Code sagt device).
    "radius": {
        "art": "geraet",
        "device_url": "https://radius.pi.dev/v1/oauth/device",
        "token_url": "https://radius.pi.dev/v1/oauth/token",
        "client_id": "pi-gateway",
        "scope": "gateway offline_access",
        "hinweis": "",
    },
    # extensions/opencode-go/console-oauth.ts — Device-Flow, JSON-Body.
    "opencode-go": {
        "art": "geraet",
        "device_url": "https://opencode.ai/console/auth/device/code",
        "token_url": "https://opencode.ai/console/auth/device/token",
        "client_id": "openclaw",
        "json_body": True,
        "hinweis": "",
    },
    # extensions/minimax/oauth.ts + oauth-region.ts — Device-Flow (global/cn).
    "minimax": {
        "art": "geraet",
        "device_url": "https://account.minimax.io/oauth2/device/code",
        "token_url": "https://account.minimax.io/oauth2/token",
        "client_id": "78257093-7e40-4613-99e0-527b14b39113",
        "scope": "group_id profile model.completion",
        "hinweis": "Region „global“; für CN: account.minimaxi.com.",
    },
    # extensions/chutes/oauth.ts — PKCE (Loopback); client_id kommt aus der App-Konfig.
    "chutes": {
        "art": "pkce",
        "authorize_url": "https://api.chutes.ai/idp/authorize",
        "token_url": "https://api.chutes.ai/idp/token",
        "client_id": "",
        "hinweis": "client_id ist hier nicht fest — ggf. im Katalog/der App setzen.",
    },
    # extensions/openrouter/oauth.ts — PKCE, liefert einen API-Key (kein OAuth-Token).
    "openrouter": {
        "art": "pkce",
        "authorize_url": "https://openrouter.ai/auth",
        "token_url": "https://openrouter.ai/api/v1/auth/keys",
        "client_id": "",
        "redirect_port": 3000,
        "redirect_path": "/openrouter-oauth/callback",
        "json_body": True,
        "hinweis": "Liefert einen API-Key statt eines OAuth-Tokens.",
    },
    # extensions/google/plan-oauth.ts — PKCE + DPoP (ES256); Consumer-OAuth eingestellt.
    "google": {
        "art": "pkce",
        "authorize_url": "https://accounts.google.com/o/oauth2/v2/auth",
        "token_url": "https://oauth2.googleapis.com/token",
        "client_id": "",   # nicht im Repo: CLAU_ABO_GOOGLE_CLIENT_ID / _CLIENT_SECRET setzen
        "scope": "openid email profile https://www.googleapis.com/auth/generative-language.peruserquota",
        "redirect_port": 8787,
        "redirect_path": "/oauth2callback",
        "hinweis": "Google-Consumer-OAuth von Google eingestellt; DPoP (ES256) nötig — evtl. nicht nutzbar. "
                   "Client-ID/-Secret nicht im Repo: CLAU_ABO_GOOGLE_CLIENT_ID und CLAU_ABO_GOOGLE_CLIENT_SECRET setzen.",
    },
    # extensions/openai/… — PKCE (SIWC); Autorisierungs-URL nicht in den gelesenen Dateien.
    "openai": {
        "art": "unbekannt",
        "token_url": "https://auth.openai.com/oauth/token",
        "client_id": "app_EMoamEEZ73f0CkXaXp7hrann",
        "hinweis": "Endpunkte fehlen: Autorisierungs-URL/Codex-Device nicht eindeutig.",
    },
    # Kein OpenClaw-Quelltext unter den genannten Dateien → Endpunkte unbekannt.
    "meta": {
        "art": "unbekannt",
        "hinweis": "Endpunkte fehlen (kein OpenClaw-Quelltext).",
    },
    "microsoft-foundry": {
        "art": "unbekannt",
        "hinweis": "Endpunkte fehlen (Entra/az, kein OpenClaw-Quelltext).",
    },
    # opencode (Zen) hat eigene, hier nicht gelesene Console-OAuth-Datei.
    "opencode": {
        "art": "unbekannt",
        "hinweis": "Endpunkte fehlen (eigene Zen-Console, nicht eingelesen).",
    },
    # anthropic — Brücke über das offizielle claude-CLI (keine OAuth-Konstanten).
    "anthropic": {
        "art": "cli",
        "programm": "claude",
        "hinweis": "Anmeldung über das offizielle claude-CLI (/login).",
    },
}


def _mit_umgebung(id, e):
    """client_id/client_secret aus der Umgebung (CLAU_ABO_<ID>_CLIENT_ID/_CLIENT_SECRET) überschreiben die
    Tabelle — Geheimnisse gehören nicht ins Repo, nur in die eigene Konfiguration."""
    if e is None:
        return None
    e = dict(e)
    basis = "CLAU_ABO_" + re.sub(r"[^A-Z0-9]", "_", id.upper())
    for feld in ("client_id", "client_secret"):
        w = os.environ.get(basis + "_" + feld.upper())
        if w:
            e[feld] = w
    return e


def eintrag(id):
    """ABO-Eintrag für eine id (dict, mit Umgebungswerten) oder None."""
    return _mit_umgebung(id, ABO.get(id))
