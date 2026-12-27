#!/usr/bin/env python3
"""spawn_notify.py – Ein Subagent meldet sich beim Master (Claude-Code-Hooks Stop und Notification).

  spawn_notify.py settings        schreibt die --settings-Datei mit den Hooks (mit den Sparsam-Hooks zusammengeführt, wenn CLAU_SPARSAM=1)
  spawn_notify.py hook            Hook-Eingang (JSON auf stdin); startet im Hintergrund den Versand
  spawn_notify.py senden <tmux-Sitzung> <Text>   Versand mit Wiederholung, solange die Eingabezeile des Masters belegt ist

Nur für Spawn-Sitzungen (CLAU_SPAWN_SID) mit bekanntem Master (<cache>/clau/tmux/<sitzung>.eltern) in tmux. Höchstens eine Meldung je Minute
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
        art, inhalt = "fertig / wartet", letzte_antwort(d.get("transcript_path") or "")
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
    if not master.startswith("clau-") or master.startswith("clau-pid"):      # Master im Terminal ohne tmux kann nichts empfangen
        return 0
    if gesperrt(tn):
        return 0
    text = meldung_bauen(d, os.environ.get("CLAU_A2A_NAME") or tn)
    subprocess.Popen([sys.executable, os.path.abspath(__file__), "senden", master, text], start_new_session=True,
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return 0


def senden_mit_wiederholung(master, text, versuche=12, abstand=10):
    import spawn_send
    for n in range(versuche):
        ok, meld, rc = spawn_send.senden(master, text, nur_wenn_leer=True)
        if ok or rc != 3:
            return 0 if ok else 1
        time.sleep(abstand)
    return 1


def main(argv):
    if argv[:1] == ["settings"]:
        print(settings_schreiben())
        return 0
    if argv[:1] == ["hook"]:
        return hook()
    if len(argv) == 3 and argv[0] == "senden":
        return senden_mit_wiederholung(argv[1], argv[2])
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
