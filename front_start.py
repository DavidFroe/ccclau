#!/usr/bin/env python3
"""Startet eine nanobot-Frontend-Instanz, nachdem startbare Werkzeuge gesperrt sind.

nanobot darf sich nicht verselbständigen: Werkzeuge, die eigene Läufe, Zeitpläne
oder Nachrichten an andere Sessions starten (subagent, cron, send_session_message,
message), werden vor dem Start auf enabled=False gesetzt. Der Rest (read_session,
search_sessions, die Plugin-MCP-Werkzeuge) bleibt an.

Aufruf (wie von front_instanz.py):
  python front_start.py --home <instanz> gateway --foreground

Die Sperrliste kommt aus <instanz>/clau.json → {"gesperrte_werkzeuge": [...]}, sonst der Default oben.
(Früher stand sie als "clau"-Feld in config.json; nanobot 0.4.2 lehnt unbekannte Felder ab – ein altes
Feld wird beim Start nach clau.json umgezogen.)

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


def meta_pfad(home):
    """clau-eigene Angaben je Bot (Sperrliste, Bot-Name, Nutzernamen) – NICHT in config.json,
    weil nanobot unbekannte Felder dort ablehnt."""
    return os.path.join(home, "clau.json")


def meta_lesen(home):
    """clau.json lesen; ein altes "clau"-Feld in config.json wird dabei herausgezogen (Umzug)."""
    meta = {}
    try:
        with open(meta_pfad(home), encoding="utf-8") as f:
            meta = json.load(f)
    except (OSError, ValueError):
        meta = {}
    cfg_pfad = os.path.join(home, "config.json")
    try:
        with open(cfg_pfad, encoding="utf-8") as f:
            cfg = json.load(f)
    except (OSError, ValueError):
        return meta
    if isinstance(cfg.get("clau"), dict):
        alt = cfg.pop("clau")
        for k, v in alt.items():
            meta.setdefault(k, v)
        meta_schreiben(home, meta)
        fd = os.open(cfg_pfad + ".tmp", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(cfg, f, ensure_ascii=False, indent=2)
        os.replace(cfg_pfad + ".tmp", cfg_pfad)
    return meta


def meta_schreiben(home, meta):
    fd = os.open(meta_pfad(home) + ".tmp", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2)
    os.replace(meta_pfad(home) + ".tmp", meta_pfad(home))


def sperrliste(home):
    """Sperrliste aus <home>/clau.json → gesperrte_werkzeuge, sonst Default.
    Eine explizite (auch leere) Liste ersetzt den Default; kaputte/fehlende Angabe → Default."""
    try:
        w = meta_lesen(home).get("gesperrte_werkzeuge")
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
