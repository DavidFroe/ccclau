#!/usr/bin/env python3
"""Schalter „Plugin claude“: Claude Code ist eine abschaltbare Zusatzfunktion.

an: Umgebung CLAU_CLAUDE (0|1), sonst AKTIV in ~/.config/clau/plugins/claude.conf. Ist noch nichts entschieden, wird
einmal entschieden und gemerkt: Ein Rechner, auf dem clau schon mit Claude Code lief, behält es; sonst aus.
Der Schalter wirkt auch, wenn das (private) Plugin-Repo nicht installiert ist – ihm fehlt dann nur die Kontingent-Anzeige.

  claude_schalter.py wert            0 oder 1 (entscheidet beim ersten Mal; „1 neu“, wenn dabei gerade eingeschaltet)
  claude_schalter.py status          JSON für Apps
  claude_schalter.py einstellungen [alt]   --settings-JSON mit Statuszeile des Plugins (leer = nichts zu tun)
"""
import json
import os
import shlex
import shutil
import sys

REPO = os.path.dirname(os.path.abspath(__file__))
SATZ = ("braucht Claude Code: das Plugin claude ist aus (einschalten: clau --plugin-add claude, dann "
        "clau --plugin-on claude)")


def _config():
    return os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config")


def _conf_pfad():
    return os.path.join(_config(), "clau", "plugins", "claude.conf")


def _gemerkt():
    try:
        with open(_conf_pfad(), encoding="utf-8") as f:
            for z in f:
                k, _, v = z.strip().partition("=")
                if k == "AKTIV" and v in ("0", "1"):
                    return v
    except OSError:
        pass
    return None


def claude_programm():
    """Pfad zum claude oder None (PATH und die Orte, die clau.sh auch kennt)."""
    fest = os.environ.get("CLAU_CLAUDE_BIN")
    if fest and os.access(fest, os.X_OK):
        return fest
    home = os.path.expanduser("~")
    return shutil.which("claude") or next((p for p in (os.path.join(home, ".local", "bin", "claude"), "/opt/owlclaude/bin/claude",
                                                       os.path.join(home, ".npm-global", "bin", "claude")) if os.access(p, os.X_OK)), None)


def _clau_war_schon_da():
    return (os.path.lexists(os.path.join(os.path.expanduser("~"), ".local", "bin", "clau"))
            or os.path.isfile(os.path.join(_config(), "clau", "clau.conf")))


def setzen(wert):
    sys.path.insert(0, REPO)
    import plugins
    plugins.setze_aktiv("claude", "1" if wert == "1" else "0")


def _entscheiden():
    """(wert, gerade_eingeschaltet)"""
    env = os.environ.get("CLAU_CLAUDE")
    if env in ("0", "1"):
        return env, False
    alt = _gemerkt()
    if alt is not None:
        return alt, False
    wert = "1" if claude_programm() and _clau_war_schon_da() else "0"
    try:
        setzen(wert)
    except OSError:
        return wert, False
    return wert, wert == "1"


def an():
    return _entscheiden()[0] == "1"


def kontingent_pfad():
    basis = os.environ.get("XDG_CACHE_HOME") or os.path.join(os.path.expanduser("~"), ".cache")
    return os.path.join(basis, "clau", "claude_kontingent.json")


def _plugin():
    sys.path.insert(0, REPO)
    import plugins
    return plugins._plugin("claude")


def status():
    return {"an": an(), "plugin_installiert": _plugin() is not None, "claude_vorhanden": bool(claude_programm()),
            "kontingent_datei": kontingent_pfad()}


def einstellungen(alt=""):
    """--settings nimmt Claude Code nur einmal: vorhandene Einstellungen (Datei oder JSON) um die Statuszeile ergänzen."""
    if not an():
        return ""
    p = _plugin()
    datei = (p or {}).get("statuszeile")
    if not datei or os.path.basename(datei) != datei:
        return ""
    skript = os.path.join(p["ordner"], datei)
    if not os.path.isfile(skript):
        return ""
    d = {}
    if alt:
        try:
            if alt.lstrip().startswith("{"):
                d = json.loads(alt)
            else:
                with open(alt, encoding="utf-8") as f:
                    d = json.load(f)
        except (OSError, ValueError):
            return ""
    if "statusLine" in d:
        return ""
    d["statusLine"] = {"type": "command", "command": "python3 " + shlex.quote(skript)}
    return json.dumps(d, ensure_ascii=False)


def main(argv):
    if argv[:1] == ["wert"]:
        wert, neu = _entscheiden()
        print(wert + (" neu" if neu else ""))
    elif argv[:1] == ["status"]:
        print(json.dumps(status(), ensure_ascii=False))
    elif argv[:1] == ["einstellungen"]:
        print(einstellungen(argv[1] if len(argv) > 1 else ""))
    else:
        print(__doc__, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
