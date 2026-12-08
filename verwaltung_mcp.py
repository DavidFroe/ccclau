#!/usr/bin/env python3
"""MCP-Server „clau-verwaltung“: ccclau aus dem Telegram-Bot steuern – nur für Admins.

Die Sperre sitzt im Bot (front_start.werkzeug_rechte): Werkzeuge mcp_clau-verwaltung_* laufen nur,
wenn der Absender als Admin eingetragen ist. Dieser Server selbst kennt den Absender nicht.
Umgebung: CLAU_BOT_NAME = Name der Bot-Instanz (setzt front_instanz.aktualisieren).
"""
import json
import os
import subprocess
import sys

REPO = os.path.dirname(os.path.abspath(__file__))
BOT = os.environ.get("CLAU_BOT_NAME", "")
ANLEITUNG = os.path.join(REPO, "personas", "_admin_anleitung.md")

TOOLS = [
    {"name": "nutzer_liste", "description": "Freigeschaltete Telegram-Nutzer dieses Bots mit Rolle (admin/nutzer).",
     "inputSchema": {"type": "object", "properties": {}}},
    {"name": "rolle_setzen", "description": "Rolle einer User-ID setzen: admin (ccclau voll steuern) oder nutzer "
     "(Plugins + Chat). Es bleibt immer mindestens ein Admin.",
     "inputSchema": {"type": "object", "properties": {"id": {"type": "string"},
                     "rolle": {"type": "string", "enum": ["admin", "nutzer"]}}, "required": ["id", "rolle"]}},
    {"name": "nutzer_freischalten", "description": "User-ID freischalten (als Nutzer).",
     "inputSchema": {"type": "object", "properties": {"id": {"type": "string"}, "name": {"type": "string"}},
                     "required": ["id"]}},
    {"name": "nutzer_entfernen", "description": "Freischaltung einer User-ID entfernen.",
     "inputSchema": {"type": "object", "properties": {"id": {"type": "string"}}, "required": ["id"]}},
    {"name": "plugins_liste", "description": "Installierte ccclau-Plugins mit Zustand (an/aus).",
     "inputSchema": {"type": "object", "properties": {}}},
    {"name": "plugin_schalten", "description": "Plugin dauerhaft ein- oder ausschalten. Wirkt nach bot_neustarten.",
     "inputSchema": {"type": "object", "properties": {"name": {"type": "string"}, "an": {"type": "boolean"}},
                     "required": ["name", "an"]}},
    {"name": "plugin_installieren", "description": "Plugin aus Git-URL oder Pfad installieren. Wirkt nach bot_neustarten.",
     "inputSchema": {"type": "object", "properties": {"quelle": {"type": "string"}, "name": {"type": "string"}},
                     "required": ["quelle"]}},
    {"name": "plugin_aktualisieren", "description": "Ein Plugin (oder alle, ohne Namen) per git aktualisieren.",
     "inputSchema": {"type": "object", "properties": {"name": {"type": "string"}}}},
    {"name": "ccclau_aktualisieren", "description": "ccclau selbst per git pull aktualisieren. Wirkt nach bot_neustarten.",
     "inputSchema": {"type": "object", "properties": {}}},
    {"name": "bot_neustarten", "description": "Diesen Bot in ein paar Sekunden neu starten (übernimmt Plugins/Updates). "
     "Vorher dem Nutzer sagen, dass der Bot kurz weg ist.",
     "inputSchema": {"type": "object", "properties": {}}},
    {"name": "modelle_je_rolle", "description": "Welches Modell/Harness dieser Rechner nimmt für agent (Hauptsitzung), "
     "subagent (Arbeiter + Plugin-Sitzungen) und nanobot (diesen Telegram-Bot).",
     "inputSchema": {"type": "object", "properties": {}}},
    {"name": "modell_fuer_rolle_setzen", "description": "Modell/Harness/Denktiefe für eine Rolle setzen. agent: modell, harness "
     "(claude|nano|opencode|atomic|pi), effort; subagent: modell, effort; nanobot: modell, bilder (ja = Modell versteht Bilder; wirkt nach bot_neustarten). "
     "Leerer Wert = Standard. Modelle z. B. sonnet, opus, haiku, owl:<ID>. Kostenpflichtige Modelle nur nach Rückfrage.",
     "inputSchema": {"type": "object", "properties": {
         "rolle": {"type": "string", "enum": ["agent", "subagent", "nanobot"]},
         "modell": {"type": "string"}, "harness": {"type": "string"}, "effort": {"type": "string"},
         "bilder": {"type": "string", "enum": ["ja", "nein"]}},
         "required": ["rolle"]}},
    {"name": "presets_liste", "description": "Subagenten-Presets (erlaubte Paare aus Harness und Modell, z. B. pi + owl:279).",
     "inputSchema": {"type": "object", "properties": {}}},
    {"name": "preset_setzen", "description": "Subagenten-Preset anlegen oder ändern. harness: pi oder claude; modell z. B. owl:279; "
     "effort: low|medium|high|max (nur claude). Kostenpflichtige Modelle nur nach Rückfrage.",
     "inputSchema": {"type": "object", "properties": {"name": {"type": "string"}, "harness": {"type": "string", "enum": ["pi", "claude"]},
                     "modell": {"type": "string"}, "effort": {"type": "string"}, "info": {"type": "string"}},
                     "required": ["name"]}},
    {"name": "preset_entfernen", "description": "Subagenten-Preset löschen.",
     "inputSchema": {"type": "object", "properties": {"name": {"type": "string"}}, "required": ["name"]}},
    {"name": "plugin_presets_setzen", "description": "Welche Presets die Sitzungen eines Plugins als Subagenten nutzen dürfen "
     "(Namen mit Komma, leer = keine). Das erste ist der Standard. Wirkt bei der nächsten Plugin-Sitzung.",
     "inputSchema": {"type": "object", "properties": {"plugin": {"type": "string"}, "presets": {"type": "string"}},
                     "required": ["plugin", "presets"]}},
    {"name": "admin_anleitung", "description": "Anleitung für Admin-Aufgaben (Verwaltung, Software, Sitzungen). "
     "Vor Verwaltungsarbeiten einmal lesen.",
     "inputSchema": {"type": "object", "properties": {}}},
]


def lauf(*argv, zeit=300):
    try:
        r = subprocess.run(list(argv), capture_output=True, text=True, timeout=zeit, stdin=subprocess.DEVNULL,
                           env=dict(os.environ, CLAU_JA="1"))
    except subprocess.TimeoutExpired:
        return "Zeitüberschreitung nach %d s" % zeit, True
    except OSError as e:
        return str(e), True
    txt = (r.stdout + ("\n" + r.stderr if r.stderr.strip() else "")).strip()
    return txt[-6000:] or ("ok" if r.returncode == 0 else "Fehler %d" % r.returncode), r.returncode != 0


def py(skript, *a, zeit=300):
    return lauf(sys.executable, os.path.join(REPO, skript), *a, zeit=zeit)


def werkzeug(name, a):
    q = "bot:" + BOT
    if name in ("nutzer_liste", "rolle_setzen", "nutzer_freischalten", "nutzer_entfernen", "bot_neustarten") and not BOT:
        return "CLAU_BOT_NAME fehlt – Verwaltungsdienst nicht richtig eingetragen.", True
    if name == "nutzer_liste":
        namen, bad = py("tg_nutzer.py", "liste", q)
        if bad:
            return namen, bad
        rollen, bad = py("tg_nutzer.py", "rollen", q)
        r = dict(z.split("\t", 1) for z in rollen.splitlines() if "\t" in z)
        zeilen = []
        for z in namen.splitlines():
            i, _, n = z.partition("\t")
            zeilen.append("%s  %s  %s" % (i, n or "(ohne Namen)", r.get(i, "nutzer")))
        return "\n".join(zeilen) or "(niemand)", False
    if name == "rolle_setzen":
        return py("tg_nutzer.py", "rolle", q, str(a["id"]), a["rolle"])
    if name == "nutzer_freischalten":
        return py("tg_nutzer.py", "hinzufuegen", q, str(a["id"]), *([a["name"]] if a.get("name") else []))
    if name == "nutzer_entfernen":
        return py("tg_nutzer.py", "entfernen", q, str(a["id"]))
    if name == "plugins_liste":
        txt, bad = py("plugins.py", "list")
        if bad:
            return txt, bad
        aus = []
        for z in txt.splitlines():
            n = z.split("\t")[0]
            an, _ = py("plugins.py", "aktiv", n)
            aus.append("%s: %s" % (n, "an" if an.strip() == "1" else "aus"))
        return "\n".join(aus) or "(keine Plugins)", False
    if name == "plugin_schalten":
        return py("plugins.py", "setze-aktiv", a["name"], "1" if a.get("an") else "0")
    if name == "plugin_installieren":
        return py("plugins.py", "add", a["quelle"], *([a["name"]] if a.get("name") else []), "--yes", zeit=600)
    if name == "plugin_aktualisieren":
        return py("plugins.py", "update", *([a["name"]] if a.get("name") else []), zeit=600)
    if name == "ccclau_aktualisieren":
        return lauf("git", "-C", REPO, "pull", "--ff-only", zeit=120)
    if name == "bot_neustarten":
        fi = os.path.join(REPO, "front_instanz.py")
        befehl = "sleep 3; %s %s stoppen %s; %s %s starten %s" % ((sys.executable, fi, BOT) * 2)
        subprocess.Popen(["bash", "-c", befehl], start_new_session=True, stdin=subprocess.DEVNULL,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return "Neustart in ca. 3 s ausgelöst – der Bot ist gleich kurz weg und meldet sich wieder.", False
    if name == "modelle_je_rolle":
        return py("rollen.py", "zeigen")
    if name == "modell_fuer_rolle_setzen":
        paare = ["%s=%s" % (k, a[k]) for k in ("modell", "harness", "effort", "bilder") if k in a]
        if not paare:
            return "Nichts zu setzen – modell, harness oder effort angeben.", True
        return py("rollen.py", "setze", a["rolle"], *paare)
    if name == "presets_liste":
        return py("rollen.py", "presets")
    if name == "preset_setzen":
        paare = ["%s=%s" % (k, a[k]) for k in ("harness", "modell", "effort", "info") if k in a]
        return py("rollen.py", "preset", str(a["name"]), *paare)
    if name == "preset_entfernen":
        return py("rollen.py", "preset-weg", str(a["name"]))
    if name == "plugin_presets_setzen":
        return py("rollen.py", "plugin-presets", str(a["plugin"]), str(a.get("presets") or ""))
    if name == "admin_anleitung":
        try:
            with open(ANLEITUNG, encoding="utf-8") as f:
                return f.read(), False
        except OSError as e:
            return str(e), True
    return "unbekannt: " + name, True


def reply(i, res=None, err=None):
    out = {"jsonrpc": "2.0", "id": i}
    out.update({"error": err} if err else {"result": res})
    sys.stdout.write(json.dumps(out, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def main():
    for line in sys.stdin:
        try:
            r = json.loads(line)
        except ValueError:
            continue
        m, i = r.get("method"), r.get("id")
        if i is None:
            continue
        if m == "initialize":
            reply(i, {"protocolVersion": (r.get("params") or {}).get("protocolVersion") or "2024-11-05",
                      "capabilities": {"tools": {}}, "serverInfo": {"name": "clau-verwaltung", "version": "1"}})
        elif m == "tools/list":
            reply(i, {"tools": TOOLS})
        elif m == "tools/call":
            p = r.get("params") or {}
            try:
                txt, bad = werkzeug(p.get("name"), p.get("arguments") or {})
            except (KeyError, TypeError) as e:
                txt, bad = "Parameter fehlt: %s" % e, True
            reply(i, {"content": [{"type": "text", "text": txt}], "isError": bad})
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
