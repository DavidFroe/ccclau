#!/usr/bin/env python3
"""Legt nanobot-Frontend-Instanzen je Persona an (nur Gedächtnis + Chat, keine Werkzeuge).

Befehle:
  anlegen <persona> [--name N]   Instanz unter ~/.local/share/clau/front/<N> anlegen
  liste                          vorhandene Instanzen + Persona
  starten <name>                 Gateway in tmux clau-front-<name> (nur 127.0.0.1)
  stoppen <name>                 tmux-Sitzung beenden
  token <name>                   Telegram-Token ohne Echo in die Instanz-Config schreiben

Nur Standardbibliothek. Die QuiteQue-Adresse kommt aus $OWL_BASE_URL bzw.
~/.config/clau/clau.conf — nie fest im Skript. Kein Token wird bei anlegen geschrieben.
"""
import argparse
import getpass
import json
import os
import re
import stat
import subprocess
import sys

REPO = os.path.dirname(os.path.abspath(__file__))
PERSONAS = os.path.join(REPO, "personas")
FRONT = os.path.join(os.path.expanduser("~"), ".local", "share", "clau", "front")
VENV_NANOBOT = os.path.join(FRONT, "venv", "bin", "nanobot")

NAMEN_RE = re.compile(r"^[a-z0-9_-]{1,40}$")
GW_BASIS = 18790
WS_BASIS = 8765

USER_VORLAGE = """# User Profile

## Grundlegendes

- **Name**: David
- **Sprache**: Deutsch
- **Zeitzone**: Europe/Berlin (MEZ/MESZ)

## Kommunikationsstil

- Kurz und auf den Punkt. Deutsch, freundlich, ohne Floskeln.
- Technisch versiert — Fachbegriffe dürfen verwendet werden.

## Kontext

- David betreibt ccclau. Diese Instanz ist sein Frontend-Bot für die Persona.
"""

MEM_VORLAGE = """# Langzeit-Gedächtnis

Wichtige Fakten, die über Sitzungen hinweg bleiben. Hier anlegen, wenn David etwas
Dauerhaftes sagt (Präferenzen, Fakten, Entscheidungen).
"""


def fehler(msg):
    print("Fehler: " + msg, file=sys.stderr)
    sys.exit(1)


def personas():
    if not os.path.isdir(PERSONAS):
        return []
    return sorted(n[:-3] for n in os.listdir(PERSONAS)
                  if n.endswith(".md") and not n.startswith("_") and n != "README.md")


def persona_pfad(persona):
    return os.path.join(PERSONAS, persona + ".md")


def qq_adresse():
    """QuiteQue-Basisadresse (ohne /v1) aus Umgebung oder clau.conf, sonst leer."""
    for umg in ("OWL_BASE_URL", "QUITEQUE_URL"):
        if os.environ.get(umg):
            return os.environ[umg].rstrip("/")
    pfad = os.environ.get("CLAU_GLOBAL_CONF") or os.path.join(
        os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config"),
        "clau", "clau.conf")
    try:
        with open(pfad, encoding="utf-8", errors="replace") as f:
            for zeile in f:
                m = re.match(r'^\s*OWL_BASE_URL=("([^"]*)"|[^\s#]*)', zeile.strip())
                if m:
                    return (m.group(2) if m.group(2) is not None else m.group(1)).rstrip("/")
    except OSError:
        pass
    return ""


def instanz_ordner(name):
    return os.path.join(FRONT, name)


def instanz_config(name):
    return os.path.join(instanz_ordner(name), "config.json")


def lese_config(name):
    pfad = instanz_config(name)
    if not os.path.isfile(pfad):
        fehler("keine Instanz '%s' (fehlende config.json)" % name)
    with open(pfad, encoding="utf-8") as f:
        return json.load(f)


def schreib_config(name, cfg):
    pfad = instanz_config(name)
    with open(pfad, "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2, ensure_ascii=False)
        f.write("\n")
    os.chmod(pfad, 0o600)


def schreib_datei(pfad, inhalt):
    os.makedirs(os.path.dirname(pfad), exist_ok=True)
    with open(pfad, "w", encoding="utf-8") as f:
        f.write(inhalt)


def vorhandene():
    """{name: persona} aller Instanzen mit config.json (venv wird ignoriert)."""
    aus = {}
    if not os.path.isdir(FRONT):
        return aus
    for n in sorted(os.listdir(FRONT)):
        home = os.path.join(FRONT, n)
        if not os.path.isfile(os.path.join(home, "config.json")):
            continue
        pfad = os.path.join(home, "PERSONA")
        persona = ""
        if os.path.isfile(pfad):
            with open(pfad, encoding="utf-8") as f:
                persona = f.read().strip()
        aus[n] = persona
    return aus


def belegte_gateway_ports():
    ports = set()
    for name in vorhandene():
        try:
            p = lese_config(name).get("gateway", {}).get("port")
            if isinstance(p, int):
                ports.add(p)
        except (ValueError, OSError):
            pass
    return ports


def freie_ports():
    """Erstes freies (gateway, websocket)-Paar ab den Basisports."""
    belegt = belegte_gateway_ports()
    n = 0
    while GW_BASIS + n in belegt:
        n += 1
    return GW_BASIS + n, WS_BASIS + n


def config_bauen(name, persona, home, addr, gw_port, ws_port):
    ws = os.path.join(home, "workspace")
    return {
        "agents": {"defaults": {
            "model_preset": "qq",
            "workspace": ws,
            "bot_name": persona,
        }},
        "providers": {"custom": {
            "api_base": addr + "/v1",
            "api_key": "qq-local",
            "extra_headers": {
                "X-OwlTrail-User": "ccclau",
                "X-User": "ccclau",
                "X-Agent-Tool": "clau",
                "X-Request-Context": "front-" + persona,
                "X-Project": "ccclau",
            },
        }},
        "tools": {
            "exec": {"enable": False},
            "file": {"enable": False},
            "web": {"enable": False},
            "cli_apps": {"enable": False},
            "my": {"enable": False},
            "image_generation": {"enabled": False},
            "restrict_to_workspace": True,
        },
        "modelPresets": {"qq": {
            "model": "123",
            "provider": "custom",
            "supports_images": False,
            "context_window_tokens": 94000,
            "max_tokens": 8192,
            "temperature": 0.4,
        }},
        "gateway": {"host": "127.0.0.1", "port": gw_port},
        "channels": {
            "websocket": {"enabled": True, "host": "127.0.0.1", "port": ws_port},
            "telegram": {
                "enabled": False, "token": "", "useProxy": False, "allowFrom": [],
                "groupPolicy": "mention", "mode": "polling", "replyToMessage": False,
                "reactEmoji": "👀", "connectionPoolSize": 32, "poolTimeout": 5.0,
                "streaming": True, "inlineKeyboards": False, "richMessages": False,
                "streamEditInterval": 0.6, "webhookUrl": "", "webhookListenHost": "127.0.0.1",
                "webhookListenPort": 8081, "webhookPath": "/telegram", "webhookSecretToken": "",
                "webhookMaxConnections": 4,
            },
        },
    }


def anlegen(persona, name=None):
    if persona not in personas():
        fehler("unbekannte Persona '%s' (verfügbar: %s)" % (persona, ", ".join(personas()) or "keine"))
    name = persona if name is None else name
    if not NAMEN_RE.match(name):
        fehler("Name '%s' ungültig (nur [a-z0-9_-], 1 bis 40 Zeichen)" % name)
    home = instanz_ordner(name)
    if os.path.exists(os.path.join(home, "config.json")):
        fehler("Instanz '%s' existiert bereits" % name)
    addr = qq_adresse()
    if not addr:
        fehler("keine QuiteQue-Adresse (OWL_BASE_URL in Umgebung oder clau.conf)")

    ws = os.path.join(home, "workspace")
    with open(persona_pfad(persona), encoding="utf-8") as f:
        soul = f.read()
    schreib_datei(os.path.join(ws, "SOUL.md"), soul)
    schreib_datei(os.path.join(ws, "USER.md"), USER_VORLAGE)
    schreib_datei(os.path.join(ws, "memory", "MEMORY.md"), MEM_VORLAGE)
    schreib_datei(os.path.join(home, "PERSONA"), persona + "\n")

    gw_port, ws_port = freie_ports()
    cfg = config_bauen(name, persona, home, addr, gw_port, ws_port)
    os.makedirs(home, exist_ok=True)
    schreib_config(name, cfg)
    print("Instanz '%s' (Persona %s) angelegt unter %s" % (name, persona, home))
    print("  Gateway 127.0.0.1:%d, WebSocket 127.0.0.1:%d, Telegram aus (Token fehlt)" % (gw_port, ws_port))


def liste():
    inst = vorhandene()
    if not inst:
        print("keine Instanzen unter " + FRONT)
        return
    for name, persona in inst.items():
        print("%-20s %s" % (name, persona or "?"))


def tmux_sitzung(name):
    return "clau-front-" + name


def starten(name):
    if not NAMEN_RE.match(name):
        fehler("Name '%s' ungültig" % name)
    cfg = lese_config(name)
    home = instanz_ordner(name)
    sitzung = tmux_sitzung(name)
    if subprocess.run(["tmux", "has-session", "-t", "=" + sitzung],
                      capture_output=True).returncode == 0:
        fehler("läuft bereits (tmux '%s')" % sitzung)
    if not os.path.isfile(VENV_NANOBOT):
        fehler("nanobot nicht gefunden unter " + VENV_NANOBOT)
    host = cfg.get("gateway", {}).get("host", "127.0.0.1")
    if host not in ("127.0.0.1", "localhost"):
        fehler("Gateway bindet nicht nur auf localhost (%s)" % host)
    cmd = [VENV_NANOBOT, "--home", home, "gateway", "--foreground"]
    subprocess.run(["tmux", "new-session", "-d", "-s", sitzung] + cmd, check=True)
    print("gestartet: tmux '%s' (Gateway nur 127.0.0.1)" % sitzung)


def stoppen(name):
    if not NAMEN_RE.match(name):
        fehler("Name '%s' ungültig" % name)
    sitzung = tmux_sitzung(name)
    if subprocess.run(["tmux", "has-session", "-t", "=" + sitzung],
                      capture_output=True).returncode != 0:
        fehler("läuft nicht (tmux '%s')" % sitzung)
    subprocess.run(["tmux", "kill-session", "-t", "=" + sitzung], check=True)
    print("gestoppt: tmux '%s'" % sitzung)


def token(name):
    if not NAMEN_RE.match(name):
        fehler("Name '%s' ungültig" % name)
    cfg = lese_config(name)
    tok = getpass.getpass("Telegram-Token für '%s': " % name)
    if not tok.strip():
        fehler("leerer Token — nichts geschrieben")
    cfg.setdefault("channels", {}).setdefault("telegram", {})["token"] = tok.strip()
    schreib_config(name, cfg)
    print("Token für '%s' in config.json gespeichert (Rechte 600)." % name)


def main(argv=None):
    p = argparse.ArgumentParser(prog="front_instanz.py", description=__doc__)
    sub = p.add_subparsers(dest="befehl", required=True)

    a = sub.add_parser("anlegen", help="Instanz aus Persona anlegen")
    a.add_argument("persona")
    a.add_argument("--name", default=None)

    sub.add_parser("liste", help="Instanzen auflisten")

    s = sub.add_parser("starten", help="Gateway in tmux starten")
    s.add_argument("name")

    t = sub.add_parser("stoppen", help="tmux-Sitzung beenden")
    t.add_argument("name")

    k = sub.add_parser("token", help="Telegram-Token eintragen")
    k.add_argument("name")

    arg = p.parse_args(argv)
    if arg.befehl == "anlegen":
        anlegen(arg.persona, arg.name)
    elif arg.befehl == "liste":
        liste()
    elif arg.befehl == "starten":
        starten(arg.name)
    elif arg.befehl == "stoppen":
        stoppen(arg.name)
    elif arg.befehl == "token":
        token(arg.name)


if __name__ == "__main__":
    main()
