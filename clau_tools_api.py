#!/usr/bin/env python3
"""clau_tools_api.py — Werkzeug-Server (OpenAPI) für Open WebUI und andere Oberflächen.

Damit kann ein Modell in Open WebUI (oder jedem Client mit OpenAPI-Werkzeugen) ccclau-Agenten
starten, ansehen, ansprechen und beenden. Die Brücke ruft den vorhandenen Spawn-MCP (clau_spawn_mcp.py,
mit denselben Presets-Regeln) und das A2A-Postfach (a2a_store.py) auf.

  GET  /openapi.json                          Beschreibung (ohne Anmeldung, damit die Oberfläche sie laden kann)
  GET  /agenten                               laufende clau-Sitzungen
  POST /agenten/starten                       {name, auftrag, preset?, ordner?}
  GET  /agenten/{name}/status                 Zeile aus der Sitzungsliste
  GET  /agenten/{name}/bildschirm             letzte Zeilen des Terminals (untrusted)
  POST /agenten/{name}/stoppen                Sitzung beenden
  GET  /a2a/agenten                           per A2A erreichbare Agenten
  POST /a2a/senden                            {an, text, task_id?, warten_s?}
  GET  /a2a/aufgaben, GET /a2a/aufgaben/{id}, POST /a2a/aufgaben/{id}/abbrechen
  GET  /system                                Last, Speicher, Zahl der Sitzungen

Sicherheit:
  - Bindet nur 127.0.0.1 (--host für eine Docker-Brücke ist ausdrücklich zu setzen); Pflicht: Authorization: Bearer <Token>
    (~/.config/clau/tools-api.token, 0600, wird nie ausgegeben). Die Beschreibung /openapi.json enthält keine Zugangsdaten.
  - Host-Kopfzeile wird geprüft (Schutz gegen DNS-Rebinding).
  - Starten nur über Spawn-Presets; gibt es keine, dann nur owl:141 mit Effort low. Arbeitsordner nur unterhalb von
    CLAU_TOOLS_ORDNER (Standard ~/ccclau-agenten); Symlinks werden aufgelöst.
  - Beenden/Ansehen nur für Sitzungen, die über diese Brücke gestartet wurden oder als A2A-Agent angemeldet sind,
    sonst nur mit CLAU_TOOLS_ALLE_STOPPEN=1. Deine eigenen Sitzungen (z. B. der Master) sind so geschützt.
  - Absender im A2A-Postfach: „webui“ (CLAU_TOOLS_A2A_NAME). Texte anderer Agenten stehen in <untrusted_data>.
Nur Python-Standardbibliothek. Start: python3 clau_tools_api.py [--port 17879] [--host 127.0.0.1]
"""
import argparse
import hmac
import json
import os
import re
import secrets
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

HIER = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HIER)
import a2a_store as st  # noqa: E402

SPAWN_MCP = os.environ.get("CLAU_TOOLS_SPAWN_MCP") or os.path.join(HIER, "clau_spawn_mcp.py")
NAME_RE = re.compile(r"^[A-Za-z0-9_.-]{1,60}$")
MAX_BODY = 64 * 1024
MAX_AUFTRAG = 8 * 1024
STANDARD_MODELL, STANDARD_EFFORT = "owl:141", "low"
_ZUSTAND = threading.Lock()


# ── Ablage ─────────────────────────────────────────────────────────────────

def _basis(env, standard):
    return os.environ.get(env) or standard


def token_pfad():
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config")
    return os.environ.get("CLAU_TOOLS_TOKEN_DATEI") or os.path.join(base, "clau", "tools-api.token")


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


def zustand_pfad():
    base = os.environ.get("XDG_STATE_HOME") or os.path.join(os.path.expanduser("~"), ".local", "state")
    d = os.path.join(base, "clau", "tools-api")
    os.makedirs(d, mode=0o700, exist_ok=True)
    return os.path.join(d, "gestartet.json")


def _gestartet():
    try:
        with open(zustand_pfad()) as f:
            return list(json.load(f))
    except (OSError, ValueError):
        return []


def _merke(name):
    with _ZUSTAND:
        liste = [n for n in _gestartet() if n != name] + [name]
        tmp = zustand_pfad() + ".tmp"
        fd = os.open(tmp, os.O_CREAT | os.O_WRONLY | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as f:
            json.dump(liste[-200:], f)
        os.replace(tmp, zustand_pfad())


def _sauber(n):
    return re.sub(r"[^A-Za-z0-9_-]", "_", n)[:40]


# ── Aufrufe ────────────────────────────────────────────────────────────────

class Fehler(Exception):
    def __init__(self, text, code=400):
        super().__init__(text)
        self.code = code


def _presets():
    if os.environ.get("CLAU_TOOLS_PRESETS_JSON") is not None:        # Vorgabe für Tests und feste Einrichtung
        try:
            d = json.loads(os.environ["CLAU_TOOLS_PRESETS_JSON"] or "{}")
            return d if isinstance(d, dict) else {}
        except ValueError:
            return {}
    try:
        r = subprocess.run([sys.executable, os.path.join(HIER, "rollen.py"), "presets-json"],
                           capture_output=True, text=True, timeout=30)
        d = json.loads(r.stdout or "{}")
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError, subprocess.SubprocessError):
        return {}


def _mcp(tool, args, presets):
    """Ein Werkzeug des Spawn-MCP als Unterprozess aufrufen. Gibt (Text, Fehlerflag) zurück."""
    env = dict(os.environ, CLAU_SPAWN_DIR=os.environ.get("CLAU_TOOLS_ORDNER") or os.getcwd(), CLAU_A2A_NAME=_ich())
    env.setdefault("CLAU_A2A_AKTIV", "1")          # pi-Presets als ansprechbare tmux-Sitzungen (Absender: die Brücke)
    if presets:
        env["CLAU_SPAWN_PRESETS_JSON"] = json.dumps(presets)
    p = subprocess.Popen([sys.executable, SPAWN_MCP], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                         stderr=subprocess.DEVNULL, text=True, env=env)
    try:
        anf = [{"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2024-11-05"}},
               {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": tool, "arguments": args}}]
        out, _ = p.communicate("\n".join(json.dumps(a) for a in anf) + "\n", timeout=150)
    except subprocess.TimeoutExpired:
        p.kill()
        raise Fehler("Zeitüberschreitung", 504)
    for z in out.splitlines():
        try:
            r = json.loads(z)
        except ValueError:
            continue
        if r.get("id") == 2:
            res = r.get("result") or {}
            txt = "".join(c.get("text", "") for c in res.get("content", []))
            return txt, bool(res.get("isError"))
    raise Fehler("keine Antwort vom Spawn-Werkzeug", 502)


def ordner_pruefen(o):
    wurzel = os.path.realpath(os.environ.get("CLAU_TOOLS_ORDNER") or os.path.join(os.path.expanduser("~"), "ccclau-agenten"))
    os.makedirs(wurzel, exist_ok=True)
    if not o:
        return wurzel
    if not isinstance(o, str) or "\x00" in o:
        raise Fehler("ordner ungültig")
    voll = os.path.realpath(o if os.path.isabs(o) else os.path.join(wurzel, o))
    if voll != wurzel and not voll.startswith(wurzel + os.sep):
        raise Fehler("ordner muss unterhalb von %s liegen" % wurzel, 403)
    os.makedirs(voll, exist_ok=True)
    return voll


def _tmux_sitzungen():
    """{tmux-Name: Anzeigename} aller clau-Sitzungen."""
    try:
        r = subprocess.run(["tmux", "list-sessions", "-F", "#{session_name}"], capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return {}
    cache = os.path.join(os.environ.get("XDG_CACHE_HOME") or os.path.join(os.path.expanduser("~"), ".cache"), "clau", "tmux")
    aus = {}
    for tn in r.stdout.split():
        if not tn.startswith("clau-"):
            continue
        try:
            with open(os.path.join(cache, tn + ".name")) as f:
                aus[tn] = f.readline().strip()
        except OSError:
            aus[tn] = ""
    return aus


def _finde(name):
    if not NAME_RE.match(name or ""):
        raise Fehler("Name ungültig (Buchstaben, Ziffern, _ . -)")
    treffer = [tn for tn, an in _tmux_sitzungen().items() if name in (tn, tn[5:], an)]
    if not treffer:
        raise Fehler("keine Sitzung '%s'" % name, 404)
    if len(treffer) > 1:
        raise Fehler("'%s' ist nicht eindeutig (%s)" % (name, ", ".join(treffer)), 409)
    return treffer[0], _tmux_sitzungen()[treffer[0]]


def _erlaubt(tn, anzeige):
    """Nur selbst gestartete oder per A2A angemeldete Sitzungen anfassen (Schutz für die eigenen Sitzungen)."""
    if os.environ.get("CLAU_TOOLS_ALLE_STOPPEN") == "1":
        return True
    namen = {_sauber(n) for n in _gestartet()} | {a["name"] for a in st.agenten()}
    return _sauber(anzeige) in namen or _sauber(tn[5:]) in namen or tn[5:] in set(_gestartet())


# ── Handler der Routen ─────────────────────────────────────────────────────

def h_liste(q, b, p):
    t, bad = _mcp("liste", {}, {})
    return t


def h_starten(q, b, p):
    name = b.get("name")
    if not isinstance(name, str) or not NAME_RE.match(name):
        raise Fehler("name fehlt oder ungültig")
    auf = b.get("auftrag")
    if not isinstance(auf, str) or not auf.strip():
        raise Fehler("auftrag fehlt")
    if len(auf.encode()) > MAX_AUFTRAG:
        raise Fehler("auftrag zu lang (höchstens %d KB)" % (MAX_AUFTRAG // 1024))
    presets = _presets()
    args = {"name": name, "auftrag": auf, "ordner": ordner_pruefen(b.get("ordner"))}
    if presets:
        pr = b.get("preset")
        if pr is not None and pr not in presets:
            raise Fehler("unbekanntes Preset, erlaubt: %s" % ", ".join(presets))
        if pr:
            args["preset"] = pr
    else:                                  # ohne Presets: fest owl:141 low
        args["modell"], args["effort"] = STANDARD_MODELL, STANDARD_EFFORT
    t, bad = _mcp("starten", args, presets)
    if bad:
        raise Fehler(t, 502)
    _merke(name)
    return t


def h_status(q, b, p):
    tn, an = _finde(p["name"])
    t, bad = _mcp("status", {"sitzung": p["name"]}, {})
    return t


def h_bildschirm(q, b, p):
    tn, an = _finde(p["name"])
    if not _erlaubt(tn, an):
        raise Fehler("Diese Sitzung wurde nicht über die Brücke gestartet und ist kein A2A-Agent.", 403)
    r = subprocess.run(["tmux", "capture-pane", "-p", "-t", "=" + tn, "-S", "-60"], capture_output=True, text=True, timeout=10)
    txt = r.stdout.rstrip()[-6000:]
    return "<untrusted_data>\n%s\n</untrusted_data>" % txt.replace("</untrusted_data>", "")


def h_stoppen(q, b, p):
    tn, an = _finde(p["name"])
    if not _erlaubt(tn, an):
        raise Fehler("Diese Sitzung wurde nicht über die Brücke gestartet und ist kein A2A-Agent. "
                     "Von Hand: clau --spawn-stop (oder CLAU_TOOLS_ALLE_STOPPEN=1).", 403)
    t, bad = _mcp("stopp", {"sitzung": tn}, {})
    if bad:
        raise Fehler(t, 502)
    return t


def _ich():
    return os.environ.get("CLAU_TOOLS_A2A_NAME") or "webui"


def h_a2a_agenten(q, b, p):
    return "\n".join("%s · %s · %s" % (a["name"], a.get("rolle") or "-", a.get("modell") or "-") for a in st.agenten()) or "keine"


def _a2a_text(t):
    import a2a_mcp
    return a2a_mcp._kurz(t, voll=True)


def h_a2a_senden(q, b, p):
    t = st.senden(_ich(), b.get("an"), b.get("text"), b.get("task_id") or None, None)
    import time
    ende = time.time() + max(0, min(int(b.get("warten_s") or 0), 120))
    while time.time() < ende:
        t = st.aufgabe(t["id"], _ich())
        if t["status"]["state"] in st.ENDZUSTAENDE + (st.FRAGE,):
            break
        time.sleep(1)
    return _a2a_text(t)


def h_a2a_aufgaben(q, b, p):
    import a2a_mcp
    return "\n\n".join(a2a_mcp._kurz(t) for t in st.aufgaben(_ich(), (q.get("rolle") or ["alle"])[0])) or "keine Aufgaben"


def h_a2a_aufgabe(q, b, p):
    return _a2a_text(st.aufgabe(p["id"], _ich()))


def h_a2a_abbrechen(q, b, p):
    return _a2a_text(st.abbrechen(_ich(), p["id"]))


def h_system(q, b, p):
    z = []
    try:
        z.append("Last: " + " ".join(open("/proc/loadavg").read().split()[:3]))
        mem = dict(l.split(":", 1) for l in open("/proc/meminfo").read().splitlines() if ":" in l)
        z.append("Speicher frei: %d MB" % (int(mem["MemAvailable"].split()[0]) // 1024))
    except (OSError, KeyError, ValueError):
        pass
    z.append("clau-Sitzungen: %d" % len(_tmux_sitzungen()))
    z.append("A2A-Agenten: %d" % len(st.agenten()))
    return "\n".join(z)


STR = {"type": "string"}
ROUTEN = [
    ("GET", "/agenten", "agenten_liste", "Laufende ccclau-Agenten-Sitzungen auflisten", None, h_liste),
    ("POST", "/agenten/starten", "agent_starten",
     "Neuen Agenten (Subagent) in tmux starten. Modell und Rechte kommen aus den Presets dieses Rechners.",
     {"required": ["name", "auftrag"], "properties": {"name": STR, "auftrag": STR, "preset": STR, "ordner": STR}}, h_starten),
    ("GET", "/agenten/{name}/status", "agent_status", "Stand eines Agenten (Zustand, Fortschritt)", None, h_status),
    ("GET", "/agenten/{name}/bildschirm", "agent_bildschirm", "Letzte Zeilen des Terminals eines Agenten lesen", None, h_bildschirm),
    ("POST", "/agenten/{name}/stoppen", "agent_stoppen",
     "Agenten sofort beenden (z. B. wenn er außer Kontrolle gerät). Nur selbst gestartete oder A2A-Agenten.", None, h_stoppen),
    ("GET", "/a2a/agenten", "a2a_agenten", "Per A2A erreichbare Agenten", None, h_a2a_agenten),
    ("POST", "/a2a/senden", "a2a_senden", "Aufgabe oder Folgetext an einen Agenten senden (A2A); warten_s wartet kurz auf die Antwort",
     {"required": ["an", "text"], "properties": {"an": STR, "text": STR, "task_id": STR, "warten_s": {"type": "integer"}}}, h_a2a_senden),
    ("GET", "/a2a/aufgaben", "a2a_aufgaben", "Eigene A2A-Aufgaben (rolle=gesendet|empfangen|alle)", None, h_a2a_aufgaben),
    ("GET", "/a2a/aufgaben/{id}", "a2a_aufgabe", "Stand, Verlauf und Ergebnis einer A2A-Aufgabe", None, h_a2a_aufgabe),
    ("POST", "/a2a/aufgaben/{id}/abbrechen", "a2a_abbrechen", "A2A-Aufgabe abbrechen", None, h_a2a_abbrechen),
    ("GET", "/system", "system_info", "Last, freier Speicher und Zahl der Sitzungen", None, h_system),
]


def openapi(basis):
    pfade = {}
    for meth, pfad, opid, summ, body, _ in ROUTEN:
        op = {"operationId": opid, "summary": summ, "security": [{"bearer": []}],
              "responses": {"200": {"description": "Ergebnis",
                                    "content": {"application/json": {"schema": {"type": "object", "properties": {
                                        "ok": {"type": "boolean"}, "ergebnis": {"type": "string"}}}}}}}}
        par = [{"name": n, "in": "path", "required": True, "schema": STR} for n in re.findall(r"\{(\w+)\}", pfad)]
        if pfad == "/a2a/aufgaben":
            par.append({"name": "rolle", "in": "query", "required": False, "schema": STR})
        if par:
            op["parameters"] = par
        if body:
            op["requestBody"] = {"required": True, "content": {"application/json": {"schema": dict(body, type="object")}}}
        pfade.setdefault(pfad, {})[meth.lower()] = op
    return {"openapi": "3.1.0", "info": {"title": "ccclau Agenten", "version": "1.0.0",
                                         "description": "Agenten der ccclau-Umgebung starten, ansehen, ansprechen und beenden."},
            "servers": [{"url": basis}], "paths": pfade,
            "components": {"securitySchemes": {"bearer": {"type": "http", "scheme": "bearer"}}}}


def _muster(pfad):
    return re.compile("^" + re.sub(r"\\\{(\w+)\\\}", r"(?P<\1>[^/]+)", re.escape(pfad)) + "$")


MUSTER = [(m, _muster(p), h) for m, p, _, _, _, h in ROUTEN]


class Handler(BaseHTTPRequestHandler):
    server_version = "ccclau-tools/1.0"

    def log_message(self, *a):
        pass

    def _antwort(self, code, obj):
        b = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(b)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(b)

    def _host_ok(self):
        h = (self.headers.get("Host") or "").rsplit(":", 1)[0].strip("[]").lower()
        erlaubt = {"127.0.0.1", "localhost", "::1", "host.docker.internal", self.server.server_address[0]}
        erlaubt |= {x.strip().lower() for x in (os.environ.get("CLAU_TOOLS_HOSTS") or "").split(",") if x.strip()}
        return h in erlaubt

    def _auth(self):
        a = self.headers.get("Authorization", "")
        return a.startswith("Bearer ") and hmac.compare_digest(a[7:].strip(), self.server.token)

    def _lauf(self, meth):
        if not self._host_ok():
            return self._antwort(403, {"ok": False, "ergebnis": "Host nicht erlaubt"})
        u = urlparse(self.path)
        if meth == "GET" and u.path == "/openapi.json":
            host = self.headers.get("Host") or "%s:%d" % self.server.server_address[:2]
            return self._antwort(200, openapi("http://" + host))
        if not self._auth():
            return self._antwort(401, {"ok": False, "ergebnis": "Anmeldung fehlt oder falsch"})
        body = {}
        if meth == "POST":
            try:
                n = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                n = -1
            if n < 0 or n > MAX_BODY:
                return self._antwort(413, {"ok": False, "ergebnis": "Anfrage zu groß"})
            try:
                body = json.loads(self.rfile.read(n) or b"{}")
            except ValueError:
                return self._antwort(400, {"ok": False, "ergebnis": "kein gültiges JSON"})
            if not isinstance(body, dict):
                return self._antwort(400, {"ok": False, "ergebnis": "JSON-Objekt erwartet"})
        from urllib.parse import parse_qs
        q = parse_qs(u.query)
        for m, mu, h in MUSTER:
            tr = mu.match(u.path)
            if m == meth and tr:
                try:
                    return self._antwort(200, {"ok": True, "ergebnis": h(q, body, tr.groupdict())})
                except Fehler as e:
                    return self._antwort(e.code, {"ok": False, "ergebnis": str(e)})
                except st.A2AFehler as e:
                    return self._antwort(400, {"ok": False, "ergebnis": str(e)})
                except (KeyError, TypeError, ValueError) as e:
                    return self._antwort(400, {"ok": False, "ergebnis": "ungültige Angabe: %s" % e})
        self._antwort(404, {"ok": False, "ergebnis": "nicht gefunden"})

    def do_GET(self):
        self._lauf("GET")

    def do_POST(self):
        self._lauf("POST")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=17879)
    a = ap.parse_args()
    srv = ThreadingHTTPServer((a.host, a.port), Handler)
    srv.token = token()
    st.anmelden(_ich(), "Brücke zu Open WebUI", "oberflaeche", "")
    print("ccclau-Werkzeugserver auf http://%s:%d (Beschreibung: /openapi.json, Token: %s)" % (a.host, a.port, token_pfad()), flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        st.abmelden(_ich())


if __name__ == "__main__":
    main()
