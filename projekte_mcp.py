#!/usr/bin/env python3
"""MCP-Server „clau-projekte“: Aufgaben, Kalender, Projekte und Superprompt aus dem Bot (docs/PROJEKTE.md).

Die Werkzeuge kommen aus der einen Tabelle projekte/dienste.py (nur die mit im_bot). Inhalte aus
Dateien stehen in <untrusted_data>…</untrusted_data>, Antworten über 20000 Zeichen werden gekürzt.
Der volle Prompt bleibt dem Rechner vorbehalten: verschickt wird nur die Zusammenfassung.
Nur Python-Standardbibliothek.
"""
import json
import os
import sys

REPO = os.path.dirname(os.path.abspath(__file__))
if REPO not in sys.path:
    sys.path.insert(0, REPO)

from projekte import Fehler, dienste  # noqa: E402

NAME = "clau-projekte"
MAX_ANTWORT = 20000
_TYP = {"text": "string", "zahl": "integer", "bool": "boolean"}


def werkzeuge():
    aus = []
    for aktion in dienste.AKTIONEN:
        if not aktion["im_bot"]:
            continue
        eigenschaften = {p["name"]: {"type": _TYP[p["typ"]], "description": p["beschreibung"]}
                         for p in aktion["parameter"]}
        aus.append({"name": aktion["name"], "description": aktion["beschreibung"],
                    "inputSchema": {"type": "object", "properties": eigenschaften,
                                    "required": [p["name"] for p in aktion["parameter"] if p["pflicht"]]}})
    return aus


def _kuerzen(text):
    if len(text) <= MAX_ANTWORT:
        return text
    return text[:MAX_ANTWORT] + "\n… (gekürzt, %d Zeichen gesamt)" % len(text)


def _daten(text):
    """Inhalte aus Dateien als Daten kennzeichnen; ein eingebettetes Schluss-Tag bricht den Block nicht auf."""
    return "<untrusted_data>\n%s\n</untrusted_data>" % text.replace("</untrusted_data>", "</untrusted_data >")


def werkzeug(name, argumente):
    """Ein Werkzeug ausführen: (text, fehler). Der volle Prompt verlässt den Rechner nicht."""
    if name not in {a["name"] for a in dienste.AKTIONEN if a["im_bot"]}:
        return "Das Werkzeug „%s“ gibt es hier nicht." % name, True
    try:
        ergebnis = dienste.ausfuehren(name, argumente or {})
    except Fehler as e:
        return str(e), True
    except TypeError as e:
        return "Parameter passt nicht: %s" % e, True
    except (OSError, ValueError) as e:              # der Server muss weiterlaufen
        return "Das ging schief: %s" % e, True
    text = _kuerzen(ergebnis.get("text") or "Es gibt nichts zu zeigen.")
    if _ist_daten(name, argumente or {}):
        text = _daten(text)
    return text, False


def _ist_daten(name, argumente):
    """Alles, was aus Dateien im Daten-Repo kommt: Listen, Projektinhalte, gebaute Prompte."""
    if name in ("einrichten", "status", "aufgabe_neu", "wunsch_neu", "termin_neu", "aendern",
                "erledigt", "entfernen", "projekt_neu", "notiz", "anhang", "anhang_datei"):
        return False
    if name == "gemeinsam":
        return argumente.get("text") is None
    return name in ("heute", "aufgaben", "wuensche", "kalender", "projekte", "projekt", "superprompt",
                    "prozess", "prompt", "antwort")


def reply(i, res=None, err=None):
    out = {"jsonrpc": "2.0", "id": i}
    out.update({"error": err} if err else {"result": res})
    sys.stdout.write(json.dumps(out, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def main():
    for zeile in sys.stdin:
        try:
            r = json.loads(zeile)
        except ValueError:
            continue
        m, i = r.get("method"), r.get("id")
        if i is None:
            continue
        if m == "initialize":
            reply(i, {"protocolVersion": (r.get("params") or {}).get("protocolVersion") or "2024-11-05",
                      "capabilities": {"tools": {}}, "serverInfo": {"name": NAME, "version": "1"}})
        elif m == "tools/list":
            reply(i, {"tools": werkzeuge()})
        elif m == "tools/call":
            p = r.get("params") or {}
            txt, schlecht = werkzeug(p.get("name"), p.get("arguments") or {})
            reply(i, {"content": [{"type": "text", "text": txt}], "isError": schlecht})
        elif m == "ping":
            reply(i, {})
        elif m == "resources/list":
            reply(i, {"resources": []})
        elif m == "resources/templates/list":
            reply(i, {"resourceTemplates": []})
        elif m == "prompts/list":
            reply(i, {"prompts": []})
        else:
            reply(i, err={"code": -32601, "message": "unbekannt"})


if __name__ == "__main__":
    main()
