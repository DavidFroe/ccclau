#!/usr/bin/env python3
"""Rollen-Ebenen: Umgebung (Sitzung/Ordner) geht vor der globalen rollen.json."""
import json, os, subprocess, sys, tempfile
HIER = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HIER)

def lauf(env_extra, *args):
    with tempfile.TemporaryDirectory() as t:
        env = dict(os.environ, XDG_CONFIG_HOME=t, HOME=t)
        for k in [k for k in env if k.startswith("CLAU_ROLLE_")]: del env[k]
        os.makedirs(os.path.join(t, "clau"))
        json.dump({"subagent": {"modell": "owl:141", "effort": "low"}}, open(os.path.join(t, "clau", "rollen.json"), "w"))
        env.update(env_extra)
        return subprocess.run(args, env=env, capture_output=True, text=True, cwd=HIER).stdout.strip()

def _env_mit_anbieter(t):
    """Testumgebung mit QuiteQue-Adresse und einem Anbieter (Vorschläge brauchen echte Modelle)."""
    pf = os.path.join(t, "providers.json")
    json.dump({"anbieter": {"qwenplan": {"key": "sk-test", "models": [
        {"model": "qwen3.8-flash", "ctx": 1000000}, {"model": "qwen3.8-max", "ctx": 1000000}]}}}, open(pf, "w"))
    return dict(os.environ, XDG_CONFIG_HOME=t, HOME=t, CLAU_PROVIDERS_FILE=pf,
                OWL_BASE_URL="http://10.0.0.1:7077", CLAU_OFFLINE_MODELLE="1")

fehler = 0
def pruefe(name, ist, soll):
    global fehler
    if ist != soll:
        fehler += 1; print("FEHLER", name, repr(ist), "!=", repr(soll))

pruefe("global", lauf({}, "python3", "rollen.py", "wert", "subagent", "modell"), "owl:141")
pruefe("umgebung", lauf({"CLAU_ROLLE_SUBAGENT_MODELL": "sonnet"}, "python3", "rollen.py", "wert", "subagent", "modell"), "sonnet")
pruefe("effort bleibt global", lauf({"CLAU_ROLLE_SUBAGENT_MODELL": "sonnet"}, "python3", "rollen.py", "wert", "subagent", "effort"), "low")
sh = 'CLAU_DIR=%s; source <(sed -n "/^_rolle() {/,/^}/p" %s/clau.sh); _rolle subagent modell' % (HIER, HIER)
pruefe("shell global", lauf({}, "bash", "-c", sh), "owl:141")
pruefe("shell sitzung", lauf({"CLAU_ROLLE_SUBAGENT_MODELL": "owl:45"}, "bash", "-c", sh), "owl:45")
# Hauptmenü s und Sitzungsmenü u sind vorhanden
clau = open(os.path.join(HIER, "clau.sh"), encoding="utf-8").read()
pruefe("menue s", "s|S) _subagenten_menu" in clau, True)
pruefe("menue u", "u|U)" in clau and "_session_sub_label" in clau, True)
pruefe("session var", "CLAU_ROLLE_SUBAGENT_MODELL CLAU_ROLLE_SUBAGENT_EFFORT)" in clau, True)
import tempfile
with tempfile.TemporaryDirectory() as t:
    env = _env_mit_anbieter(t)
    a = subprocess.run(["python3", "rollen.py", "preset-vorschlaege"], env=env, capture_output=True, text=True, cwd=HIER).stdout
    b = subprocess.run(["python3", "rollen.py", "preset", "cc-141", "modell=owl:45"], env=env, capture_output=True, text=True, cwd=HIER)
    c2 = subprocess.run(["python3", "rollen.py", "preset-vorschlaege"], env=env, capture_output=True, text=True, cwd=HIER).stdout
    pruefe("vorschlag neu", "neu angelegt: pi-auto, pi-flash, pi-max, cc-141, cc-sonnet, cc-haiku" in a, True)
    pruefe("vorschlag ueberschreibt nicht", "owl:45" in c2 and "nichts" in c2, True)
with tempfile.TemporaryDirectory() as t:
    env = _env_mit_anbieter(t)
    leer = subprocess.run(["python3", "rollen.py", "presets-json"], env=env, capture_output=True, text=True, cwd=HIER).stdout.strip()
    subprocess.run(["python3", "rollen.py", "preset-vorschlaege"], env=env, capture_output=True, text=True, cwd=HIER)
    voll = json.loads(subprocess.run(["python3", "rollen.py", "presets-json"], env=env, capture_output=True, text=True, cwd=HIER).stdout)
    pruefe("presets-json leer", leer, "{}")
    pruefe("preset prompt", bool(voll.get("cc-141", {}).get("prompt")), True)
    pruefe("presets-json cc-141", voll.get("cc-141", {}).get("effort"), "low")
    pruefe("spawn-mcp bekommt Presets", "CLAU_SPAWN_PRESETS_JSON" in clau and "presets-json" in clau, True)
# Spawn-MCP: mit Presets ist preset Pflicht, ohne bleibt es frei
def mcp_starten_schema(presets_json):
    env = dict(os.environ)
    env.pop("CLAU_SPAWN_PRESETS_JSON", None)
    if presets_json:
        env["CLAU_SPAWN_PRESETS_JSON"] = presets_json
    anf = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/list"}) + "\n"
    out = subprocess.run(["python3", "clau_spawn_mcp.py"], input=anf, env=env, capture_output=True, text=True, cwd=HIER, timeout=30).stdout
    for z in out.splitlines():
        try: d = json.loads(z)
        except ValueError: continue
        for w in (d.get("result") or {}).get("tools", []):
            if w["name"] == "starten": return w["inputSchema"]
pruefe("mcp mit presets: Pflicht", mcp_starten_schema('{"cc-141": {"modell": "owl:141", "prompt": "x"}}').get("required"), ["preset"])
pruefe("mcp ohne presets: frei", mcp_starten_schema("").get("required"), [])
with tempfile.TemporaryDirectory() as t:
    env = _env_mit_anbieter(t)
    subprocess.run(["python3", "rollen.py", "preset", "pi-auto", "harness=pi", "modell=owl:qp-qwen3.8-flash"], env=env, capture_output=True, text=True, cwd=HIER)
    subprocess.run(["python3", "rollen.py", "preset", "cc-141", "harness=claude", "modell=owl:45"], env=env, capture_output=True, text=True, cwd=HIER)
    subprocess.run(["python3", "rollen.py", "preset-vorschlaege"], env=env, capture_output=True, text=True, cwd=HIER)
    pj = json.loads(subprocess.run(["python3", "rollen.py", "presets-json"], env=env, capture_output=True, text=True, cwd=HIER).stdout)
    pruefe("alter Preset bekommt Prompt", bool(pj["pi-auto"].get("prompt")), True)
    pruefe("geändertes Modell bleibt ohne Prompt", pj["cc-141"].get("prompt"), None)
# Rollen-Presets, Prüfbefehl, kompakte Liste
with tempfile.TemporaryDirectory() as t:
    env = _env_mit_anbieter(t)
    subprocess.run(["python3", "rollen.py", "preset-vorschlaege"], env=env, capture_output=True, text=True, cwd=HIER)
    subprocess.run(["python3", "rollen.py", "preset", "pruef", "harness=claude", "modell=sonnet", "pruefung=python3 -m unittest -q"], env=env, capture_output=True, text=True, cwd=HIER)
    pj = json.loads(subprocess.run(["python3", "rollen.py", "presets-json"], env=env, capture_output=True, text=True, cwd=HIER).stdout)
    pruefe("rolle coder", "Coding-Agent" in pj.get("coder", {}).get("prompt", ""), True)
    pruefe("analyst nur lesen", pj.get("analyst", {}).get("nur_lesen"), True)
    pruefe("coder nicht nur lesen", pj.get("coder", {}).get("nur_lesen"), None)
    pruefe("pruefung gespeichert", pj.get("pruef", {}).get("pruefung"), "python3 -m unittest -q")

def laden(presets):
    env = dict(os.environ, CLAU_SPAWN_PRESETS_JSON=json.dumps(presets), CLAU_SPAWN_DIR=HIER)
    code = "import sys,json; sys.path.insert(0,%r); src=open(%r).read().split('for line in sys.stdin:')[0]; ns={'__file__':%r,'__name__':'t'}; exec(compile(src,'x','exec'),ns); print(json.dumps(ns))" % (HIER, os.path.join(HIER,"clau_spawn_mcp.py"), os.path.join(HIER,"clau_spawn_mcp.py"))
    return env
import importlib.util
def spawn_modul(presets):
    os.environ["CLAU_SPAWN_PRESETS_JSON"] = json.dumps(presets); os.environ["CLAU_SPAWN_DIR"] = HIER
    src = open(os.path.join(HIER, "clau_spawn_mcp.py"), encoding="utf-8").read().split("for line in sys.stdin:")[0]
    ns = {"__file__": os.path.join(HIER, "clau_spawn_mcp.py"), "__name__": "spawn_t"}
    exec(compile(src, "clau_spawn_mcp.py", "exec"), ns)
    return ns
ns = spawn_modul({"c": {"harness": "claude", "modell": "sonnet", "prompt": "Rolle X", "nur_lesen": True, "pruefung": "true"}})
aufrufe = []
ns["_clau"] = lambda *a, cwd=None: (aufrufe.append(a) or ("ok", False))
ns["run"]("starten", {"auftrag": "Tu es", "preset": "c"})
p = aufrufe[0][aufrufe[0].index("-p") + 1]
pruefe("claude: Rechte", "Nur lesen" in p, True)
pruefe("claude: Abgabe-Regel", "Exit-Code 0" in p and "`true`" in p, True)
pruefe("claude: Rolle", "Rolle X" in p, True)
pruefe("claude: harte Sperre --tools", aufrufe[0][aufrufe[0].index("--tools") + 1] == "Read,Glob,Grep" if "--tools" in aufrufe[0] else False, True)
kompakt = json.loads(ns["run"]("agenten_liste", {})[0])
voll = json.loads(ns["run"]("agenten_liste", {"voll": True})[0])
pruefe("liste kompakt: keine Datei", all("datei" not in x for x in kompakt) and len(kompakt) > 0, True)
pruefe("liste voll: Datei", any("datei" in x for x in voll), True)
print("OK" if not fehler else "FEHLGESCHLAGEN"); sys.exit(1 if fehler else 0)
