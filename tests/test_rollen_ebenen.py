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
    env = dict(os.environ, XDG_CONFIG_HOME=t, HOME=t)
    a = subprocess.run(["python3", "rollen.py", "preset-vorschlaege"], env=env, capture_output=True, text=True, cwd=HIER).stdout
    b = subprocess.run(["python3", "rollen.py", "preset", "cc-141", "modell=owl:45"], env=env, capture_output=True, text=True, cwd=HIER)
    c2 = subprocess.run(["python3", "rollen.py", "preset-vorschlaege"], env=env, capture_output=True, text=True, cwd=HIER).stdout
    pruefe("vorschlag neu", "neu angelegt: pi-auto, pi-flash, pi-max, cc-141, cc-sonnet, cc-haiku" in a, True)
    pruefe("vorschlag ueberschreibt nicht", "owl:45" in c2 and "nichts" in c2, True)
with tempfile.TemporaryDirectory() as t:
    env = dict(os.environ, XDG_CONFIG_HOME=t, HOME=t)
    leer = subprocess.run(["python3", "rollen.py", "presets-json"], env=env, capture_output=True, text=True, cwd=HIER).stdout.strip()
    subprocess.run(["python3", "rollen.py", "preset-vorschlaege"], env=env, capture_output=True, text=True, cwd=HIER)
    voll = json.loads(subprocess.run(["python3", "rollen.py", "presets-json"], env=env, capture_output=True, text=True, cwd=HIER).stdout)
    pruefe("presets-json leer", leer, "{}")
    pruefe("presets-json cc-141", voll.get("cc-141", {}).get("effort"), "low")
    pruefe("spawn-mcp bekommt Presets", "CLAU_SPAWN_PRESETS_JSON" in clau and "presets-json" in clau, True)
print("OK" if not fehler else "FEHLGESCHLAGEN"); sys.exit(1 if fehler else 0)
