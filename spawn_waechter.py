#!/usr/bin/env python3
"""spawn_waechter.py – hält eine Spawn-Sitzung an (oder beendet sie), wenn sie in einer Schleife steckt.

  spawn_waechter.py <tmux-name> [--grenze N] [--aktion pausieren|beenden] [--takt SEK]

Läuft abgekoppelt neben jedem `clau --spawn`, solange die tmux-Sitzung lebt. Steht derselbe Werkzeugaufruf N-mal in Folge
im Verlauf (schleife.erkennen, Grenze Standard 15, CLAU_SCHLEIFE_STOPP; 0 = aus), wird die Sitzung pausiert (Esc an das Modell,
sie wartet dann auf Eingabe) oder auf Wunsch beendet (CLAU_SCHLEIFE_AKTION=beenden). Das Panel zeigt „Schleife N× – angehalten“
(Markierung ~/.cache/clau/tmux/<tmux-name>.schleife)."""
import json
import os
import subprocess
import sys
import time

HIER = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HIER)
TMUXDIR = os.path.join(os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache"), "clau", "tmux")


def _tmux(*a):
    env = {k: v for k, v in os.environ.items() if k != "TMUX"}
    return subprocess.run(["tmux", *a], capture_output=True, text=True, timeout=10, env=env)


def marke_pfad(tn):
    return os.path.join(TMUXDIR, tn + ".schleife")


def marke_lesen(tn):
    try:
        with open(marke_pfad(tn), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def pruefen(tn, grenze, aktion):
    """Ein Durchgang: True, wenn eingegriffen wurde."""
    import clau_fortschritt as cf
    import schleife
    pfad = cf.finde(tn)[1]
    r = schleife.erkennen(pfad) if pfad else None
    if not r or r["n"] < grenze:
        return False
    os.makedirs(TMUXDIR, exist_ok=True)
    with open(marke_pfad(tn), "w", encoding="utf-8") as f:
        json.dump({"n": r["n"], "name": r.get("name"), "aktion": aktion, "t": int(time.time())}, f)
    if aktion == "beenden":
        _tmux("kill-session", "-t", "=" + tn)
    else:
        _tmux("send-keys", "-t", "=" + tn, "Escape")
    return True


def main(argv):
    if not argv:
        print(__doc__, file=sys.stderr)
        return 2
    tn = argv[0]
    grenze = int(os.environ.get("CLAU_SCHLEIFE_STOPP", "15") or 0)
    aktion = os.environ.get("CLAU_SCHLEIFE_AKTION", "pausieren")
    takt = 20
    i = 1
    while i + 1 < len(argv):
        if argv[i] == "--grenze":
            grenze = int(argv[i + 1])
        elif argv[i] == "--aktion":
            aktion = argv[i + 1]
        elif argv[i] == "--takt":
            takt = int(argv[i + 1])
        i += 2
    if grenze <= 0 or aktion not in ("pausieren", "beenden"):
        return 0
    try:
        os.remove(marke_pfad(tn))
    except OSError:
        pass
    while _tmux("has-session", "-t", "=" + tn).returncode == 0:
        try:
            if pruefen(tn, grenze, aktion):
                return 0
        except Exception:
            pass
        time.sleep(takt)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
