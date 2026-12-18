#!/usr/bin/env python3
"""stufen_mcp.py – Sub-Werkzeug stufe_fertig für Stufenarbeit (stdio-MCP). Nur aktiv mit CLAU_STUFEN_JOB=<Auftrag> (setzt clau --spawn
für Stufen-Aufträge, siehe stufen.py und docs/STUFEN.md); sonst ist die Werkzeugliste leer."""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import stufen  # noqa: E402

I = {"type": "integer"}
S = {"type": "string"}
TOOL = {"name": "stufe_fertig",
        "description": "Meldet die aktuelle Stufe als fertig. Zuerst läuft das Prüftor (falls definiert): rot → du reparierst und rufst erneut auf. "
                       "Grün → der Master wird informiert, der Aufruf wartet bis zur Frist auf weiter/korrigiere/stopp; ohne Reaktion geht es "
                       "automatisch weiter (nur bei grünem Prüftor). Danach nichts mehr tun: die nächste Stufe startet frisch.",
        "inputSchema": {"type": "object", "properties": {"stufe": S, "zusammenfassung": S, "dateien": {"type": "array", "items": S}},
                         "required": ["stufe", "zusammenfassung"]}}


def job():
    return os.environ.get("CLAU_STUFEN_JOB") or ""


def reply(i, res=None, err=None):
    m = {"jsonrpc": "2.0", "id": i}
    m["error" if err else "result"] = err or res
    sys.stdout.write(json.dumps(m, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def aufruf(a):
    try:
        txt, bad = stufen.stufe_fertig(job(), a.get("stufe", ""), a.get("zusammenfassung", ""), a.get("dateien") or [])
    except stufen.StufenFehler as e:
        return str(e), True
    return txt, bad


def main():
    for line in sys.stdin:
        try:
            r = json.loads(line)
        except ValueError:
            continue
        m, i = r.get("method"), r.get("id")
        if m == "initialize":
            reply(i, {"protocolVersion": (r.get("params") or {}).get("protocolVersion", "2024-11-05"), "capabilities": {"tools": {}},
                      "serverInfo": {"name": "stufen", "version": "1.0"}})
        elif m == "tools/list":
            reply(i, {"tools": [TOOL] if job() else []})
        elif m == "tools/call":
            if not job():
                txt, bad = "keine Stufenarbeit aktiv", True
            else:
                try:
                    txt, bad = aufruf((r.get("params") or {}).get("arguments") or {})
                except Exception as e:
                    txt, bad = "Fehler: %r" % (e,), True
            reply(i, {"content": [{"type": "text", "text": txt}], "isError": bool(bad)})
        elif m == "ping":
            reply(i, {})
        elif m in ("resources/list", "prompts/list"):
            reply(i, {"resources" if m.startswith("res") else "prompts": []})
        elif i is not None:
            reply(i, err={"code": -32601, "message": "unbekannt"})


if __name__ == "__main__":
    main()
