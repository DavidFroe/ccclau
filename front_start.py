#!/usr/bin/env python3
"""Startet eine nanobot-Frontend-Instanz, nachdem startbare Werkzeuge gesperrt sind.

nanobot darf sich nicht verselbständigen: Werkzeuge, die eigene Läufe, Zeitpläne
oder Nachrichten an andere Sessions starten (subagent, cron, send_session_message,
message), werden vor dem Start auf enabled=False gesetzt. Der Rest (read_session,
search_sessions, die Plugin-MCP-Werkzeuge) bleibt an.

Aufruf (wie von front_instanz.py):
  python front_start.py --home <instanz> gateway --foreground

Die Sperrliste kommt aus <instanz>/config.json → "clau": {"gesperrte_werkzeuge": [...]},
sonst der Default oben. nanobot ignoriert das unbekannte "clau"-Feld.

Verhalten:
  - Werkzeug nicht gefunden (andere nanobot-Version): laut warnen, trotzdem starten.
  - Sperrmechanismus komplett fehlend (kein Tool.enabled / keine Klassen): NICHT starten.

Nur Standardbibliothek + nanobot aus dem venv. Kein Token wird ausgegeben.
"""
import json
import os
import sys

STANDARD_SPERRE = ["subagent", "cron", "send_session_message", "message"]


def home_aus(args):
    """Wert von --home (oder --home=…) aus der Argumentliste, sonst None."""
    i = 0
    while i < len(args):
        a = args[i]
        if a == "--home" and i + 1 < len(args):
            return args[i + 1]
        if a.startswith("--home="):
            return a.split("=", 1)[1]
        i += 1
    return None


def sperrliste(home):
    """Sperrliste aus <home>/config.json → clau.gesperrte_werkzeuge, sonst Default.
    Eine explizite (auch leere) Liste ersetzt den Default; kaputte/fehlende Config → Default."""
    pfad = os.path.join(home, "config.json")
    try:
        with open(pfad, encoding="utf-8") as f:
            cfg = json.load(f)
        w = cfg.get("clau", {}).get("gesperrte_werkzeuge")
        if isinstance(w, list) and all(isinstance(x, str) for x in w):
            return w
    except (OSError, ValueError):
        pass
    return list(STANDARD_SPERRE)


def werkzeuge_sperren(namen, klassen=None):
    """Setzt enabled=False auf die Werkzeugklassen aus 'namen' (gesucht über den
    Werkzeug-Namen). Gibt (gefunden, fehlt) zurück. 'klassen' ist injizierbar (Test);
    ohne Wert werden die nanobot-Werkzeuge entdeckt.

    Wirft RuntimeError, wenn der Sperrmechanismus fehlt: Tool.enabled existiert nicht
    oder es werden keine Werkzeugklassen entdeckt — dann darf nicht gestartet werden."""
    from nanobot.agent.tools.base import Tool

    if not hasattr(Tool, "enabled"):
        raise RuntimeError("Tool.enabled existiert nicht")
    if klassen is None:
        from nanobot.agent.tools.loader import ToolLoader
        klassen = ToolLoader().discover()
    if not klassen:
        raise RuntimeError("keine Werkzeugklassen entdeckt")

    gefunden, fehlt = [], []
    for name in namen:
        treffer = None
        for cls in klassen:
            try:
                inst = object.__new__(cls)
                nm = inst.name
            except Exception:
                continue
            if nm == name:
                treffer = cls
                break
        if treffer is None:
            fehlt.append(name)
        else:
            treffer.enabled = classmethod(lambda cls, ctx: False)
            gefunden.append(name)
    return gefunden, fehlt


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    home = home_aus(args)
    if home is None:
        from nanobot.config.home import get_home_path
        home = str(get_home_path())

    namen = sperrliste(home)
    try:
        gefunden, fehlt = werkzeuge_sperren(namen)
    except Exception as e:
        print("ABORT: Sperrmechanismus nicht verfügbar (%s) — starte nicht." % e,
              file=sys.stderr)
        return 2

    for n in gefunden:
        print("gesperrt: %s" % n, file=sys.stderr)
    for n in fehlt:
        print("WARNUNG: Werkzeug '%s' nicht gefunden (andere nanobot-Version?) — "
              "BLEIBT AKTIV!" % n, file=sys.stderr)

    from nanobot.cli.entry import main as nanobot_main
    return nanobot_main()


if __name__ == "__main__":
    sys.exit(main())
