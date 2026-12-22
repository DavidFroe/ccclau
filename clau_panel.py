#!/usr/bin/env python3
"""clau_panel.py – zeichnet die Tabelle des Panels (clau --panel) und die Zeilen von --spawn-list. Reine Anzeige.

Aufbau (Masternummer links, Subs ohne Nummer, die Baumlinie läuft durchgehend bis zum nächsten Master):
  Nr  Name             Status           RAM   Zeit    Modell   Ordner
  1   katzenspiel      fertig           141M  32m     sonnet   ~
      ├─hausauswahl-A  arbeitet         94M   30m     owl:129  …dev/workers/hausauswahl
      │    Stufe A/2 ▓▓░░░░░░ 20% (auto)
      └    ○ B … – offen
Eingabe (stdin, TSV, eine Zeile je Eintrag):
  T  tmux  tiefe  letzt  zustand  name  ram  sekunden  modell  ordner      tmux-Sitzung (tiefe 0 = Master, 1 = Sub)
  O  -     0      0      zustand  name  ram  sekunden  modell  ordner      Lauf ohne tmux
  P  -     0      0      zustand  name  ram  sekunden  modell  ordner      pi-Subagent
  H  text                                                                 Zwischenüberschrift
Farben (ANSI): Status, RAM und Zeit; NO_COLOR=1 schaltet sie ab. Ausgabe: fertige Zeilen, ohne Zeilenende-Steuerung."""
import os
import re
import sys

HIER = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HIER)

R = "\033[0m"
FARBE = {"gruen": "\033[32m", "gelb": "\033[33m", "rot": "\033[31m", "grau": "\033[90m", "cyan": "\033[36m", "fett": "\033[1m"}


def dauer(s):
    s = max(0, int(s))
    d, s = divmod(s, 86400)
    h, s = divmod(s, 3600)
    m = s // 60
    return "%dd%02dh" % (d, h) if d else ("%dh%02dm" % (h, m) if h else "%dm" % m)


def status_farbe(w):
    w = w.lower()
    if any(x in w for x in ("rot", "fehler", "schleife", "steht", "angehalten", "abgebrochen")):
        return "rot"
    if any(x in w for x in ("wartet", "auto-weiter", "queue")):
        return "gelb"
    if w.startswith("arbeitet") or w.startswith("laeuft") or w.startswith("läuft"):
        return "gruen"
    if w.startswith("bereit"):
        return "cyan"
    return "grau"          # fertig, ruht, ?


def ram_farbe(t):
    m = re.fullmatch(r"([0-9.]+)\s*([KMG])", t.strip())
    if not m:
        return None
    mb = float(m.group(1)) * {"K": 1 / 1024, "M": 1, "G": 1024}[m.group(2)]
    return "rot" if mb >= 600 else "gelb" if mb >= 300 else "gruen"


def zeit_farbe(sek):
    return "gruen" if sek < 3600 else "gelb" if sek < 12 * 3600 else "rot"


ZEIT_KLAMMER = re.compile(r"\[(\d+[dhm][0-9dhm]*)\]")


def stufe_zeile_farbig(z, farbe=True):
    """Stufenzeile einfärben (nach Symbol); die Zeit in [..] wird ab einer Stunde rot, darunter bleibt sie in der Zeilenfarbe."""
    sf = stufe_farbe(z)
    if not farbe or not sf:
        return z
    basis = FARBE[sf]

    def ersetze(m):
        rot = ("h" in m.group(1)) or ("d" in m.group(1))
        return (R + FARBE["rot"] + m.group(0) + R + basis) if rot else m.group(0)
    return basis + ZEIT_KLAMMER.sub(ersetze, z) + R


def stufe_farbe(zeile):
    return {"✓": "gruen", "▶": "cyan", "⏸": "gelb", "✗": "rot", "■": "rot", "○": "grau"}.get(zeile[:1])


_PHASEN = {}


def phase_text(tn):
    """Phase + Tempo aus dem Proxy-Status der Sitzung, z. B. 'streamt 340T 17/s', 'prefill 2s', 'denkt 1.5kT 25/s'; '' wenn nichts bekannt/ruhend.
    Der Proxy-Status wird je Prozess nur einmal gelesen."""
    try:
        import clau_fortschritt as cf
        import clau_phase
        if not _PHASEN:
            st = clau_phase.alle_status()
            _PHASEN.update(st=st, ph=clau_phase.phasen(st, clau_phase.queue_info()))
        ph, st = _PHASEN["ph"], _PHASEN["st"]
        sid = cf.finde(tn)[0]
        if sid not in ph:                                   # Sitzung ohne Verlaufsdatei: volle ID über den Proxy-Status suchen
            sid = next((x for x in ph if x.startswith(tn.replace("clau-", ""))), sid)
        if sid not in ph:
            return ""
        t = (clau_phase.text(*ph[sid]) + clau_phase.tempo_text(*clau_phase.tempo(st.get(sid, {})))).strip()
        return "" if t in ("-", "ruht") else t
    except Exception:
        return ""


def zusatz_status(tn, zustand=""):
    """(Statuswort aus der Stufe oder '', Stufenzeilen, Modell, Schleife/steht-Zusatz) für eine tmux-Sitzung. Fehler → leere Werte."""
    wort, zl, modell, extra, fort = "", [], "", "", ""
    teile = []
    try:
        import stufen
        wort, zl = stufen.panel_info(tn)
    except Exception:
        pass
    try:
        import clau_fortschritt as cf
        modell = cf.modell(tn) or ""
        pt = phase_text(tn)
        if pt and not (wort and not wort.startswith("arbeitet")):      # wartet die Stufe auf Freigabe, ist die Phase der Anfrage unwichtig
            teile.append(pt)
        sl = cf.schleife_info(tn)
        stopp = cf.schleife_stopp(tn)
        if stopp:
            teile.append("↻ Schleife %d× – %s" % (stopp["n"], "beendet" if stopp.get("aktion") == "beenden" else "angehalten"))
        elif sl:
            teile.append("↻ Schleife %d×" % sl["n"])
        elif zustand.startswith(("arbeitet", "laeuft", "läuft")):      # "steht" nur bei laufenden Sitzungen, nicht bei fertigen/bereiten
            m = re.search(r"steht seit (\d+) min", cf.still_satz(tn))
            if m:
                teile.append("steht %s min" % m.group(1))
    except Exception:
        pass
    extra = " · ".join(teile)
    fort = ""
    if not zl:                                  # Stufen-Subs zeigen ihren Fortschritt in den Stufenzeilen
        try:
            import clau_fortschritt as cf
            r = cf.ermitteln(tn)
            fort = cf.zeile(r) if r else ""
        except Exception:
            fort = ""
    gesamt = None
    if zl:
        try:
            import stufen
            gesamt = stufen.laufzeit(tn)
        except Exception:
            gesamt = None
    return wort, zl, modell, extra, fort, gesamt


def tabelle(eintraege, farbe=True, zusatz=zusatz_status):
    """eintraege: Liste von Listen wie in der Eingabe. Gibt die Zeilen (Liste von str) zurück."""
    def f(farb, text):
        return (FARBE[farb] + text + R) if (farbe and farb) else text
    rows = []
    for e in eintraege:
        if e[0] == "H":
            rows.append(("H", e[1]))
            continue
        art, tn, tiefe, letzt, zustand, name, ram, sek, modell, ordner = (e + [""] * 10)[:10]
        tiefe, letzt = int(tiefe or 0), letzt == "1"
        wort, zl, m2, extra, fort, gesamt = ("", [], "", "", "", None)
        if art == "T":
            erg = tuple(zusatz(tn, zustand))
            erg = erg + ("",) * (5 - len(erg)) + ((None,) if len(erg) < 6 else ())
            wort, zl, m2, extra, fort, gesamt = erg[:6]
            if gesamt is not None:                      # Stufenauftrag: Zeit des ganzen Auftrags statt Alter der aktuellen Stufen-Sitzung
                sek = str(int(gesamt))
        status = wort or zustand
        if extra:
            status += " · " + extra
        rows.append(("E", art, tn, tiefe, letzt, name, status, ram, sek, modell or m2, ordner, zl, fort))
    eint = [r for r in rows if r[0] == "E"]
    nw = min(26, max([len(r[5]) + (2 if r[3] else 0) for r in eint] or [4]))
    nw = max(nw, 4)
    sw = max(6, min(36, max([len(r[6]) for r in eint] or [6])))
    mw = max(5, min(18, max([len(r[9]) for r in eint] or [5])))
    ow = 26
    mit_fort = any(r[12] for r in eint)          # Spalte "Fortschritt" nur, wenn irgendeine Sitzung einen hat
    kopf = "  %-3s %-*s %-*s %-5s %-7s %-*s %-*s%s" % ("Nr", nw, "Name", sw, "Status", "RAM", "Zeit", mw, "Modell", ow, "Ordner",
                                                   " Fortschritt" if mit_fort else "")
    aus = [f("fett", kopf)]
    nr = 0
    # Bloecke bestimmen: ein Master + seine Subs; die letzte Zeile des Blocks bekommt └
    ende = {}
    letzter_sub_idx = None
    for i, r in enumerate(rows):
        if r[0] == "E" and r[3] > 0:
            letzter_sub_idx = i
        if r[0] == "E" and r[3] == 0 or r[0] == "H":
            letzter_sub_idx = None
        ende[i] = letzter_sub_idx
    # letzte Zeile je Block = Zeile direkt vor dem nächsten Master/Heading/Ende, falls der Block Subs enthält
    ist_letzt = set()
    for i, r in enumerate(rows):
        if r[0] == "E" and r[3] > 0:
            nxt = rows[i + 1] if i + 1 < len(rows) else None
            # Stufenzeilen gehören zum Sub: letzte Zeile des Subs = Sub-Zeile oder letzte Stufenzeile
            weiter_sub = nxt is not None and nxt[0] == "E" and nxt[3] > 0
            if not weiter_sub:
                ist_letzt.add(i)
    for i, r in enumerate(rows):
        if r[0] == "H":
            aus.append("  " + r[1])
            continue
        _, art, tn, tiefe, letzt, name, status, ram, sek, modell, ordner, zl, fort = r
        d = ordner.replace(os.path.expanduser("~"), "~") if ordner else ""
        d = d if len(d) <= ow else "…" + d[-(ow - 1):]
        try:
            s_i = int(sek)
            zeit, zf = dauer(s_i), zeit_farbe(s_i)
        except ValueError:
            zeit, zf = "-", None
        if tiefe == 0:
            if art == "T":                      # nur tmux-Master tragen eine Nummer (Tasten 1-9 / x<Nr>)
                nr += 1
            nrs, nm = (str(nr) if art == "T" else "-"), name[:nw]
        else:
            nrs = ""
            nm = ("└─" if i in ist_letzt and not zl else "├─") + name
            nm = nm[:nw]
        rf = ram_farbe(ram or "")
        zeile = "  %-3s %-*s %s %s %s %-*.*s %-*s%s" % (
            nrs, nw, nm, f(status_farbe(status), "%-*.*s" % (sw, sw, status)), f(rf, "%-5.5s" % (ram or "-")),
            f(zf, "%-7.7s" % zeit), mw, mw, modell or "-", ow, d, (" " + fort) if (mit_fort and fort) else "")
        aus.append(zeile.rstrip())
        for k, z in enumerate(zl):
            letzte_zeile = (k == len(zl) - 1) and i in ist_letzt and tiefe > 0
            strich = "└" if letzte_zeile else ("│" if tiefe > 0 else " ")
            aus.append(("  %-3s %s    %s" % ("", strich, stufe_zeile_farbig(z, farbe) if k else z)).rstrip())
    return aus


def main(a):
    eint = [z.split("\t") for z in sys.stdin.read().split("\n") if z.strip()]
    farbe = not os.environ.get("NO_COLOR") and os.environ.get("CLAU_FARBE", "1") != "0"
    sys.stdout.write("\n".join(tabelle(eint, farbe)) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
