#!/usr/bin/env python3
"""sitzung_erlaubnis_mcp.py — MCP-Server (stdio): Rückfragen/Erlaubnis für eine Sitzung.

Werkzeug `erlaubnis`: Claude Code fragt den Nutzer (Erlaubnis, Multiple Choice).
Der Server legt die Frage als „offene Frage" der Sitzung ab und wartet (blockierend,
Zeitlimit) auf die Antwort des Nutzers über den Bot, die er dann zurückgibt.

Die Sitzung wird über die Umgebung CLAU_SITZUNG_ID bestimmt (vom Dienst gesetzt).
Nur Python-Standardbibliothek.
"""
import json
import os
import sys
import urllib.request

API = os.environ.get("CLAU_SITZUNGEN_API", "http://127.0.0.1:17777")
SID = os.environ.get("CLAU_SITZUNG_ID", "")
ZEITLIMIT = int(os.environ.get("CLAU_SITZUNG_FRAGE_ZEITLIMIT", 1800) or 1800)

TOOLS = [
    ("erlaubnis",
     "Frage den Nutzer (Erlaubnis oder Auswahl). Nutze dies, wenn du etwas tun willst, "
     "das du nicht selbst entscheiden darfst, oder eine Wahl brauchst. "
     "Gib die Frage klar an und bei Auswahl die Optionen als nummerierte Liste. "
     "Die Antwort des Nutzers kommt zurück; bei Zeitlimit wird abgelehnt.",
     {"frage": {"type": "string"},
      "optionen": {"type": "array", "items": {"type": "string"}},
      "standard": {"type": "string"},
      # Aufruf als --permission-prompt-tool von Claude Code: tool_name + input (+ tool_use_id)
      "tool_name": {"type": "string"},
      "input": {"type": "object"},
      "tool_use_id": {"type": "string"}},
     []),
]
# Eigene Server der Sitzung (Plugin, Zusatz-Server, pi_sub, clau_spawn): deren Werkzeuge sind erlaubt,
# sie wurden vom Admin für diese Sitzung eingerichtet. Alles andere wird dem Nutzer vorgelegt.
EIGENE_SERVER = [x for x in os.environ.get("CLAU_SITZUNG_MCP_ERLAUBT", "").split(",") if x]


# Zugangsschlüssel der lokalen API: ohne ihn könnte jede Webseite im Browser dieses Rechners
# (Anfragen an 127.0.0.1) oder ein fremder lokaler Benutzer Aufträge an Claude-Sitzungen schicken.
TOKEN_HEADER = "X-Clau-Sitzungen-Token"


def token_datei():
    return os.environ.get("CLAU_SITZUNGEN_TOKEN_DATEI") or os.path.join(
        os.environ.get("CLAU_SITZUNGEN_DIR",
                       os.path.join(os.path.expanduser("~"), ".local", "share", "clau", "sitzungen")),
        "api.token")


def api_token():
    try:
        with open(token_datei(), encoding="utf-8") as f:
            return f.read().strip()
    except OSError:
        return ""


def _post(pfad, daten):
    url = API + pfad
    req = urllib.request.Request(
        url, data=json.dumps(daten).encode("utf-8"),
        headers={"Content-Type": "application/json", TOKEN_HEADER: api_token()}, method="POST")
    with urllib.request.urlopen(req, timeout=ZEITLIMIT + 60) as r:
        return json.loads(r.read().decode("utf-8"))


def _erlaubnis_antwort(a):
    """Anfrage von Claude Code (--permission-prompt-tool): Antwort ist ein JSON-Text
    {"behavior": "allow", "updatedInput": …} oder {"behavior": "deny", "message": …}."""
    werkzeug, eingabe = str(a.get("tool_name") or ""), a.get("input")
    eingabe = eingabe if isinstance(eingabe, dict) else {}
    erlaubt = lambda: json.dumps({"behavior": "allow", "updatedInput": eingabe}, ensure_ascii=False)   # noqa: E731
    abgelehnt = lambda m: json.dumps({"behavior": "deny", "message": m}, ensure_ascii=False)          # noqa: E731
    teile = werkzeug.split("__", 2)
    if len(teile) == 3 and teile[0] == "mcp" and teile[1] in EIGENE_SERVER + ["clau_sitzung"]:
        return erlaubt()
    kurz = json.dumps(eingabe, ensure_ascii=False)
    kurz = kurz if len(kurz) <= 400 else kurz[:400] + " …"
    frage = {"frage": "Claude Code möchte %s ausführen:\n%s\nErlauben?" % (werkzeug or "ein Werkzeug", kurz),
             "optionen": ["1) Erlauben", "2) Ablehnen"], "standard": "2"}
    try:
        r = _post("/frage_warten", {"id": SID, "frage": frage, "zeitlimit_s": ZEITLIMIT})
    except Exception as e:
        return abgelehnt("Dienst nicht erreichbar (%r) – abgelehnt." % e)
    antwort = str(r.get("antwort", "")).strip().lower()
    if antwort[:1] == "1" or antwort.startswith(("erlaub", "ja", "ok", "yes", "allow")):
        return erlaubt()
    return abgelehnt("Der Nutzer hat nicht erlaubt: %s" % (antwort or "keine Antwort"))


def run(name, a):
    if name != "erlaubnis":
        return "Unbekanntes Werkzeug: %s" % name, True
    if a.get("tool_name"):
        return _erlaubnis_antwort(a), False
    frage = {
        "frage": a.get("frage", ""),
        "optionen": a.get("optionen") or [],
        "standard": a.get("standard", ""),
    }
    if not frage["frage"]:
        return "Fehler: 'frage' fehlt.", True
    try:
        r = _post("/frage_warten", {"id": SID, "frage": frage, "zeitlimit_s": ZEITLIMIT})
    except Exception as e:
        return "Fehler: Dienst nicht erreichbar (%r). Ablehnen." % e, True
    antwort = r.get("antwort", "")
    return antwort or "Ablehnen.", False


def reply(i, res=None, err=None):
    m = {"jsonrpc": "2.0", "id": i}
    m["error" if err else "result"] = err or res
    sys.stdout.write(json.dumps(m, ensure_ascii=False) + "\n")
    sys.stdout.flush()


for line in sys.stdin:
    try:
        r = json.loads(line)
    except ValueError:
        continue
    m, i = r.get("method"), r.get("id")
    if m == "initialize":
        reply(i, {"protocolVersion": r["params"].get("protocolVersion", "2024-11-05"),
                  "capabilities": {"tools": {}},
                  "serverInfo": {"name": "clau_sitzung", "version": "1.0"}})
    elif m == "tools/list":
        reply(i, {"tools": [{"name": n, "description": d,
                             "inputSchema": {"type": "object", "properties": p, "required": req}}
                            for n, d, p, req in TOOLS]})
    elif m == "tools/call":
        try:
            txt, bad = run(r["params"]["name"], r["params"].get("arguments") or {})
        except Exception as e:
            txt, bad = "Fehler: %r" % e, True
        reply(i, {"content": [{"type": "text", "text": txt}], "isError": bad})
    elif m == "ping":
        reply(i, {})   # nanobot prüft so, ob der Server lebt – ein Fehler hier ließ jeden Werkzeugaufruf scheitern
    elif m == "resources/list":
        reply(i, {"resources": []})
    elif m == "resources/templates/list":
        reply(i, {"resourceTemplates": []})
    elif m == "prompts/list":
        reply(i, {"prompts": []})
    elif i is not None:
        reply(i, err={"code": -32601, "message": "unbekannt"})
