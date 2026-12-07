"""CLI: python3 -m anbieter liste|modelle|pruefen [id]

  liste            Tabelle der Anbieter (id, name, art, Fähigkeiten, #Modelle)
  modelle          Vereinigte Modell-IDs (id, anbieter, ctx, name)
  pruefen [id]     gesundheit() je Anbieter (oder nur einem)
"""
import sys

from .register import Register


def _tabelle(kopfe, zeilen):
    breite = [max(len(str(z[i])) for z in [kopfe] + zeilen) for i in range(len(kopfe))]
    aus = "  ".join(str(k).ljust(b) for k, b in zip(kopfe, breite))
    print(aus)
    for z in zeilen:
        print("  ".join(str(v).ljust(b) for v, b in zip(z, breite)))


def main(argv):
    cmd = argv[1] if len(argv) > 1 else "liste"
    r = Register()
    for w in r.warnungen:
        print(f"Warnung: {w}", file=sys.stderr)

    if cmd == "liste":
        zeilen = [[a.id, a.name, a.art, ",".join(sorted(a.faehigkeiten)), len(a.modelle())]
                  for a in r]
        _tabelle(["id", "name", "art", "fähigkeiten", "modelle"], zeilen)
    elif cmd == "modelle":
        zeilen = [[m["id"], m["owned_by"], m["context_window"], m["name"]] for m in r.modelle()]
        _tabelle(["id", "anbieter", "ctx", "name"], zeilen)
    elif cmd == "pruefen":
        nur = argv[2] if len(argv) > 2 else None
        for a in r:
            if nur and a.id != nur:
                continue
            g = a.gesundheit()
            print(f"{a.id}\t{g.get('status')}\t{g.get('detail', '')}")
    else:
        print(__doc__)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
