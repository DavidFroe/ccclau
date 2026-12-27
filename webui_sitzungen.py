#!/usr/bin/env python3
"""webui_sitzungen.py – Sitzungen in der Weboberfläche: auflisten, lesen, Text senden, Dateien annehmen.

Reine Logik ohne HTTP (clau_webui.py ruft sie auf). Nur clau-tmux-Sitzungen (Name clau-<id>), nie fremde tmux-Sitzungen.
Eingehende Dateien landen unter <cache>/clau/eingang/<Sitzung>/ (nur dieser Benutzer lesbar), nie im Projektordner."""
import json
import os
import re
import subprocess
import sys
import time
from urllib.parse import unquote

HIER = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HIER)
NAME_RE = re.compile(r"^clau-[A-Za-z0-9_-]{1,60}$")
MAX_TEXT = 8000
MAX_DATEI = 25 * 1024 * 1024
LESEN_MAX_ZEILEN = 200
_cache = {"t": 0.0, "d": []}


def _cachedir():
    return os.path.join(os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache"), "clau")


def _tmux(*a, eingabe=None):
    env = {k: v for k, v in os.environ.items() if k not in ("TMUX", "TMUX_PANE")}
    return subprocess.run(["tmux", *a], input=eingabe, text=True, capture_output=True, env=env, timeout=15)


def liste(frisch=False):
    """Sitzungen als Liste von Wörterbüchern (tmux, zustand, name, fortschritt, still_min, eltern …); 3 s zwischengespeichert."""
    if not frisch and time.time() - _cache["t"] < 3:
        return _cache["d"]
    env = dict(os.environ, CLAU_UPDATE_CHECK="0")
    try:
        r = subprocess.run(["bash", os.path.join(HIER, "clau.sh"), "--spawn-list", "--json"], env=env, capture_output=True, text=True, timeout=30)
        d = json.loads(r.stdout or "[]")
        d = [x for x in d if isinstance(x, dict) and NAME_RE.match(str(x.get("tmux") or ""))]
    except (OSError, ValueError, subprocess.SubprocessError):
        d = []
    _cache.update(t=time.time(), d=d)
    return d


def bekannt(tn):
    """True, wenn tn eine laufende clau-tmux-Sitzung ist (Namen aus der Anfrage nie ungeprüft an tmux geben)."""
    if not NAME_RE.match(tn or ""):
        return False
    r = _tmux("list-sessions", "-F", "#{session_name}")
    return r.returncode == 0 and tn in r.stdout.split()


def lesen(tn, zeilen=40):
    """Sichtbarer Text der Sitzung (letzte Zeilen, ohne Steuerzeichen) oder None."""
    if not bekannt(tn):
        return None
    n = max(5, min(LESEN_MAX_ZEILEN, int(zeilen or 40)))
    r = _tmux("capture-pane", "-p", "-t", "=" + tn + ":", "-S", str(-n * 2))
    if r.returncode != 0:
        return None
    z = [re.sub(r"[\x00-\x08\x0b-\x1f\x7f]", "", l.rstrip()) for l in r.stdout.splitlines()]
    while z and not z[-1].strip():
        z.pop()
    return "\n".join(z[-n:])[-12000:]


def senden(tn, text):
    """-> (ok, Meldung). Text über spawn_send (Paste, Enter, Eingabezeile prüfen)."""
    text = str(text or "").strip()
    if not text:
        return False, "leerer Text"
    if len(text) > MAX_TEXT:
        return False, "Text zu lang (höchstens %d Zeichen)" % MAX_TEXT
    if not bekannt(tn):
        return False, "Sitzung nicht gefunden"
    import spawn_send
    ok, meld, _rc = spawn_send.senden(tn, text)
    return ok, meld


def dateiname_sauber(roh):
    n = os.path.basename(unquote(str(roh or "")).replace("\\", "/"))
    n = re.sub(r"[^A-Za-z0-9._-]+", "_", n).lstrip(".")
    base, ext = os.path.splitext(n)
    return (base[:60] or "datei") + ext[:12]


def datei_speichern(tn, roh_name, quelle, laenge):
    """Datei aus dem Strom `quelle` (read(n)) ablegen -> (Pfad, Fehlertext). laenge = Content-Length (Pflicht, ≤ MAX_DATEI)."""
    if not bekannt(tn):
        return None, "Sitzung nicht gefunden"
    if laenge <= 0:
        return None, "leere Datei"
    if laenge > MAX_DATEI:
        return None, "Datei zu groß (höchstens %d MB)" % (MAX_DATEI // 1048576)
    ordner = os.path.join(_cachedir(), "eingang", tn)
    os.makedirs(ordner, mode=0o700, exist_ok=True)
    pfad = os.path.join(ordner, "%s-%s" % (time.strftime("%Y%m%d-%H%M%S"), dateiname_sauber(roh_name)))
    rest = laenge
    with open(pfad, "wb") as f:
        while rest > 0:
            b = quelle.read(min(65536, rest))
            if not b:
                break
            f.write(b)
            rest -= len(b)
    if rest > 0:
        os.remove(pfad)
        return None, "Übertragung abgebrochen"
    os.chmod(pfad, 0o600)
    return pfad, ""


def datei_melden(tn, pfad, text=""):
    """Der Sitzung sagen, wo die Datei liegt (der Agent liest sie mit seinen Werkzeugen)."""
    gr = os.path.getsize(pfad)
    satz = "Der Nutzer hat dir per Weboberfläche eine Datei geschickt: %s (%d Bytes)." % (pfad, gr)
    if str(text or "").strip():
        satz += " Dazu: " + str(text).strip()[:1000]
    return senden(tn, satz)
