#!/usr/bin/env python3
"""clau-Plugins: plugins/<name>/plugin.json lesen und MCP-Server-Einträge bauen.

Ein Plugin ist ein Ordner plugins/<name>/ mit plugin.json:
  {"name": "paperless", "titel": "...", "schalter": "CLAU_PAPERLESS", "standard": "0",
   "mcp": "paperless_mcp.py", "konfig": ["CLAU_PAPERLESS_URL"], "dienst": null}

Aufruf (von clau.sh, kein jq nötig):
  plugins.py list                  Zeile pro Plugin: name<TAB>titel<TAB>schalter<TAB>standard
  plugins.py konfig NAME           Konfig-Schlüssel des Plugins, je einer pro Zeile
  plugins.py server NAME [SCHL=WERT ...]
                                   MCP-Server-JSON (stdio), leer wenn das Plugin fehlt,
                                   der Schalter nicht "1" ist oder das Skript nicht existiert.
                                   SCHL=WERT: aktuelle Werte aus clau.sh (Schalter + Konfig).
"""
import json
import os
import sys

CLAU_DIR = os.path.dirname(os.path.abspath(__file__))
PLUGINS = os.environ.get("CLAU_PLUGINS_DIR") or os.path.join(CLAU_DIR, "plugins")


def finden():
    aus = []
    if not os.path.isdir(PLUGINS):
        return aus
    for name in sorted(os.listdir(PLUGINS)):
        pfad = os.path.join(PLUGINS, name, "plugin.json")
        if not os.path.isfile(pfad):
            continue
        try:
            with open(pfad, encoding="utf-8") as f:
                d = json.load(f)
        except (OSError, ValueError):
            continue
        if not isinstance(d, dict) or not d.get("name") or not d.get("mcp"):
            continue
        d.setdefault("standard", "0")
        d.setdefault("konfig", [])
        d["ordner"] = os.path.join(PLUGINS, name)
        d["skript"] = os.path.join(d["ordner"], d["mcp"])
        if not _skript_erlaubt(d["skript"], d["ordner"]):
            continue
        aus.append(d)
    return aus


def werte(pairs):
    d = {}
    for p in pairs:
        if "=" in p:
            k, v = p.split("=", 1)
            d[k] = v
    return d


def list():
    for p in finden():
        print("%s\t%s\t%s\t%s" % (p["name"], p.get("titel", p["name"]), p["schalter"], p["standard"]))


def konfig(name):
    for p in finden():
        if p["name"] == name:
            for k in p["konfig"]:
                print(k)
            return


def _skript_erlaubt(skript, ordner):
    """Das MCP-Skript muss im Plugin-Ordner oder direkt in der Repo-Wurzel liegen
    (z. B. ../../brain_mcp.py); alles andere (../../evil.py) wird verworfen."""
    s = os.path.realpath(skript)
    for erlaubt in (os.path.realpath(ordner), os.path.realpath(CLAU_DIR)):
        if erlaubt == os.path.realpath(ordner):
            if s.startswith(erlaubt + os.sep):
                return True
        elif os.path.dirname(s) == erlaubt:
            return True
    return False


def server(name, pairs):
    w = werte(pairs)
    for p in finden():
        if p["name"] != name:
            continue
        if w.get(p["schalter"], p["standard"]) != "1":
            return
        if not os.path.isfile(p["skript"]):
            return
        env = {k: w[k] for k in p["konfig"] if w.get(k)}
        # Repo-Wurzel für gemeinsame Module (clau_conf u.a.), die neben plugins/ liegen
        env["PYTHONPATH"] = CLAU_DIR + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
        print(json.dumps({"type": "stdio",
                          "command": os.environ.get("CLAU_PYTHON_EXE") or "python3",
                          "args": [p["skript"]],
                          "env": env}, ensure_ascii=False))
        return


if __name__ == "__main__":
    cmd, args = (sys.argv[1] if len(sys.argv) > 1 else "", sys.argv[2:])
    if cmd == "list":
        list()
    elif cmd == "konfig" and args:
        konfig(args[0])
    elif cmd == "server" and args:
        server(args[0], args[1:])
