#!/usr/bin/env python3
"""schleife.py – erkennt Endlosschleifen eines Agenten aus dem Sitzungsverlauf (jsonl), ohne Hook und ohne Modell.

Eine Schleife = derselbe Werkzeugaufruf (Name + Eingabe) mit demselben Ergebnis, mehrfach direkt hintereinander (Periode 1),
oder ein Block aus 2–3 Aufrufen, der sich wiederholt. Wartende Abfragen mit wechselnden Ergebnissen zählen nicht.
  schleife.py <verlaufsdatei>        gibt JSON {"n","periode","name","beispiel"} oder nichts aus
Schwellen: Periode 1 ab 5 gleichen Aufrufen, Periode 2–3 ab 4 Wiederholungen (CLAU_SCHLEIFE_MIN überschreibt die 5).
Liest nur das Ende der Datei (Standard 400 KB); das Ergebnis wird je Datei (Größe + Änderungszeit) zwischengespeichert."""
import hashlib
import json
import os
import re
import sys

TAIL = 400 * 1024
AUSNAHMEN = {"TodoWrite", "ScheduleWakeup", "TaskOutput", "Monitor", "a2a_posteingang", "mcp__a2a__a2a_posteingang",
             "mcp__a2a__a2a_aufgabe", "mcp__a2a__a2a_aufgaben", "stufe_fertig", "mcp__stufen__stufe_fertig"}


# Warte-/Beobachtungsbefehle: dort ändert sich die Welt ohne neuen Befehl, gleiche Wiederholung ist normal → nie Schleife
WARTEN = re.compile(r"\b(sleep|wait|watch|until|inotifywait|tail\s+-[a-zA-Z]*f|journalctl\s+.*-f|ping|read\s+-t)\b")

# Stufen: Hinweis an den Sub / Sperre des identischen Aufrufs / Markierung im Panel / Neustart im Stufenlauf (Aufrufe in Folge)
SCHWELLEN = {"hinweis": 5, "sperre": 8, "panel": 8, "neustart": 15}


def _min1():
    try:
        return max(3, int(os.environ.get("CLAU_SCHLEIFE_MIN") or 5))
    except ValueError:
        return 5


def _h(x):
    return hashlib.sha1(x.encode("utf-8", "replace")).hexdigest()[:12]


def _text(c):
    if isinstance(c, str):
        return c
    if isinstance(c, list):
        return " ".join(y.get("text", "") for y in c if isinstance(y, dict))
    return ""


def aufrufe(roh):
    """[(Name, Eingabe-Kurztext, Signatur)] in Reihenfolge aus dem Dateiende (Zeilen als jsonl)."""
    zeilen = roh.splitlines()[1:] if roh and not roh.startswith("{") else roh.splitlines()   # erste Zeile kann angeschnitten sein
    benutzt, ergebnis = [], {}
    for z in zeilen:
        try:
            d = json.loads(z)
        except ValueError:
            continue
        m = d.get("message") if isinstance(d, dict) else None
        c = m.get("content") if isinstance(m, dict) else None
        if not isinstance(c, list):
            continue
        for x in c:
            if not isinstance(x, dict):
                continue
            if x.get("type") == "tool_use":
                benutzt.append((x.get("id"), x.get("name") or "", json.dumps(x.get("input"), sort_keys=True, ensure_ascii=False)))
            elif x.get("type") == "tool_result":
                ergebnis[x.get("tool_use_id")] = _h(_text(x.get("content")))
    return [(n, e, "%s|%s|%s" % (n, _h(e), ergebnis.get(i, "?"))) for i, n, e in benutzt]


def aus_liste(a):
    """Längste Wiederholung am Ende der Liste → {"n","periode","name","beispiel"} oder None."""
    if not a:
        return None
    beste = None
    for p in (1, 2, 3):
        if len(a) < 2 * p:
            continue
        block = [x[2] for x in a[-p:]]
        reps = 1
        i = len(a) - 2 * p
        while i >= 0 and [x[2] for x in a[i:i + p]] == block:
            reps += 1
            i -= p
        if any(x[0] in AUSNAHMEN or (x[0] == "Bash" and WARTEN.search(x[1])) for x in a[-p:]) or any(s.endswith("|?") for s in block[:-1]):
            continue
        if reps >= (_min1() if p == 1 else 4) and (beste is None or reps * p > beste["n"]):
            n, e = a[-1][0], a[-1][1]
            beste = {"n": reps * p, "periode": p, "name": n, "beispiel": e[:160], "h": _h(e)}
    return beste


def erkennen(pfad, tail=TAIL):
    try:
        st = os.stat(pfad)
    except OSError:
        return None
    cache = os.path.join(os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache"), "clau", "schleife")
    cf = os.path.join(cache, _h(os.path.abspath(pfad)) + ".json")
    schl = "%d:%d:%d" % (st.st_size, int(st.st_mtime), _min1())
    try:
        with open(cf, encoding="utf-8") as f:
            c = json.load(f)
        if c.get("k") == schl:
            return c.get("r")
    except (OSError, ValueError):
        pass
    try:
        with open(pfad, "rb") as f:
            f.seek(max(0, st.st_size - tail))
            roh = f.read().decode("utf-8", "replace")
        if st.st_size > tail:
            roh = roh.split("\n", 1)[-1]
    except OSError:
        return None
    r = aus_liste(aufrufe(roh))
    try:
        os.makedirs(cache, mode=0o700, exist_ok=True)
        with open(cf, "w", encoding="utf-8") as f:
            json.dump({"k": schl, "r": r}, f)
    except OSError:
        pass
    return r


def eingabe_hash(tool_input):
    """Fingerabdruck einer Werkzeug-Eingabe, gleiche Form wie im Verlauf (für die Sperre im Hook)."""
    return _h(json.dumps(tool_input, sort_keys=True, ensure_ascii=False))


def sperre_noetig(pfad, name, tool_input, ab=None):
    """True, wenn genau dieser Aufruf (Name + Eingabe) schon `ab` Mal in Folge mit gleichem Ergebnis lief (nur Periode 1)."""
    r = erkennen(pfad)
    return bool(r and r["periode"] == 1 and r["name"] == name and r["n"] >= (ab or SCHWELLEN["sperre"])
                and r.get("h") == eingabe_hash(tool_input))


def kurz(r):
    """'Schleife 60×' (nur Anzeige)."""
    return "Schleife %d×" % r["n"] if r else ""


if __name__ == "__main__":
    r = erkennen(sys.argv[1]) if len(sys.argv) > 1 else None
    if r:
        print(json.dumps(r, ensure_ascii=False))
