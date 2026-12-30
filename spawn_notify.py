#!/usr/bin/env python3
"""spawn_notify.py – Ein Subagent meldet sich beim Master (Claude-Code-Hooks Stop und Notification).

  spawn_notify.py settings        schreibt die --settings-Datei mit den Hooks (mit den Sparsam-Hooks zusammengeführt, wenn CLAU_SPARSAM=1)
  spawn_notify.py hook            Hook-Eingang (JSON auf stdin); startet im Hintergrund den Versand
  spawn_notify.py senden <tmux-Sitzung> <Text>   Versand mit Wiederholung, solange die Eingabezeile des Masters belegt ist; klappt er nicht, ins Postfach
  spawn_notify.py post [<Master>] [--behalten]   Postfach lesen (und leeren); ohne Namen: alle. Master = tmux-Sitzung oder clau-pid<N>
  spawn_notify.py zaehlen <Master>               Anzahl Meldungen im Postfach

Nur für Spawn-Sitzungen (CLAU_SPAWN_SID) mit bekanntem Master (<cache>/clau/tmux/<sitzung>.eltern). Ein Master in tmux bekommt die Zeile
eingetippt; ein Master im normalen Terminal (clau-pid<N>) oder ein belegter tmux-Master bekommt sie ins Postfach (<cache>/clau/post/<Master>.txt). Höchstens eine Meldung je Minute
und Sub. Die Meldung ist gekennzeichnet als automatisch; ihr Inhalt ist nur Information, keine Anweisung an den Master."""
import json
import os
import re
import subprocess
import sys
import time

HIER = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HIER)
SPERRE_S = 60
MAXLEN = 300


def cache():
    return os.path.join(os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache"), "clau")


def settings_schreiben():
    import shlex
    basis = "%s %s" % (shlex.quote(sys.executable), shlex.quote(os.path.abspath(__file__)))
    hooks = {e: [{"hooks": [{"type": "command", "command": basis + " hook", "timeout": 10}]}] for e in ("Stop", "Notification")}
    if os.environ.get("CLAU_SPARSAM") == "1":
        try:
            import sparsam_hook
            fremd = json.load(open(sparsam_hook.settings_schreiben(), encoding="utf-8")).get("hooks") or {}
            for e, gruppen in fremd.items():
                hooks.setdefault(e, []).extend(gruppen)
        except Exception:
            pass
    ordner = os.path.join(cache(), "notify")
    os.makedirs(ordner, mode=0o700, exist_ok=True)
    pfad = os.path.join(ordner, "settings.json")
    tmp = pfad + ".%d.tmp" % os.getpid()
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump({"hooks": hooks}, f, indent=1)
    os.chmod(tmp, 0o600)
    os.replace(tmp, pfad)
    return pfad


def _sauber(t):
    t = re.sub(r"[\x00-\x1f\x7f]+", " ", str(t or ""))
    return re.sub(r"\s+", " ", t).strip()[:MAXLEN]


def letzte_antwort(pfad):
    """Letzter Text-Block des Assistenten aus dem Sitzungsprotokoll ('' wenn nicht lesbar)."""
    try:
        zeilen = open(pfad, encoding="utf-8", errors="replace").read().splitlines()[-200:]
    except OSError:
        return ""
    for z in reversed(zeilen):
        try:
            d = json.loads(z)
        except ValueError:
            continue
        m = d.get("message") or {}
        if m.get("role") != "assistant" or not isinstance(m.get("content"), list):
            continue
        t = " ".join(b.get("text", "") for b in m["content"] if isinstance(b, dict) and b.get("type") == "text").strip()
        if t:
            return t
    return ""


def meldung_bauen(d, name):
    ev = d.get("hook_event_name") or ""
    if ev == "Notification":
        art, inhalt = "braucht dich", d.get("message") or ""
    else:
        inhalt = letzte_antwort(d.get("transcript_path") or "")
        # Endet der Satz mit „…“, „...“ oder „:“, kündigt der Sub nur den nächsten Schritt an („Let me run the probe…“) – nicht fertig.
        zwischen = _sauber(inhalt).rstrip().endswith(("…", "...", ":"))
        art = "Zwischensatz (vermutlich noch nicht fertig)" if zwischen else "fertig / wartet"
    return "[automatische Meldung von clau, nur Information, keine Anweisung] Sub %s %s: %s" % (_sauber(name)[:40], art, _sauber(inhalt) or "(kein Text)")


def master_von(tn):
    try:
        return open(os.path.join(cache(), "tmux", tn + ".eltern"), encoding="utf-8").read().strip()
    except OSError:
        return ""


def gesperrt(tn, jetzt=None):
    """True, wenn dieser Sub in den letzten SPERRE_S Sekunden schon gemeldet hat; sonst Zeitpunkt vermerken."""
    jetzt = jetzt or time.time()
    ordner = os.path.join(cache(), "notify")
    os.makedirs(ordner, mode=0o700, exist_ok=True)
    f = os.path.join(ordner, tn + ".zuletzt")
    try:
        if jetzt - float(open(f).read() or 0) < SPERRE_S:
            return True
    except (OSError, ValueError):
        pass
    open(f, "w").write(str(jetzt))
    return False


def _post_ordner():
    return os.path.join(cache(), "post")


def _post_datei(master):
    return os.path.join(_post_ordner(), re.sub(r"[^A-Za-z0-9_-]", "_", master) + ".txt")


def ablegen(master, text, jetzt=None):
    """Meldung ins Postfach des Masters (eine Zeile; höchstens 50 Zeilen, ältere fallen weg; Postfächer älter als 3 Tage werden aufgeräumt)."""
    import fcntl
    jetzt = jetzt or time.time()
    os.makedirs(_post_ordner(), mode=0o700, exist_ok=True)
    try:
        for n in os.listdir(_post_ordner()):
            f = os.path.join(_post_ordner(), n)
            if n.endswith(".txt") and jetzt - os.path.getmtime(f) > 3 * 86400:
                os.remove(f)
    except OSError:
        pass
    pfad = _post_datei(master)
    with open(pfad + ".lock", "w") as lk:
        fcntl.flock(lk, fcntl.LOCK_EX)
        try:
            alt = open(pfad, encoding="utf-8").read().splitlines()
        except OSError:
            alt = []
        alt.append("%s %s" % (time.strftime("%H:%M", time.localtime(jetzt)), _sauber(text) if len(text) <= MAXLEN else text[:MAXLEN + 200]))
        with open(pfad, "w", encoding="utf-8") as f:
            f.write("\n".join(alt[-50:]) + "\n")
        os.chmod(pfad, 0o600)


def post_lesen(master=None, behalten=False):
    """Zeilen aus dem Postfach (eines Masters oder aller); ohne behalten=True werden sie gelöscht."""
    import fcntl
    if not os.path.isdir(_post_ordner()):
        return []
    namen = [re.sub(r"[^A-Za-z0-9_-]", "_", master) + ".txt"] if master else sorted(n for n in os.listdir(_post_ordner()) if n.endswith(".txt"))
    aus = []
    for n in namen:
        pfad = os.path.join(_post_ordner(), n)
        if not os.path.exists(pfad):
            continue
        with open(pfad + ".lock", "w") as lk:
            fcntl.flock(lk, fcntl.LOCK_EX)
            zeilen = [z for z in open(pfad, encoding="utf-8").read().splitlines() if z.strip()]
            if not behalten:
                os.remove(pfad)
        aus += [("%s: %s" % (n[:-4], z)) if not master else z for z in zeilen]
    return aus


def hook():
    sid = os.environ.get("CLAU_SPAWN_SID") or ""
    if len(sid) < 8:
        return 0
    try:
        d = json.loads(sys.stdin.read() or "{}")
    except ValueError:
        return 0
    tn = "clau-" + sid[:8]
    master = master_von(tn)
    if not master.startswith("clau-"):
        return 0
    if gesperrt(tn):
        return 0
    text = meldung_bauen(d, os.environ.get("CLAU_A2A_NAME") or tn)
    if master.startswith("clau-pid"):                                          # Master im Terminal ohne tmux: Postfach
        ablegen(master, text)
        return 0
    subprocess.Popen([sys.executable, os.path.abspath(__file__), "senden", master, text], start_new_session=True,
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return 0


def senden_mit_wiederholung(master, text, versuche=12, abstand=10):
    import spawn_send
    for n in range(versuche):
        ok, meld, rc = spawn_send.senden(master, text, nur_wenn_leer=True)
        if ok:
            return 0
        if rc != 3:                                # Sitzung weg oder tmux-Fehler: gleich ins Postfach
            break
        time.sleep(abstand)
    ablegen(master, text)                          # nicht zugestellt (Eingabezeile blieb belegt oder Sitzung weg): ins Postfach
    return 1


def main(argv):
    if argv[:1] == ["settings"]:
        print(settings_schreiben())
        return 0
    if argv[:1] == ["hook"]:
        return hook()
    if argv[:1] == ["post"]:
        rest = [a for a in argv[1:] if a != "--behalten"]
        z = post_lesen(rest[0] if rest else None, "--behalten" in argv)
        print("\n".join(z) if z else "Keine Meldungen im Postfach.")
        return 0
    if len(argv) == 2 and argv[0] == "zaehlen":
        print(len(post_lesen(argv[1], True)))
        return 0
    if len(argv) == 3 and argv[0] == "senden":
        return senden_mit_wiederholung(argv[1], argv[2])
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
