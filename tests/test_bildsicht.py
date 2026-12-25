#!/usr/bin/env python3
"""modelle_live.bildsicht: „KEINE Vision“ im Namen zählt, auch wenn die Fähigkeitsliste nur „denken“ enthält (Fall Modell 144)."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import modelle_live as m

fall = [
    ("nur denken + KEINE Vision im Namen", {"faehigkeiten": ["denken"], "name": "Strata (256K · Text · Tools · Reasoning · KEINE Vision · 1 Session)"}, "nein"),
    ("Liste mit vision", {"faehigkeiten": ["denken", "vision", "tools"], "name": "x"}, "ja"),
    ("Liste ohne vision, aber andere Fähigkeit", {"faehigkeiten": ["text"], "name": "x"}, "nein"),
    ("nur Name sagt Vision", {"faehigkeiten": ["denken"], "name": "Sabi (Vision+Tools+Reasoning)"}, "ja"),
    ("nichts bekannt", {"faehigkeiten": [], "name": "irgendwas"}, "unbekannt"),
    ("kein Eintrag", None, "unbekannt"),
]
fehler = 0
for t, n, soll in fall:
    ist = m.bildsicht(n)
    print(("ok   " if ist == soll else "FEHLER ") + t + ("" if ist == soll else " – %s statt %s" % (ist, soll)))
    fehler += ist != soll
print("\n%d Fehler" % fehler if fehler else "\nalle ok")
sys.exit(1 if fehler else 0)
