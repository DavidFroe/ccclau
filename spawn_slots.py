#!/usr/bin/env python3
"""spawn_slots.py – Ein-Slot-Regel: höchstens N gleichzeitige Subagenten je Modell (Standard: unbegrenzt).

Hintergrund: Modelle mit langer Ladezeit (z. B. Strata/144) liefern bei parallelen Anfragen leere Antworten.

Einstellbar (das Preset geht vor):
  Preset-Feld  slots=N                      (clau --rollen preset … slots=1)
  Modellvorgabe  spawn_slots.py setzen <modell> <N>   (in rollen.json unter subagent.slots; 0 = unbegrenzt)

  spawn_slots.py nehmen <modell> <tmux-name> [--preset NAME] [--warten MIN]
      Platz belegen. Exit 0 = belegt/frei, 1 = Modell voll (ohne --warten), 2 = Wartezeit abgelaufen.
  spawn_slots.py status [<modell>]          belegte und erlaubte Plätze
  spawn_slots.py setzen <modell> <N>        Modellvorgabe setzen (0 = entfernen)

Belegt ist ein Platz, solange die Sitzung eine laufende Modellanfrage hat (Proxy-Status der Zwischenschicht) oder
höchstens 5 Minuten vorher reserviert wurde (die erste Anfrage kommt erst nach dem Start)."""
import fcntl
import json
import os
import re
import sys
import time

HIER = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HIER)
CACHE = os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache")
ORDNER = os.path.join(CACHE, "clau", "slots")
RESERVIERUNG_S = 300
AKTIV = ("queue", "modell", "rechnet", "denkt", "streamt", "prefill")


def modell_id(m):
    """owl:144 → 144; sonst der Text unverändert (ohne Leerzeichen)."""
    m = (m or "").strip()
    return m.split(":", 1)[1] if m.startswith("owl:") else m


def limit(modell, preset_name=""):
    """Erlaubte gleichzeitige Subagenten; 0 = unbegrenzt. Preset-Feld slots, sonst Modellvorgabe."""
    import rollen
    if preset_name:
        p = rollen.preset(preset_name) or {}
        try:
            if str(p.get("slots", "")).strip() != "":
                return max(0, int(p["slots"]))
        except (TypeError, ValueError):
            pass
    try:
        return max(0, int(((rollen.lesen().get("subagent") or {}).get("slots") or {}).get(modell_id(modell), 0)))
    except (TypeError, ValueError):
        return 0


def _aktiv(mid):
    """Kennungen (8 Zeichen) der Sitzungen, die gerade eine Anfrage an dieses Modell haben."""
    try:
        import clau_phase
        return {sid[:8] for sid, st in clau_phase.alle_status().items()
                if str(st.get("modell")) == mid and st.get("zustand") in AKTIV}
    except Exception:
        return set()


def _datei(mid):
    return os.path.join(ORDNER, re.sub(r"[^A-Za-z0-9_.-]", "_", mid) + ".json")


def _lebt(tn):
    import subprocess
    env = {k: v for k, v in os.environ.items() if k != "TMUX"}
    return subprocess.run(["tmux", "has-session", "-t", "=" + tn], capture_output=True, env=env).returncode == 0


def belegt(mid, res):
    """(Anzahl, Liste der Kennungen). res = {tmux-name: Zeit}."""
    jetzt = time.time()
    ids = set(_aktiv(mid))
    for tn, t in res.items():
        if jetzt - float(t) <= RESERVIERUNG_S and _lebt(tn):
            ids.add(tn.replace("clau-", "")[:8])
    return len(ids), sorted(ids)


def nehmen(modell, tn, preset_name="", warten_min=0.0, takt=5.0, schlafe=time.sleep, jetzt=time.time):
    mid = modell_id(modell)
    n = limit(modell, preset_name)
    if n <= 0:
        return 0, "kein Limit"
    os.makedirs(ORDNER, mode=0o700, exist_ok=True)
    ende = jetzt() + warten_min * 60
    meld = False
    while True:
        with open(_datei(mid) + ".lock", "w") as lk:
            fcntl.flock(lk, fcntl.LOCK_EX)
            try:
                res = json.load(open(_datei(mid)))
            except (OSError, ValueError):
                res = {}
            res = {k: v for k, v in res.items() if jetzt() - float(v) <= RESERVIERUNG_S}
            res.pop(tn, None)
            b, ids = belegt(mid, res)
            if b < n:
                res[tn] = jetzt()
                json.dump(res, open(_datei(mid), "w"))
                return 0, "Platz %d von %d" % (b + 1, n)
        if warten_min <= 0:
            return 1, "Modell %s ist voll (%d von %d Plätzen belegt: %s). Mit --slot-warten MIN einreihen oder später starten." % (mid, b, n, ", ".join(ids))
        if jetzt() >= ende:
            return 2, "Modell %s blieb %g min lang voll (%d von %d)." % (mid, warten_min, b, n)
        if not meld:
            print("Modell %s: %d von %d Plätzen belegt – warte (höchstens %g min) …" % (mid, b, n, warten_min), file=sys.stderr)
            meld = True
        schlafe(takt)


def setzen(modell, n):
    import rollen
    d = rollen.lesen()
    sub = dict(d.get("subagent") or {})
    sl = dict(sub.get("slots") or {})
    if n > 0:
        sl[modell_id(modell)] = n
    else:
        sl.pop(modell_id(modell), None)
    sub["slots"] = sl
    d["subagent"] = sub
    rollen._schreiben(d)


def main(a):
    if len(a) >= 3 and a[0] == "nehmen":
        pre = a[a.index("--preset") + 1] if "--preset" in a and a.index("--preset") + 1 < len(a) else ""
        try:
            w = float(a[a.index("--warten") + 1]) if "--warten" in a else 0.0
        except (ValueError, IndexError):
            w = 0.0
        rc, text = nehmen(a[1], a[2], pre, w)
        if rc:
            print(text, file=sys.stderr)
        return rc
    if a and a[0] == "setzen" and len(a) == 3 and a[2].isdigit():
        setzen(a[1], int(a[2]))
        print("Modell %s: %s" % (modell_id(a[1]), "höchstens %s gleichzeitig" % a[2] if int(a[2]) else "kein Limit"))
        return 0
    if a and a[0] == "status":
        import rollen
        sl = (rollen.lesen().get("subagent") or {}).get("slots") or {}
        for m in ([modell_id(a[1])] if len(a) > 1 else sorted(sl)):
            try:
                res = json.load(open(_datei(m)))
            except (OSError, ValueError):
                res = {}
            print("%s: %d von %s belegt" % (m, belegt(m, res)[0], sl.get(m, "unbegrenzt")))
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
