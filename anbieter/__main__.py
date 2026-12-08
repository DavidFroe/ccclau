"""CLI: python3 -m anbieter <befehl>

Anmelden/Verwalten (Phase 3/4b):
  anmelden <id> [--abo]      API-Key per getpass (Datei 600); --abo = Abo/OAuth
  abmelden <id>              Abo-Abmeldung (Token-Datei löschen)
  testen <id> [--modelle]    gesundheit() + Modellanzahl; --modelle übernimmt 20
  entfernen <id> [--ja]      Eintrag + Schlüsseldatei löschen
  liste                      angemeldete Anbieter (key/abo) mit Live-Status
  katalog [suchtext]         Katalog durchsuchen (78 Anbieter)

Register/Gateway (Phase 1):
  modelle                    Vereinigte Modell-IDs (id, anbieter, ctx, name)
  pruefen [id]               gesundheit() je Register-Anbieter (oder nur einem)
  verhalten <modell>         Wartezeiten, Wiederholungen, Slots, Temperatur je Modell und woher sie kommen
"""
import sys

from . import anmelden
from .register import Register


def _tabelle(kopfe, zeilen):
    breite = [max(len(str(z[i])) for z in [kopfe] + zeilen) for i in range(len(kopfe))]
    aus = "  ".join(str(k).ljust(b) for k, b in zip(kopfe, breite))
    print(aus)
    for z in zeilen:
        print("  ".join(str(v).ljust(b) for v, b in zip(z, breite)))


def main(argv):
    cmd = argv[1] if len(argv) > 1 else "liste"

    if cmd == "anmelden":
        if len(argv) < 3:
            print("anmelden erwartet: <id> [--abo]", file=sys.stderr)
            return 2
        return anmelden.anmelden(argv[2], abo="--abo" in argv)
    if cmd == "abmelden":
        if len(argv) < 3:
            print("abmelden erwartet: <id>", file=sys.stderr)
            return 2
        return anmelden.abmelden(argv[2])
    if cmd == "testen":
        if len(argv) < 3:
            print("testen erwartet: <id>", file=sys.stderr)
            return 2
        return anmelden.testen(argv[2], modelle="--modelle" in argv)
    if cmd == "entfernen":
        if len(argv) < 3:
            print("entfernen erwartet: <id>", file=sys.stderr)
            return 2
        return anmelden.entfernen(argv[2], ja="--ja" in argv)
    if cmd == "katalog":
        return anmelden.katalog_suche(argv[2] if len(argv) > 2 else "")
    if cmd == "liste":
        return anmelden.liste()

    # Phase-1-Befehle (Register/Gateway)
    r = Register()
    for w in r.warnungen:
        print(f"Warnung: {w}", file=sys.stderr)
    if cmd == "modelle":
        zeilen = [[m["id"], m["owned_by"], m["context_window"], m["name"]] for m in r.modelle()]
        _tabelle(["id", "anbieter", "ctx", "name"], zeilen)
    elif cmd == "pruefen":
        nur = argv[2] if len(argv) > 2 else None
        for a in r:
            if nur and a.id != nur:
                continue
            g = a.gesundheit()
            print(f"{a.id}\t{g.get('status')}\t{g.get('detail', '')}")
    elif cmd == "verhalten" and len(argv) > 2:
        werte, quellen, aid = r.verhalten(argv[2])
        print(f"Verhalten für {argv[2]} (Anbieter: {aid or 'unbekannt'}):")
        _tabelle(["feld", "wert", "quelle"], [[k, "–" if v in (None, "") else v, quellen[k]] for k, v in werte.items()])
    else:
        print(__doc__)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
