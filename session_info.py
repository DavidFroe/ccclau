#!/usr/bin/env python3
"""Verbrauch und Probleme einer Session für den Kopf des Session-Menüs (nur owl-Anfragen werden gezählt).

    session_info.py <verbrauch.jsonl>        liest daneben auch <verbrauch>.esc.jsonl
"""
import json
import os
import sys
import time

from clau_plattform import pid_alive

NAMEN = {"backend_fehler": "Backend-Fehler", "tool_fehler": "Tool-Fehler", "schleife": "Schleifen",
         "abbruch": "Abbrüche", "compact": "Kompaktierungen", "ueberlauf": "Kontext-Überläufe"}
EINZAHL = {"schleife": "Schleife", "abbruch": "Abbruch", "compact": "Kompaktierung", "ueberlauf": "Kontext-Überlauf"}


def lese(pfad):
    zeilen = []
    try:
        with open(pfad, encoding="utf-8", errors="replace") as f:
            for z in f:
                try:
                    zeilen.append(json.loads(z))
                except Exception:
                    pass
    except OSError:
        pass
    return zeilen


def kurz(n):
    """34729 -> 34,7k   8564003 -> 8,6 Mio"""
    n = int(n or 0)
    if n < 1000:
        return str(n)
    if n < 100_000:
        return ("%.1fk" % (n / 1000)).replace(".", ",")
    if n < 999_500:
        return "%dk" % round(n / 1000)
    return ("%.1f Mio" % (n / 1_000_000)).replace(".", ",")


def zeile(titel, text):
    return "  %-11s %s" % (titel, text)


def bericht(pfad):
    aus = []
    je, letzte = {}, None
    for e in lese(pfad):
        if "model" not in e:
            continue
        t = je.setdefault(str(e["model"]), [0, 0, 0])
        t[0] += 1
        t[1] += e.get("in") or 0
        t[2] += e.get("out") or 0
        letzte = e
    if je:
        breite = max(len(m) for m in je) + 4
        for i, (m, (n, ein, raus)) in enumerate(sorted(je.items(), key=lambda x: -x[1][0])):
            aus.append(zeile("Verbrauch" if i == 0 else "", "%-*s %6d Anfr.  %9s ein  %8s aus"
                             % (breite, "owl:" + m, n, kurz(ein), kurz(raus))))
        text = "Kontext %s · Ausgabe %s" % (kurz(letzte.get("in")), kurz(letzte.get("out")))
        if not letzte.get("real", True):
            text += "  (geschätzt)"
        aus.append(zeile("Letzte owl", text))
    anzahl, wechsel = {}, 0
    for e in lese(pfad[:-6] + ".esc.jsonl" if pfad.endswith(".jsonl") else pfad + ".esc.jsonl"):
        if e.get("typ") == "eskalation":
            wechsel += 1
        elif e.get("typ") in NAMEN:
            anzahl[e["typ"]] = anzahl.get(e["typ"], 0) + 1
    teile = ["%d %s" % (v, EINZAHL.get(k, NAMEN[k]) if v == 1 else NAMEN[k])
             for k, v in sorted(anzahl.items(), key=lambda x: -x[1])]
    for i in range(0, len(teile), 3):
        aus.append(zeile("Probleme" if i == 0 else "", " · ".join(teile[i:i + 3])))
    if wechsel:
        aus.append(zeile("Eskalation", "%d× auf ein größeres Modell umgeschaltet" % wechsel))
    return "\n".join(aus)


# "queue" und "modell" heißen gleich: QuiteQue schickt die Antwort-Header erst mit dem ersten Token
ZUSTAENDE = {"queue": ("… wartet", "wartet auf Antwort"), "modell": ("… wartet", "wartet auf Antwort"),
             "rechnet": ("▶ rechnet", "rechnet"),
             "denkt": ("◆ denkt", "denkt"), "streamt": ("▶ streamt", "streamt"), "proxy_fehler": ("✖ Proxy", "Proxy-Fehler")}


def anfrage_status(ordner, sid):
    """(kurz, lang) zur laufenden Anfrage der Session, sonst None. Nur solange ihr Proxy lebt."""
    stem = sid[:-5] if sid.endswith(".json") else sid
    for name in (stem, sid):
        try:
            with open(os.path.join(ordner, name + ".status.json"), encoding="utf-8") as f:
                d = json.load(f)
            kurz_, lang = ZUSTAENDE[d["zustand"]]
            if not pid_alive(d["pid"]):
                continue
        except Exception:
            continue
        seit = max(0, int(time.time() - d.get("seit", 0)))
        lang += " (seit %s)" % ("%d s" % seit if seit < 120 else "%d min" % (seit // 60))
        if d["zustand"] == "proxy_fehler" and d.get("info"):
            lang = d["info"]
        return kurz_, lang
    return None


if __name__ == "__main__":
    if sys.argv[1] == "--status":           # --status <ordner> <sid>...  -> "sid<TAB>kurz<TAB>lang"
        for s in sys.argv[3:]:
            r = anfrage_status(sys.argv[2], s)
            if r:
                print("%s\t%s\t%s" % (s, r[0], r[1]))
        sys.exit(0)
    text = bericht(sys.argv[1])
    if text:
        print(text)
