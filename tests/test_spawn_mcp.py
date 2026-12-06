#!/usr/bin/env python3
"""MCP spawn: Vorlagen-Katalog (agenten_liste, vorlage_anlegen) — rein Python, ohne tmux."""
import json, os, subprocess, sys, tempfile, shutil

HIER = os.path.dirname(os.path.abspath(__file__))
MCP = os.path.join(os.path.dirname(HIER), "clau_spawn_mcp.py")
fehler = []

def pruefe(name, ok, info=""):
    print(("ok   " if ok else "FEHLER ") + name + ((" – " + info) if (info and not ok) else ""))
    if not ok:
        fehler.append(name)

def aufruf(proj, name, args):
    req = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": name, "arguments": args}}
    p = subprocess.run([sys.executable, MCP], input=json.dumps(req) + "\n",
                       capture_output=True, text=True, timeout=30,
                       env=dict(os.environ, CLAU_SPAWN_DIR=proj))
    for l in p.stdout.splitlines():
        try:
            d = json.loads(l)
        except ValueError:
            continue
        if d.get("id") == 1 and "result" in d:
            return d["result"]["content"][0]["text"], d["result"].get("isError", False)
    return p.stdout + p.stderr, True

T = tempfile.mkdtemp(prefix="spmc")
proj = os.path.join(T, "proj")
os.makedirs(os.path.join(proj, "subagenten"))
os.makedirs(os.path.join(proj, "tracker", "auftraege"))
# Vorlage MIT Kopfzeile
open(os.path.join(proj, "subagenten", "subagent_neu.md"), "w").write(
    "---\nmodell: owl:141\neffort: low\nrechte: lesen\nbeschreibung: Testagent.\n---\n"
    "# Subagent: Neu\n\n## Ziel\nEtwas testen. Weiterer Text hier.\n")
# Vorlage OHNE Kopfzeile
open(os.path.join(proj, "subagenten", "subagent_plain.md"), "w").write(
    "# Subagent: Plain\n\n## Ziel\nEinfach ohne Kopfzeile. Mehr.\n")
# Team-Vorlage
os.makedirs(os.path.join(proj, "team", "agents"))
open(os.path.join(proj, "team", "agents", "planer.md"), "w").write(
    "# Subagent: Planer\n\n## Ziel\nPlanen. Ende.\n")
# Auftragsdatei
open(os.path.join(proj, "tracker", "auftraege", "neu-2026-12-06.md"), "w").write("# a\n")

try:
    txt, bad = aufruf(proj, "agenten_liste", {})
    pruefe("agenten_liste läuft", not bad, txt)
    data = json.loads(txt)
    names = {a["name"]: a for a in data}
    pruefe("findet subagenten/Vorlage", "neu" in names, str(names))
    pruefe("findet team/agents", "planer" in names and names["planer"]["herkunft"] == "team/agents", str(names.get("planer")))
    n = names.get("neu", {})
    pruefe("Titel (erste Überschrift)", n.get("titel") == "Subagent: Neu", str(n.get("titel")))
    pruefe("Kurzbeschreibung (erster Satz)", n.get("kurz") == "Etwas testen.", str(n.get("kurz")))
    pruefe("Standardwerte aus Kopfzeile", n.get("standards", {}).get("modell") == "owl:141"
           and n.get("standards", {}).get("rechte") == "lesen", str(n.get("standards")))
    pruefe("Auftrag erkannt", n.get("auftrag") == "neu-2026-12-06.md", str(n.get("auftrag")))
    pl = names.get("plain", {})
    pruefe("Vorlage ohne Kopfzeile: keine Standards", pl.get("standards") == {}, str(pl.get("standards")))
    pruefe("Vorlage ohne Kopfzeile: Titel", pl.get("titel") == "Subagent: Plain", str(pl.get("titel")))

    # vorlage_anlegen: neu
    txt, bad = aufruf(proj, "vorlage_anlegen", {"name": "frisch", "ziel": "Ziel X", "regeln": "R", "pruefung": "P", "abgabe": "A"})
    pruefe("vorlage_anlegen neu", not bad and os.path.exists(os.path.join(proj, "subagenten", "subagent_frisch.md")), txt)
    c = open(os.path.join(proj, "subagenten", "subagent_frisch.md")).read() if os.path.exists(os.path.join(proj, "subagenten", "subagent_frisch.md")) else ""
    pruefe("vorlage_anlegen Gerüst (Ziel/Regeln/Prüfung/Abgabe)",
           all(x in c for x in ("## Ziel", "Ziel X", "## Regeln", "## Prüfung", "## Abgabe")), c)
    # vorlage_anlegen: vorhanden (ohne Bestätigung → Fehler)
    txt, bad = aufruf(proj, "vorlage_anlegen", {"name": "frisch", "ziel": "Y"})
    pruefe("vorlage_anlegen vorhanden blockiert", bad, txt)
    # vorlage_anlegen: ungültiger Name
    txt, bad = aufruf(proj, "vorlage_anlegen", {"name": "Bad-Name", "ziel": "Z"})
    pruefe("vorlage_anlegen ungültiger Name", bad and not os.path.exists(os.path.join(proj, "subagenten", "subagent_Bad-Name.md")), txt)
finally:
    shutil.rmtree(T, ignore_errors=True)

print("\n%d Fehler" % len(fehler) if fehler else "\nalle ok")
sys.exit(1 if fehler else 0)
