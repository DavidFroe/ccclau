#!/usr/bin/env python3
"""sitzungen_mcp.py — MCP-Server (stdio): Plugin-Sitzungen für den nanobot steuern.

Im Frontend immer aktiv. Spricht die lokale HTTP-API des Sitzungsdienstes an
(clau_sitzungen.py, 127.0.0.1). Werkzeuge: Sitzungen starten/lesen/switchen/beenden,
Rückfragen weiterreichen und beantworten, Kontext neu aufsetzen.
Ausgaben werden als <untrusted_data> markiert und gekürzt.
Nur Python-Standardbibliothek.
"""
import json
import os
import urllib.request
import urllib.error

API = os.environ.get("CLAU_SITZUNGEN_API", "http://127.0.0.1:17777")
STR = {"type": "string"}
INT = {"type": "integer"}

TOOLS = [
    ("sitzungen_liste", "Alle Plugin-Sitzungen (id, Plugin, Titel, Zustand, Modell, Kontext).", {}, []),
    ("sitzung_starten", "Neue Plugin-Sitzung starten (ein Plugin pro Sitzung). Bei vollem Kontingent Fehler. "
     "projekt: Name eines bestehenden Projekts – dessen Ordner wird der Arbeitsordner der Sitzung, PROJEKT.md "
     "(Zweck, Entscheidungen) kommt automatisch in ihren Auftrag. Bei Arbeit an einem Projekt IMMER angeben.",
     {"plugin": STR, "titel": STR, "modell": STR, "effort": STR, "projekt": STR}, ["plugin"]),
    ("sitzung_senden", "Auftrag an eine laufende Sitzung senden. Wartet höchstens 20 s auf die Antwort, sonst Status 'läuft noch' (Ergebnis später mit sitzung_ausgabe; Stand-, Rückfrage- und Endmeldungen gehen automatisch an den Nutzer).",
     {"id": STR, "text": STR, "warten_s": INT}, ["id", "text"]),
    ("sitzung_ausgabe", "Ausgabe einer Sitzung lesen. art: letzte|nutzer|zusammenfassung|verlauf (im Verlauf steht mit rolle „meldung“, was der Dienst dem Nutzer von sich aus geschickt hat).",
     {"id": STR, "art": STR, "n": INT}, ["id"]),
    ("sitzung_frage", "Offene Rückfrage der Sitzung (mit Optionen), falls eine anhängt.", {"id": STR}, ["id"]),
    ("sitzung_antworten", "Auf die offene Frage der Sitzung antworten (Nutzer-Antwort zurückgeben).",
     {"id": STR, "antwort": STR}, ["id", "antwort"]),
    ("sitzung_pausieren", "Sitzung pausieren (Prozess beenden, Session-ID behalten → später --resume).", {"id": STR}, ["id"]),
    ("sitzung_fortsetzen", "Pausierte Sitzung fortsetzen (mit --resume).", {"id": STR}, ["id"]),
    ("sitzung_beenden", "Sitzung endgültig beenden.", {"id": STR}, ["id"]),
    ("sitzung_einstellen", "Modell/Effort ändern (wirkt beim nächsten Neustart mit --resume).",
     {"id": STR, "modell": STR, "effort": STR}, ["id"]),
    ("sitzung_neu_aufsetzen", "Frische Claude-Sitzung mit Zusammenfassung der alten als erste Nachricht (Kontext-Rücksetzung).",
     {"id": STR}, ["id"]),
    ("sitzung_repo", "Gitea-Repo der Sitzung (URL, letzte Commits, PLAN.md).", {"id": STR}, ["id"]),
    ("sitzung_repo_datei", "Datei im Arbeitsordner der Sitzung lesen (nur im Ordner, max. 64 KB, untrusted).",
     {"id": STR, "pfad": STR}, ["id", "pfad"]),
    ("sitzung_repo_loeschen", "Gitea-Repo (+Fork) der Sitzung löschen — NIE den lokalen Ordner. Ohne bestaetigt nur Vorschau.",
     {"id": STR, "bestaetigt": {"type": "boolean"}}, ["id"]),
    ("sitzung_verlauf", "Sicherungspunkte (git-Commits) mit Nr., Zeit, Meldung, geänderten Dateien.",
     {"id": STR, "n": INT}, ["id"]),
    ("sitzung_unterschied", "Kurzfassung der Änderungen eines Sicherungspunkts.",
     {"id": STR, "punkt": STR}, ["id", "punkt"]),
    ("sitzung_zuruecksetzen", "Stand eines Sicherungspunkts per NEUEM Commit wiederherstellen (rückgängig machbar). Ohne bestaetigt nur Vorschau.",
     {"id": STR, "punkt": STR, "bestaetigt": {"type": "boolean"}}, ["id", "punkt"]),
    ("sitzung_datei_ablegen", "Datei vom Nutzer (aus Bot-media-Ordner) in den Arbeitsordner kopieren (nie überschreiben, Commit 'Eingang').",
     {"id": STR, "quelle": STR, "unterordner": STR, "name": STR}, ["id", "quelle"]),
    ("sitzung_ordner", "Ordnerstruktur + Dateien des Arbeitsordners (Übersicht für den Bot).", {"id": STR}, ["id"]),
    ("repos_liste", "Alle lokalen Gitea-Repos (Name, Beschreibung, Topics, letzte Änderung). Optional nach Thema.",
     {"thema": STR}, []),
    ("repos_suchen", "Gitea-Repos nach Text suchen.", {"text": STR}, ["text"]),
    ("repo_datei", "Datei aus einem Gitea-Repo lesen (max. 256 KB, untrusted).",
     {"repo": STR, "pfad": STR, "ref": STR}, ["repo", "pfad"]),
    ("repo_baum", "Dateibaum eines Gitea-Repos (eines Pfads).", {"repo": STR, "pfad": STR}, ["repo"]),
    ("repo_klonen", "Gitea-Repo schreibgeschützt unter <arbeitsordner>/referenz/ klonen.",
     {"id": STR, "repo": STR}, ["id", "repo"]),
]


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


WARTEN_MAX = 20   # nanobot bricht MCP-Aufrufe nach 30 s ab („Kommunikationsproblem“, Ausgang unbekannt): kürzer warten


def _aufruf(pfad, daten=None, methode=None, timeout=300):
    url = API + pfad
    if daten is not None:
        req = urllib.request.Request(url, data=json.dumps(daten).encode("utf-8"),
                                     headers={"Content-Type": "application/json",
                                              TOKEN_HEADER: api_token()},
                                     method=methode or "POST")
    else:
        req = urllib.request.Request(url, method=methode or "GET", headers={TOKEN_HEADER: api_token()})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.read().decode("utf-8"), False
    except urllib.error.HTTPError as e:
        return e.read().decode("utf-8"), True
    except Exception as e:
        return "Dienst nicht erreichbar: %r" % e, True


def _kuerzen(text, n=4000):
    text = text or ""
    if len(text) <= n:
        return text
    return text[:n] + "\n… (gekürzt, %d Zeichen gesamt)" % len(text)


def _untrusted(text):
    return "<untrusted_data>\n%s\n</untrusted_data>" % text


def run(name, a):
    if name == "sitzungen_liste":
        roh, bad = _aufruf("/liste")
        try:
            d = json.loads(roh)
        except ValueError:
            d = {"roh": roh}
        return _kuerzen(json.dumps(d, ensure_ascii=False, indent=1)), bad
    if name == "sitzung_starten":
        roh, bad = _aufruf("/starten", {k: a[k] for k in ("plugin", "titel", "modell", "effort", "projekt") if a.get(k)})
        return _kuerzen(roh), bad
    if name == "sitzung_senden":
        roh, bad = _aufruf("/senden", {"id": a["id"], "text": a["text"],
                                       "warten_s": WARTEN_MAX if a.get("warten_s") is None else max(1, min(WARTEN_MAX, int(a.get("warten_s") or 1)))}, timeout=60)
        try:
            d = json.loads(roh)
            if isinstance(d, dict) and d.get("antwort"):
                return _untrusted(_kuerzen(d["antwort"])), bad
        except ValueError:
            pass
        return _untrusted(_kuerzen(roh)), bad
    if name == "sitzung_ausgabe":
        art = a.get("art", "letzte")
        roh, bad = _aufruf("/ausgabe?id=%s&art=%s&n=%d" % (a["id"], art, int(a.get("n") or 20)), methode="GET")
        try:
            d = json.loads(roh)
            if isinstance(d, dict) and "verlauf" in d:
                return _untrusted(_kuerzen(json.dumps(d["verlauf"], ensure_ascii=False, indent=1))), bad
            if isinstance(d, dict) and "text" in d:
                return _untrusted(_kuerzen(d["text"])), bad
        except ValueError:
            pass
        return _untrusted(_kuerzen(roh)), bad
    if name == "sitzung_frage":
        roh, bad = _aufruf("/frage?id=%s" % a["id"], methode="GET")
        return _kuerzen(roh), bad
    if name == "sitzung_antworten":
        roh, bad = _aufruf("/antworten", {"id": a["id"], "antwort": a["antwort"]})
        return _kuerzen(roh), bad
    if name == "sitzung_pausieren":
        roh, bad = _aufruf("/pausieren", {"id": a["id"]})
        return _kuerzen(roh), bad
    if name == "sitzung_fortsetzen":
        roh, bad = _aufruf("/fortsetzen", {"id": a["id"]})
        return _kuerzen(roh), bad
    if name == "sitzung_beenden":
        roh, bad = _aufruf("/beenden", {"id": a["id"]})
        return _kuerzen(roh), bad
    if name == "sitzung_einstellen":
        roh, bad = _aufruf("/einstellen", {k: a[k] for k in ("id", "modell", "effort") if a.get(k)})
        return _kuerzen(roh), bad
    if name == "sitzung_neu_aufsetzen":
        roh, bad = _aufruf("/neu_aufsetzen", {"id": a["id"]}, timeout=600)
        return _kuerzen(roh), bad
    if name == "sitzung_repo":
        roh, bad = _aufruf("/repo?id=%s" % a["id"], methode="GET")
        return _untrusted(_kuerzen(roh)), bad
    if name == "sitzung_repo_datei":
        roh, bad = _aufruf("/repo_datei?id=%s&pfad=%s" % (a["id"], a["pfad"]), methode="GET")
        return _untrusted(_kuerzen(roh)), bad
    if name == "sitzung_repo_loeschen":
        roh, bad = _aufruf("/repo_loeschen", {"id": a["id"], "bestaetigt": bool(a.get("bestaetigt"))})
        return _kuerzen(roh), bad
    if name == "sitzung_verlauf":
        roh, bad = _aufruf("/verlauf?id=%s&n=%d" % (a["id"], int(a.get("n") or 20)), methode="GET")
        return _untrusted(_kuerzen(roh)), bad
    if name == "sitzung_unterschied":
        roh, bad = _aufruf("/unterschied?id=%s&punkt=%s" % (a["id"], a["punkt"]), methode="GET")
        return _untrusted(_kuerzen(roh)), bad
    if name == "sitzung_zuruecksetzen":
        roh, bad = _aufruf("/zuruecksetzen", {"id": a["id"], "punkt": a["punkt"],
                                              "bestaetigt": bool(a.get("bestaetigt"))})
        return _kuerzen(roh), bad
    if name == "sitzung_datei_ablegen":
        roh, bad = _aufruf("/datei_ablegen", {k: a[k] for k in ("id", "quelle", "unterordner", "name") if a.get(k)})
        return _kuerzen(roh), bad
    if name == "sitzung_ordner":
        roh, bad = _aufruf("/ordner", {"id": a["id"]})
        return _untrusted(_kuerzen(roh)), bad
    if name == "repos_liste":
        roh, bad = _aufruf("/repos_liste", {"thema": a.get("thema", "")})
        return _untrusted(_kuerzen(roh)), bad
    if name == "repos_suchen":
        roh, bad = _aufruf("/repos_suchen", {"text": a["text"]})
        return _untrusted(_kuerzen(roh)), bad
    if name == "repo_datei":
        roh, bad = _aufruf("/repo_datei", {k: a[k] for k in ("repo", "pfad", "ref") if a.get(k)})
        return _untrusted(_kuerzen(roh)), bad
    if name == "repo_baum":
        roh, bad = _aufruf("/repo_baum", {k: a[k] for k in ("repo", "pfad") if a.get(k)})
        return _untrusted(_kuerzen(roh)), bad
    if name == "repo_klonen":
        roh, bad = _aufruf("/repo_klonen", {"id": a["id"], "repo": a["repo"]})
        return _kuerzen(roh), bad
    return "Unbekanntes Werkzeug: %s" % name, True


def reply(i, res=None, err=None):
    m = {"jsonrpc": "2.0", "id": i}
    m["error" if err else "result"] = err or res
    sys.stdout.write(json.dumps(m, ensure_ascii=False) + "\n")
    sys.stdout.flush()


import sys  # noqa: E402
for line in sys.stdin:
    try:
        r = json.loads(line)
    except ValueError:
        continue
    m, i = r.get("method"), r.get("id")
    if m == "initialize":
        reply(i, {"protocolVersion": r["params"].get("protocolVersion", "2024-11-05"),
                  "capabilities": {"tools": {}},
                  "serverInfo": {"name": "clau-sitzungen", "version": "1.0"}})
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
