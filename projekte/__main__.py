"""Kommandozeile für Projekte, Aufgaben und Kalender (docs/PROJEKTE.md, Abschnitt Kommandozeile).

    clau --projekte aufgabe_neu "Text" --prio 1 --frist 2026-12-22
    python3 -m projekte --hilfe

Pflichtparameter stehen der Reihe nach, die anderen als --name wert, Schalter wie --trotzdem ohne
Wert. `text` als - liest von der Standardeingabe. Fehler erscheinen als ein Satz auf stderr.
"""
import json
import os
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if REPO not in sys.path:
    sys.path.insert(0, REPO)

from projekte import Fehler, dienste  # noqa: E402


def hilfe():
    zeilen = ["clau --projekte <befehl> …   (auch: python3 -m projekte)", ""]
    for aktion in dienste.AKTIONEN:
        ruf = [aktion["name"]]
        ruf += ["<%s>" % p["name"] if p["pflicht"] else "[--%s]" % p["name"] for p in aktion["parameter"]]
        zeilen.append("%-44s %s" % (" ".join(ruf), aktion["beschreibung"]))
    zeilen += ["", "Jeder Befehl auch mit --json. Ein text als - kommt von der Standardeingabe.",
               "Ohne Befehl wird heute gezeigt, `menue` öffnet das Menü zum Ansehen und Ändern."]
    return "\n".join(zeilen)


def _werte(aktion, angaben):
    """Angaben der Kommandozeile in die Parameter der Aktion umwandeln."""
    parameter = {p["name"]: p for p in aktion["parameter"]}
    pflicht = [p["name"] for p in aktion["parameter"] if p["pflicht"]]
    werte, stelle, rest = {}, 0, list(angaben)
    while rest:
        angabe = rest.pop(0)
        if not angabe.startswith("--"):
            if stelle >= len(pflicht):
                raise Fehler("„%s“ gehört bei %s nicht zu einem Parameter. --hilfe zeigt den Aufruf."
                             % (angabe, aktion["name"]))
            werte[pflicht[stelle]] = angabe
            stelle += 1
            continue
        name, gleich, wert = angabe[2:].partition("=")
        p = parameter.get(name)
        if p is None:
            raise Fehler("Den Parameter „--%s“ gibt es bei %s nicht." % (name, aktion["name"]))
        if p["typ"] == dienste.BOOL and not gleich:
            werte[name] = True
            continue
        if not gleich:
            if not rest:
                raise Fehler("Nach --%s fehlt ein Wert." % name)
            wert = rest.pop(0)
        werte[name] = wert
    for name, wert in werte.items():
        if name == "text" and wert == "-":
            werte[name] = sys.stdin.read().rstrip("\n")
    return werte


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    als_json = "--json" in argv
    argv = [a for a in argv if a != "--json"]
    try:
        if argv and argv[0] in ("-h", "--hilfe"):
            sys.stdout.write(hilfe() + "\n")
            return 0
        if argv == ["menue"]:
            from projekte import menue
            return menue.starten()
        if not argv:
            argv = ["heute"]
        if argv[0].startswith("-"):
            raise Fehler("Es fehlt der Befehl. --hilfe zeigt alle Befehle.")
        aktion = dienste.aktion(argv[0])
        ergebnis = dienste.ausfuehren(aktion["name"], _werte(aktion, argv[1:]))
    except Fehler as e:
        sys.stderr.write("%s\n" % e)
        return 1
    if als_json:
        sys.stdout.write(json.dumps(ergebnis, ensure_ascii=False) + "\n")
        return 0
    if "prompt" in ergebnis:                 # prompt: der volle Text nach stdout, die Zusammenfassung nach stderr
        voll = ergebnis["prompt"]
        sys.stdout.write(voll if voll.endswith("\n") else voll + "\n")
        sys.stderr.write(ergebnis["text"] + "\n")
    else:
        sys.stdout.write(ergebnis["text"] + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
