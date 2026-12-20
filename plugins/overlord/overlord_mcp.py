#!/usr/bin/env python3
"""overlord_mcp.py — MCP-Server (stdio): clau-Systeme auf anderen Rechnern per SSH steuern.
Dünner Aufsatz auf overlord.py (Rechnerliste, Schlüssel, SSH, Gegenstelle).
Werkzeuge: rechner_liste, rechner_status, sitzungen, panel, verlauf, beenden_pid, starten, senden, lesen, stoppen, aktualisieren,
plugin_liste, plugin_schalten, plugin_aktualisieren, plugin_installieren (Plugins der Gegenstelle).
Kaskade: name darf "mitte/ziel" sein (Overlord über Overlord, bis 4 Stufen, gleiche feste Befehlsliste).
Mehrere Rechner parallel abfragen (Zeitlimit je Rechner). Zerstörende Aktionen (stoppen,
aktualisieren) meldet das Tool, die Bestätigung des Menschen erfolgt in der Overlord-Sitzung."""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import overlord  # noqa: E402

STR = {"type": "string"}
INT = {"type": "integer"}
TOOLS = [
    ("rechner_liste", "Alle konfigurierten Rechner (Name, SSH-Ziel, Beschreibung).", {}, []),
    ("rechner_suchen", "Leuchtfeuer im lokalen Netz suchen (Rechner, die gerade zur Kopplung freigegeben sind): name, ip, os, fp. Danach rechner_koppeln.",
     {}, []),
    ("rechner_koppeln", "Rechner koppeln (Schlüsseltausch über den zeitweiligen Login). passwort kommt VOM MENSCHEN (steht am Zielrechner) – nie raten oder wiederverwenden. fp = Fingerabdruck aus rechner_suchen bzw. von der Anzeige am Ziel; ohne fp wird nicht gekoppelt.",
     {"ip": STR, "passwort": STR, "name": STR, "fp": STR}, ["ip", "passwort", "name", "fp"]),
    ("rechner_unter", "Rechner, die unter einem Rechner hängen (wenn dort auch ein Overlord läuft). Kaskade: danach jedes Werkzeug mit name='mitte/ziel' (bis 4 Stufen) benutzen.",
     {"name": STR}, ["name"]),
    ("rechner_status", "Status eines Rechners (clau-Version, Revision, tmux, Sessions). Ohne name: alle parallel (Zeitlimit je Rechner).",
     {"name": STR}, []),
    ("sitzungen", "NUR die clau-tmux-Sitzungen eines Rechners (Name + Ordner). Zeigt KEINE Läufe ohne tmux (Terminal, Windows, Headless) – dafür 'panel' nehmen; 0 hier heißt nicht 'nichts läuft'.", {"name": STR}, ["name"]),
    ("panel", "Alles, was 'clau --panel' auf dem Rechner zeigt, nur lesend: clau-Sitzungen, Läufe OHNE tmux (Terminal/Headless, mit Modell und Ordner) und Systemlast. Zuerst dieses Werkzeug nehmen, wenn gefragt wird, was auf einem Rechner läuft.", {"name": STR}, []),
    ("verlauf", "Letzte Nachrichten einer clau-Sitzung OHNE tmux (Terminal/Headless) lesen; pid aus 'panel' (ohne_tmux). Nur lesend.",
     {"name": STR, "pid": INT, "zeilen": INT}, ["name", "pid"]),
    ("verlaeufe", "Gespeicherte Claude-Code-Sitzungen eines Rechners je Projekt (jüngste zuerst; sagt, wie viele weggelassen sind). Nur lesend.",
     {"name": STR, "anzahl": INT}, ["name"]),
    ("presets", "Subagenten-Presets eines Rechners (Name, Harness, Modell, Effort). Nur lesend.", {"name": STR}, ["name"]),
    ("preset_anlegen", "Subagenten-Preset auf einem Rechner anlegen (auch name='mitte/ziel'). Das Modell wird live gegen QuiteQue geprüft: "
     "unbekannte oder ausgefallene Modelle werden mit Begründung abgelehnt (erzwingen=true trägt sie trotzdem ein). effort: low|medium|high|max "
     "(xhigh gilt als max). werkzeuge = Whitelist der Built-in-Werkzeuge, z. B. Read,Write,Edit,Glob,Grep. Mit sandbox=true läuft der Subagent in der Sandbox; "
     "sandbox_mem (z. B. 2G), sandbox_cpu (z. B. 100%), sandbox_zeit (Sekunden), max_turns begrenzen ihn. 'starten' mit preset nimmt alles daraus.",
     {"name": STR, "preset": STR, "harness": {"type": "string", "enum": ["claude", "pi"]}, "modell": STR,
      "effort": {"type": "string", "enum": ["low", "medium", "high", "max", "xhigh"]}, "werkzeuge": STR, "sandbox": {"type": "boolean"},
      "sandbox_mem": STR, "sandbox_cpu": STR, "sandbox_zeit": INT, "max_turns": INT, "budget_usd": {"type": "number"}, "budget_tokens": INT, "screenshot": {"type": "boolean"}, "screenshot_max": INT, "beschreibung": STR, "erzwingen": {"type": "boolean"}},
     ["name", "preset", "modell"]),
    ("preset_aendern", "Felder eines Presets ändern (nur die übergebenen; Felder wie bei preset_anlegen). ZERSTÖREND (überschreibt) – vorher vom Menschen "
     "bestätigen lassen und dann bestaetigt=true setzen; ohne wird abgelehnt. Ein neues Modell wird wieder live geprüft.",
     {"name": STR, "preset": STR, "harness": {"type": "string", "enum": ["claude", "pi"]}, "modell": STR,
      "effort": {"type": "string", "enum": ["low", "medium", "high", "max", "xhigh"]}, "werkzeuge": STR, "sandbox": {"type": "boolean"},
      "sandbox_mem": STR, "sandbox_cpu": STR, "sandbox_zeit": INT, "max_turns": INT, "budget_usd": {"type": "number"}, "budget_tokens": INT, "screenshot": {"type": "boolean"}, "screenshot_max": INT, "beschreibung": STR, "erzwingen": {"type": "boolean"},
      "bestaetigt": {"type": "boolean", "description": "true NUR nach ausdrücklicher Bestätigung des Menschen"}},
     ["name", "preset", "bestaetigt"]),
    ("preset_loeschen", "Preset löschen. ZERSTÖREND – vorher vom Menschen bestätigen lassen, dann bestaetigt=true.",
     {"name": STR, "preset": STR, "bestaetigt": {"type": "boolean", "description": "true NUR nach ausdrücklicher Bestätigung des Menschen"}},
     ["name", "preset", "bestaetigt"]),
    ("spawn_ergebnis", "Auswertung einer Spawn-Sitzung als JSON (wie clau --spawn-result --json --wait): Status, Tokens (input, Cache, Reasoning, output), "
     "Toolaufrufe, Fehler, Dauer, Kosten, Bild-Zahlen, angefordertes/antwortendes Modell, Ergebnisdateien. wait_sek wartet bis zum Ende "
     "(höchstens 3000), statt dass der Master pollt oder das Sitzungsprotokoll liest.",
     {"name": STR, "sitzung": STR, "wait_sek": INT}, ["name", "sitzung"]),
    ("endpunkte", "Endpunkte/Anbieter eines Rechners und ob sie eingerichtet sind (nie Schlüssel). Nur lesend.", {"name": STR}, ["name"]),
    ("beenden_pid", "Einen clau-Lauf OHNE tmux beenden (nur PIDs aus 'panel'; SIGTERM, hart=true erzwingt). ZERSTÖREND — vorher vom Menschen bestätigen; ungespeicherte Arbeit der Sitzung kann verloren gehen.",
     {"name": STR, "pid": INT, "hart": STR}, ["name", "pid"]),
    ("starten", "Neuen clau-Auftrag auf einem Rechner starten (tmux-Subagent). Gibt Session-ID zurück.",
     {"name": STR, "auftrag": STR, "modell": STR, "effort": {"type": "string", "enum": ["low", "medium", "high", "max", "xhigh"]},
      "ordner": STR, "preset": STR, "sandbox": {"type": "boolean", "description": "in der Sandbox starten (eigener Benutzer, nur ordner beschreibbar, Netz nur QuiteQue)"},
      "werkzeuge": {"type": "string", "description": "nur diese Built-in-Werkzeuge, z. B. Read,Write,Edit,Glob,Grep"},
      "max_turns": INT, "sandbox_mem": STR, "sandbox_cpu": STR, "sandbox_zeit": INT, "sitzungsname": {"type": "string", "description": "Name der neuen Sitzung (sonst Ordnername)"}},
     ["name", "auftrag"]),
    ("senden", "Text an eine laufende Sitzung auf einem Rechner senden.",
     {"name": STR, "sitzung": STR, "text": STR}, ["name", "sitzung", "text"]),
    ("lesen", "Letzte Zeilen einer Sitzung auf einem Rechner lesen.",
     {"name": STR, "sitzung": STR, "zeilen": INT}, ["name", "sitzung"]),
    ("stoppen", "Sitzung auf einem Rechner beenden (ZERSTÖREND — vorher vom Menschen bestätigen).",
     {"name": STR, "sitzung": STR}, ["name", "sitzung"]),
    ("aktualisieren", "clau auf einem Rechner aktualisieren (git pull, ZERSTÖREND — vorher bestätigen).",
     {"name": STR}, ["name"]),
    ("plugin_liste", "Plugins auf einem Rechner: name, titel, ort (eingebaut/benutzer), an (true/false), quelle+commit bei Git-Plugins; dazu 'katalog' = Kurznamen, die plugin_installieren kennt. Erst das aufrufen, dann schalten.",
     {"name": STR}, ["name"]),
    ("plugin_schalten", "Plugin auf einem Rechner dauerhaft an- oder ausschalten (an=true/false). Gilt für neu gestartete clau-Sitzungen dort. Zum Prüfen danach plugin_liste.",
     {"name": STR, "plugin": STR, "an": {"type": "boolean"}}, ["name", "plugin", "an"]),
    ("plugin_aktualisieren", "Git-Plugins auf einem Rechner aktualisieren (git pull --ff-only mit Vertragsprüfung; bei Fehler wird zurückgesetzt). Ohne plugin: alle. ÄNDERT Code dort – vorher vom Menschen bestätigen lassen.",
     {"name": STR, "plugin": STR}, ["name"]),
    ("plugin_installieren", "Plugin aus dem festen Katalog (Kurzname, siehe plugin_liste → katalog) auf einem Rechner installieren. Keine freien URLs. INSTALLIERT Code dort – vorher vom Menschen bestätigen lassen.",
     {"name": STR, "plugin": STR}, ["name", "plugin"]),
]

if os.environ.get("CLAU_LEUCHTFEUER_ALT") != "1":     # erste Fassung (Leuchtfeuer/Einmal-Passwort) vorerst aus
    TOOLS = [t for t in TOOLS if t[0] not in ("rechner_suchen", "rechner_koppeln")]

ZEITLIMITE = {"status": 10, "sessions": 10, "panel": 25, "verlauf": 20, "verlaeufe": 20, "presets": 15, "endpunkte": 25, "beenden": 15, "spawn": 150, "preset_anlegen": 60, "preset_aendern": 60, "preset_loeschen": 30, "spawn_ergebnis": 40, "send": 20, "lesen": 15, "stop": 30, "update": 150,
             "rechner": 15, "weiter": 30, "plugins": 20, "plugin_schalten": 20, "plugin_update": 200, "plugin_installieren": 320}


def _ein(name, befehl, args, timeout=None):
    ok, obj = overlord.run_remote(name, befehl, args, timeout=timeout or ZEITLIMITE.get(befehl, 20))
    return json.dumps(obj, ensure_ascii=False, indent=1), (not ok) or (not obj.get("ok", True))


def run(name, a):
    if name == "rechner_liste":
        d = overlord.load()
        return json.dumps(d, ensure_ascii=False, indent=1), False
    if name == "rechner_suchen":
        import kopplung
        return json.dumps(kopplung.suchen(5.0), ensure_ascii=False, indent=1), False
    if name == "rechner_koppeln":
        import kopplung
        import io
        import contextlib
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            rc = kopplung.koppeln(a["ip"], a["passwort"], a["name"], erwartet_fp=a.get("fp", ""), ja=False)
        return (out.getvalue() + err.getvalue()).replace(a["passwort"], "***").strip(), rc != 0
    if name == "rechner_unter":
        return _ein(a["name"], "rechner", {})
    if name == "rechner_status":
        if a.get("name"):
            return _ein(a["name"], "status", {})
        res = overlord.status_parallel(list(overlord.load()), timeout=8)
        return json.dumps({n: o for n, o in res.items()}, ensure_ascii=False, indent=1), False
    if name == "sitzungen":
        return _ein(a["name"], "sessions", {})
    if name == "panel":
        if a.get("name"):
            return _ein(a["name"], "panel", {})
        return json.dumps(overlord.panel_parallel(timeout=20), ensure_ascii=False, indent=1), False
    if name == "starten":
        args = {k: a[k] for k in ("auftrag", "modell", "effort", "ordner", "preset", "sandbox", "werkzeuge", "max_turns",
                                  "sandbox_mem", "sandbox_cpu", "sandbox_zeit", "budget_usd", "budget_tokens", "screenshot", "screenshot_max") if a.get(k)}
        if a.get("sitzungsname"):
            args["name"] = a["sitzungsname"]       # "name" ist hier der Rechner; der Sitzungsname hat ein eigenes Feld
        return _ein(a["name"], "spawn", args)
    if name in ("preset_anlegen", "preset_aendern", "preset_loeschen"):
        args = {k: v for k, v in a.items() if k not in ("name", "preset") and v not in (None, "")}
        args["name"] = a["preset"]                 # auf dem Zielrechner heißt das Preset "name"
        return _ein(a["name"], name, args)
    if name == "spawn_ergebnis":
        w = int(a.get("wait_sek") or 0)
        return _ein(a["name"], "spawn_ergebnis", {"sitzung": a["sitzung"], "wait_sek": w}, timeout=ZEITLIMITE["spawn_ergebnis"] + w)
    if name == "senden":
        return _ein(a["name"], "send", {"sitzung": a["sitzung"], "text": a["text"]})
    if name == "lesen":
        return _ein(a["name"], "lesen", {"sitzung": a["sitzung"], "zeilen": int(a.get("zeilen") or 50)})
    if name == "verlauf":
        return _ein(a["name"], "verlauf", {"pid": int(a["pid"]), "zeilen": int(a.get("zeilen") or 12)})
    if name == "verlaeufe":
        return _ein(a["name"], "verlaeufe", {"anzahl": int(a.get("anzahl") or 30)})
    if name == "presets":
        return _ein(a["name"], "presets", {})
    if name == "endpunkte":
        return _ein(a["name"], "endpunkte", {})
    if name == "beenden_pid":
        return _ein(a["name"], "beenden", {"pid": int(a["pid"]), "hart": a.get("hart") or ""})
    if name == "stoppen":
        return _ein(a["name"], "stop", {"sitzung": a["sitzung"]})
    if name == "aktualisieren":
        return _ein(a["name"], "update", {})
    if name == "plugin_liste":
        return _ein(a["name"], "plugins", {})
    if name == "plugin_schalten":
        return _ein(a["name"], "plugin_schalten", {"plugin": a["plugin"], "an": a["an"]})
    if name == "plugin_aktualisieren":
        return _ein(a["name"], "plugin_update", {"plugin": a["plugin"]} if a.get("plugin") else {})
    if name == "plugin_installieren":
        return _ein(a["name"], "plugin_installieren", {"plugin": a["plugin"]})
    return f"Unbekanntes Werkzeug: {name}", True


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
                  "capabilities": {"tools": {}}, "serverInfo": {"name": "overlord", "version": "1.0"}})
    elif m == "tools/list":
        reply(i, {"tools": [{"name": n, "description": d, "inputSchema": {"type": "object", "properties": p, "required": req}}
                            for n, d, p, req in TOOLS]})
    elif m == "tools/call":
        try:
            txt, bad = run(r["params"]["name"], r["params"].get("arguments") or {})
        except Exception as e:
            txt, bad = f"Fehler: {e!r}", True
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
