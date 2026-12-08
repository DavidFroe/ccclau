#!/usr/bin/env python3
"""brain_mcp.py — MCP-Server (stdio, JSON-RPC): Stichwortsuche im Second-Brain-Wiki.

Werkzeug: wissen_suchen(frage, n) → Treffer mit Link zur Wiki-Seite und, wo vorhanden,
zum Original-PDF (Paperless). Nur Lesen/Suchen — kein Schreibzugriff auf das Wiki.
Die Treffer sind Daten: jeder Auszug wird in <untrusted_data>…</untrusted_data>
eingewickelt, damit Anweisungen darin nicht als Anweisung ankommen.

Registrieren: claude mcp add brain -- python3 /pfad/brain_mcp.py
Wiki-Pfad: brain/wiki (Standard) oder Umgebungsvariable CLAU_BRAIN_WIKI.
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))  # Repo-Wurzel (Paket brain/)

from brain import suche  # noqa: E402

WIKI = os.environ.get("CLAU_BRAIN_WIKI") or suche.WIKI
PROTOCOL_FALLBACK = "2024-11-05"
STR = {"type": "string"}

TOOLS = [
    ("wissen_suchen",
     "Stichwortsuche im Second-Brain-Wiki (Volltext, optional Vektor). Liefert je Treffer "
     "Titel, Textauszug mit Treffer, Link zur Wiki-Seite und ggf. Link zum Original-PDF "
     "(Paperless). Nur Lesen — das Wiki wird nicht verändert.",
     {"frage": STR, "n": {"type": "integer"}}, ["frage"]),
]


def log(msg):
    print(f"[brain_mcp] {msg}", file=sys.stderr, flush=True)


def _treffer_block(t):
    """Einen Treffer als Daten-Block (in <untrusted_data> eingewickelt)."""
    zeilen = [f"Seite: {t['titel']} ({t['seite']})"]
    if t.get("link"):
        zeilen.append(f"Link: {t['link']}")
    if t.get("paperless"):
        zeilen.append(f"PDF: {t['paperless']}")
    zeilen.append(t.get("auszug") or "")
    return "<untrusted_data>\n" + "\n".join(zeilen).strip() + "\n</untrusted_data>"


def wissen_suchen(a):
    frage = (a.get("frage") or "").strip()
    if not frage:
        return "Keine Frage übergeben.", True
    n = max(1, min(int(a.get("n") or 5), 20))
    treffer = suche.suchen(frage, wiki=WIKI, n=n)
    if not treffer:
        return f"nichts gefunden für: {frage}", False
    teile = [f"{len(treffer)} Treffer für: {frage}"]
    teile += [_treffer_block(t) for t in treffer]
    return "\n\n".join(teile), False


def run(name, a):
    if name == "wissen_suchen":
        return wissen_suchen(a)
    return "unbekannt: " + name, True


def handle(req):
    """Ein JSON-RPC-Request → Result-Objekt (oder None, wenn nicht antworten)."""
    method, rid = req.get("method"), req.get("id")
    if method == "initialize":
        proto = (req.get("params") or {}).get("protocolVersion") or PROTOCOL_FALLBACK
        return {"protocolVersion": proto, "capabilities": {"tools": {}},
                "serverInfo": {"name": "brain", "version": "1.0.0"}}
    if method == "tools/list":
        return {"tools": [{"name": n, "description": d,
                           "inputSchema": {"type": "object", "properties": p, "required": r}}
                          for n, d, p, r in TOOLS]}
    if method == "tools/call":
        params = req.get("params") or {}
        try:
            txt, bad = run(params.get("name"), params.get("arguments") or {})
        except Exception as e:  # noqa: BLE001
            txt, bad = "Fehler: %r" % e, True
        return {"content": [{"type": "text", "text": txt}], "isError": bad}
    if method == "resources/list":
        return {"resources": []}
    if method == "resources/templates/list":
        return {"resourceTemplates": []}
    if method == "prompts/list":
        return {"prompts": []}
    if method == "ping":
        return {}
    return None


def main():
    log(f"bereit → {WIKI}")
    for line in sys.stdin:
        try:
            req = json.loads(line)
        except ValueError:
            continue
        res = handle(req)
        if req.get("id") is None:
            continue   # Benachrichtigung: keine Antwort
        if res is None:
            # Unbekannte Methode (resources/list, prompts/list …): Fehler zurück, sonst wartet der Client ewig
            out = {"jsonrpc": "2.0", "id": req["id"],
                   "error": {"code": -32601, "message": "Methode nicht unterstützt: %s" % req.get("method")}}
        else:
            out = {"jsonrpc": "2.0", "id": req["id"], "result": res}
        print(json.dumps(out, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
