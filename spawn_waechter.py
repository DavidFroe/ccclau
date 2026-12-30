#!/usr/bin/env python3
"""spawn_waechter.py – passt auf eine Spawn-Sitzung auf und meldet dem Master, wenn etwas nicht stimmt.

  spawn_waechter.py <tmux-name> [--grenze N] [--aktion pausieren|beenden] [--takt SEK]

Läuft abgekoppelt neben jedem `clau --spawn`, solange die tmux-Sitzung lebt.

Eingreifen bei Schleife: steht derselbe Werkzeugaufruf N-mal in Folge im Verlauf (schleife.erkennen, Grenze Standard 15,
CLAU_SCHLEIFE_STOPP; 0 = aus), wird die Sitzung pausiert (Esc) oder beendet (CLAU_SCHLEIFE_AKTION=beenden). Markierung
~/.cache/clau/tmux/<tmux-name>.schleife; das Panel zeigt „Schleife N× – angehalten“.

Melden per A2A an den Master (je Ereignis genau einmal, Dedup-Datei <tmux-name>.gemeldet):
  - schleife      – Schleife erkannt (und angehalten/beendet)
  - stillstand    – Sitzung tut nichts mehr (still_min über der Panel-Schwelle, keine laufende Anfrage)
  - budget        – Budget erschöpft (QuiteQue hat mit 403 gesperrt)
  - abbruch       – Sitzung ist weg, ohne die Aufgabe fertig gestellt zu haben
Empfänger: die Eltern-Sitzung (<tmux-name>.eltern → dort registrierter Agent), sonst „master“. Tote Fenster („Claude Code beendet (Exit N)“) schliesst der Wächter nach CLAU_SPAWN_TOT_MIN Minuten (Standard 10; 0 = nie).
Abstellbar mit
CLAU_WAECHTER_MELDEN=0; Empfänger erzwungen mit CLAU_WAECHTER_AN=<name>. Eine fehlende A2A-Einrichtung bringt den Wächter nie zu Fall."""
import json
import os
import re
import subprocess
import sys
import time

HIER = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HIER)
CACHE = os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache")
TMUXDIR = os.path.join(CACHE, "clau", "tmux")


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


def gemeldet_pfad(tn):
    return os.path.join(TMUXDIR, tn + ".gemeldet")


def _gemeldete(tn):
    try:
        with open(gemeldet_pfad(tn), encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _markiere_gemeldet(tn, ereignis):
    os.makedirs(TMUXDIR, exist_ok=True)
    d = _gemeldete(tn)
    d[ereignis] = int(time.time())
    tmp = gemeldet_pfad(tn) + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(d, f)
    os.replace(tmp, gemeldet_pfad(tn))


def _eltern_name(tn):
    try:
        with open(os.path.join(TMUXDIR, tn + ".eltern"), encoding="utf-8") as f:
            e = f.read().strip()
        return e if re.fullmatch(r"clau-[A-Za-z0-9_-]+", e) else ""
    except OSError:
        return ""


def _empfaenger(tn):
    """Wer bekommt die Meldung? Erstens CLAU_WAECHTER_AN, zweitens ein auf der Eltern-Sitzung registrierter Agent, sonst „master“."""
    try:
        import a2a_store as st
    except Exception:
        return None
    an = os.environ.get("CLAU_WAECHTER_AN")
    if an:
        return an if st.agent(an) else None
    el = _eltern_name(tn)
    if el:
        try:                                    # aktive Pane der Eltern-Sitzung (Form %<id>) → dort registrierter Agent
            r = _tmux("display-message", "-p", "-t", "=" + el, "#D")
            pane = (r.stdout or "").strip()
            if re.fullmatch(r"%[0-9]+", pane):
                for a in st.agenten():
                    if a.get("tmux_pane") == pane and st.agent(a["name"]):
                        return a["name"]
        except Exception:
            pass
    return "master" if st.agent("master") else None


def _sitzungsname(tn):
    """Anzeigename der Sitzung (Datei <tn>.name), sonst der tmux-Name."""
    try:
        with open(os.path.join(TMUXDIR, tn + ".name"), encoding="utf-8") as f:
            n = f.read().strip()
        return n or tn
    except OSError:
        return tn


def melden(tn, ereignis, text):
    """Meldung an den Master, je Ereignis höchstens einmal. Gibt True zurück, wenn tatsächlich gesendet wurde."""
    if os.environ.get("CLAU_WAECHTER_MELDEN", "1") == "0":
        return False
    if ereignis in _gemeldete(tn):
        return False
    an = _empfaenger(tn)
    if not an:
        return False
    try:
        import a2a_store as st
        von = "waechter-" + tn[5:]
        try:
            von = st.anmelden(von, "Spawn-Wächter", "waechter", "", "", "", pid=os.getppid(), pid2=os.getpid())
        except Exception:
            pass
        st.senden(von, an, ("[%s] %s" % (_sitzungsname(tn), text))[:1500])
    except Exception:
        return False
    _markiere_gemeldet(tn, ereignis)
    return True


def _stillstand(tn):
    """True, wenn die Sitzung stillsteht (über der Panel-Schwelle) und nicht wegen einer Schleife schon angehalten wurde."""
    if marke_lesen(tn):                         # Schleife: schon gemeldet, kein zusätzliches „steht“
        return False
    try:
        import clau_fortschritt as cf
        m = cf.still_min(tn)
        return m is not None and m >= cf._still_schwelle()
    except Exception:
        return False


def _budget_erschoepft(tn):
    try:
        import spawn_auswertung as sa
        b = sa.budget_lesen(tn)
        return bool(b) and b.get("zustand") == "erschoepft"
    except Exception:
        return False


def _fenster_tot(tn):
    """Zeigt das Fenster nur noch „Claude Code beendet (Exit N)“ (Absturz, wartet auf Enter/q)?"""
    r = _tmux("capture-pane", "-p", "-t", "=" + tn + ":")
    zeilen = [z for z in (r.stdout or "").splitlines() if z.strip()]
    return r.returncode == 0 and any("beendet (Exit " in z for z in zeilen[-4:])


def tote_aufraeumen(tn, seit, jetzt, ttl_min):
    """Tote Sitzung nach ttl_min Minuten schliessen (sonst bliebe sie tagelang als „fehler“ im Panel).
    seit = Zeitpunkt, ab dem das Fenster tot ist (oder None). Rückgabe (neues seit, geschlossen?)."""
    if ttl_min <= 0 or not _fenster_tot(tn):
        return None, False
    if seit is None:
        return jetzt, False
    if jetzt - seit >= ttl_min * 60:
        _tmux("kill-session", "-t", "=" + tn)
        return seit, True
    return seit, False


def pruefen(tn, grenze, aktion):
    """Ein Durchgang der Schleifenprüfung: True, wenn eingegriffen wurde."""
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
    try:
        os.remove(marke_pfad(tn))
    except OSError:
        pass
    try:
        os.remove(gemeldet_pfad(tn))
    except OSError:
        pass
    meldungen = os.environ.get("CLAU_WAECHTER_MELDEN", "1") != "0"
    wir_beendeten = False
    eingegriffen = False
    # Schleifengrenze 0 heißt „Schleifen-Aktion aus“, Melden und die anderen Prüfungen laufen trotzdem weiter.
    schleife_an = grenze > 0 and aktion in ("pausieren", "beenden")
    tot_seit = None
    try:
        ttl = float(os.environ.get("CLAU_SPAWN_TOT_MIN", "10"))
    except ValueError:
        ttl = 10.0
    while _tmux("has-session", "-t", "=" + tn).returncode == 0:
        try:
            tot_seit, zu = tote_aufraeumen(tn, tot_seit, time.time(), ttl)
            if zu:
                break
            if schleife_an and not eingegriffen and pruefen(tn, grenze, aktion):
                eingegriffen = True
                m = marke_lesen(tn) or {}
                was = "beendet" if aktion == "beenden" else "angehalten (Esc)"
                melden(tn, "schleife", "Steckt in einer Schleife (%s %d× in Folge) und wurde %s. Eingreifen nötig."
                       % (m.get("name") or "Werkzeug", m.get("n", grenze), was))
                if aktion == "beenden":
                    wir_beendeten = True
                    break
            elif meldungen and _stillstand(tn):
                melden(tn, "stillstand", "Tut nichts mehr (keine laufende Anfrage, steht über der Stillstands-Schwelle). "
                       "Läuft noch oder wartet es auf etwas?")
            elif meldungen and _budget_erschoepft(tn):
                melden(tn, "budget", "Budget erschöpft – QuiteQue hat gesperrt. Mit clau --spawn-budget %s --usd N "
                       "kannst du nachgeben und es weitersenden." % tn)
        except Exception:
            pass
        time.sleep(takt)
    # Sitzung ist weg: Abbruch melden, außer wir haben selbst beendet (Schleife) oder die Aufgabe war fertig.
    if meldungen and not wir_beendeten:
        try:
            import spawn_auswertung as sa
            status = sa.sitzung(tn).get("status")
            if status != "fertig":
                melden(tn, "abbruch", "Sitzung ist beendet, ohne fertig zu sein (Status: %s). Ergebnis prüfen: "
                       "clau --spawn-result %s" % (status, tn))
        except Exception:
            pass
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
