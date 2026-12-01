#!/usr/bin/env python3
"""Verbrauch und Probleme einer Session für den Kopf des Session-Menüs (nur owl-Anfragen werden gezählt).

    session_info.py <verbrauch.jsonl>        liest daneben auch <verbrauch>.esc.jsonl
"""
import json
import sys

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


if __name__ == "__main__":
    text = bericht(sys.argv[1])
    if text:
        print(text)
