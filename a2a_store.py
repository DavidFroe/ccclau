#!/usr/bin/env python3
"""a2a_store.py — Postfach und Aufgabenspeicher für die Agent-zu-Agent-Kommunikation (A2A 1.0).

Der Master und die Subagenten (und die Subagenten untereinander) tauschen Aufgaben aus.
Datenformate folgen A2A 1.0 (a2a-protocol.org): Task, Message, Part, Artifact, AgentCard,
Zustände TASK_STATE_*. Gespeichert wird als Dateien (kein Hintergrunddienst nötig); der
HTTP-Zugang für fremde A2A-Clients ist a2a_server.py, die Werkzeuge für die Agenten a2a_mcp.py.

Verzeichnis: $CLAU_A2A_DIR, sonst ~/.local/state/clau/a2a (0700, Dateien 0600).
Nur Python-Standardbibliothek.

Schutzgrenzen (gegen Schleifen und Überflutung):
  Text höchstens 16 KB · 30 Sendungen je Absender und Minute · 50 offene Aufgaben je Empfänger
  · Kettentiefe (hops) höchstens 6 · Namen nur [A-Za-z0-9_-], 1–40 Zeichen.
"""
import contextlib
import json
import os
import re
import subprocess
import time
import uuid

PROTOKOLL = "1.0"
MAX_TEXT = 16 * 1024
MAX_PRO_MINUTE = 30
MAX_OFFEN = 50
MAX_HOPS = 6
NAME_RE = re.compile(r"^[A-Za-z0-9_-]{1,40}$")
TASK_ID_RE = re.compile(r"^[A-Za-z0-9_-]{8,64}$")

OFFEN = "TASK_STATE_SUBMITTED"
ARBEIT = "TASK_STATE_WORKING"
FRAGE = "TASK_STATE_INPUT_REQUIRED"
FERTIG = "TASK_STATE_COMPLETED"
FEHLER = "TASK_STATE_FAILED"
ABGEBROCHEN = "TASK_STATE_CANCELED"
ABGELEHNT = "TASK_STATE_REJECTED"
ENDZUSTAENDE = (FERTIG, FEHLER, ABGEBROCHEN, ABGELEHNT)
# Zustände, die ein Empfänger setzen darf (Kurzname → A2A-Zustand)
ANTWORT_ZUSTAND = {"arbeitet": ARBEIT, "frage": FRAGE, "fertig": FERTIG, "fehler": FEHLER, "abgelehnt": ABGELEHNT}


class A2AFehler(Exception):
    """Fachlicher Fehler; code = JSON-RPC-Code der A2A-Spezifikation (oder -32602 für falsche Angaben)."""
    def __init__(self, text, code=-32602):
        super().__init__(text)
        self.code = code


def verzeichnis():
    d = os.environ.get("CLAU_A2A_DIR")
    if not d:
        base = os.environ.get("XDG_STATE_HOME") or os.path.join(os.path.expanduser("~"), ".local", "state")
        d = os.path.join(base, "clau", "a2a")
    for sub in ("", "agenten", "aufgaben", "rate"):
        p = os.path.join(d, sub) if sub else d
        os.makedirs(p, mode=0o700, exist_ok=True)
    return d


def _jetzt():
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def _neue_id():
    return uuid.uuid4().hex


def _pruefe_name(n, was="Name"):
    if not isinstance(n, str) or not NAME_RE.match(n):
        raise A2AFehler("%s ungültig (erlaubt: Buchstaben, Ziffern, _ und -, höchstens 40 Zeichen)" % was)
    return n


def _pruefe_id(i):
    if not isinstance(i, str) or not TASK_ID_RE.match(i):
        raise A2AFehler("Aufgaben-ID ungültig")
    return i


@contextlib.contextmanager
def _sperre(d):
    """Einfache Sperrdatei (O_EXCL), plattformunabhängig; veraltete Sperren (>15 s) werden aufgebrochen."""
    pfad = os.path.join(d, ".sperre")
    ende = time.time() + 20
    while True:
        try:
            fd = os.open(pfad, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
            os.close(fd)
            break
        except FileExistsError:
            try:
                if time.time() - os.path.getmtime(pfad) > 15:
                    os.unlink(pfad)
                    continue
            except OSError:
                pass
            if time.time() > ende:
                raise A2AFehler("Postfach gesperrt, bitte erneut versuchen", -32603)
            time.sleep(0.05)
    try:
        yield
    finally:
        with contextlib.suppress(OSError):
            os.unlink(pfad)


def _lies(pfad, standard=None):
    try:
        with open(pfad, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return standard


def _schreib(pfad, daten):
    tmp = "%s.%d.tmp" % (pfad, os.getpid())
    fd = os.open(tmp, os.O_CREAT | os.O_WRONLY | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(daten, f, ensure_ascii=False)
    os.replace(tmp, pfad)


# ── Agenten ─────────────────────────────────────────────────────────────────

def _lebt(pid):
    """Läuft der Prozess? Über clau_plattform (unter Windows darf man dafür nicht os.kill(pid, 0) nehmen)."""
    if not pid:
        return False
    try:
        from clau_plattform import pid_alive
        return pid_alive(int(pid))
    except (OSError, ValueError, ImportError):
        return False


def _aktiv(a):
    """Lebt der Agent? Maßgeblich ist die Sitzung (pid, meist der Elternprozess des MCP-Servers) oder der MCP-Prozess (pid2)."""
    return bool(a) and (_lebt(a.get("pid")) or _lebt(a.get("pid2")))


def anmelden(name, beschreibung="", rolle="", modell="", tmux_socket="", tmux_pane="", pid=None, pid2=None):
    """Agent eintragen. Gehört der Name schon einer anderen lebenden Sitzung, wird -<4 Zeichen> angehängt;
    dieselbe Sitzung (gleiche pid) teilt sich den Namen, z. B. der A2A-MCP und der Spawn-MCP derselben Sitzung.
    Gibt den endgültigen Namen zurück."""
    _pruefe_name(name)
    d = verzeichnis()
    pid = int(pid or os.getpid())
    pid2 = int(pid2) if pid2 else None
    with _sperre(d):
        final = name
        for versuch in range(20):
            alt = _lies(os.path.join(d, "agenten", final + ".json"))
            if not alt or alt.get("pid") == pid or not _aktiv(alt):
                break
            final = "%s-%s" % (name[:34], uuid.uuid4().hex[:4])
        _schreib(os.path.join(d, "agenten", final + ".json"), {
            "name": final, "beschreibung": str(beschreibung)[:400], "rolle": str(rolle)[:60],
            "modell": str(modell)[:80], "tmux_socket": str(tmux_socket)[:300], "tmux_pane": str(tmux_pane)[:20],
            "pid": pid, "pid2": pid2, "seit": _jetzt(),
        })
    return final


def abmelden(name):
    d = verzeichnis()
    with contextlib.suppress(OSError):
        os.unlink(os.path.join(d, "agenten", _pruefe_name(name) + ".json"))


def agent(name):
    d = verzeichnis()
    a = _lies(os.path.join(d, "agenten", _pruefe_name(name) + ".json"))
    if a and not _aktiv(a):
        return None
    return a


def agenten():
    """Alle lebenden Agenten; tote Einträge werden entfernt."""
    d = verzeichnis()
    aus = []
    for fn in sorted(os.listdir(os.path.join(d, "agenten"))):
        if not fn.endswith(".json"):
            continue
        p = os.path.join(d, "agenten", fn)
        a = _lies(p)
        if not a:
            continue
        if _aktiv(a):
            aus.append(a)
        else:
            with contextlib.suppress(OSError):
                os.unlink(p)
    return aus


def agentenkarte(name, basis_url=""):
    """AgentCard nach A2A 1.0 (öffentlich, ohne Zugangsdaten)."""
    a = agent(name)
    if not a:
        raise A2AFehler("Agent unbekannt: %s" % name, -32001)
    url = (basis_url.rstrip("/") + "/agents/%s/a2a" % a["name"]) if basis_url else ""
    return {
        "name": a["name"],
        "description": a.get("beschreibung") or ("Agent %s (%s)" % (a["name"], a.get("rolle") or "ccclau-Sitzung")),
        "version": "1.0.0",
        "supportedInterfaces": [{"url": url, "protocolBinding": "JSONRPC", "protocolVersion": PROTOKOLL}] if url else [],
        "capabilities": {"streaming": False, "pushNotifications": False},
        "defaultInputModes": ["text/plain"],
        "defaultOutputModes": ["text/plain"],
        "skills": [{
            "id": "aufgabe",
            "name": a.get("rolle") or "Aufgaben bearbeiten",
            "description": a.get("beschreibung") or "Nimmt Textaufträge an und antwortet mit einem Ergebnis.",
            "tags": [t for t in ("ccclau", a.get("modell")) if t],
        }],
    }


# ── Aufgaben ────────────────────────────────────────────────────────────────

def _pfad(d, tid):
    return os.path.join(d, "aufgaben", _pruefe_id(tid) + ".json")


def _nachricht(rolle, text, von, task_id, context_id):
    return {"messageId": _neue_id(), "contextId": context_id, "taskId": task_id, "role": rolle,
            "parts": [{"text": text}], "metadata": {"von": von}}


def _text(text):
    if not isinstance(text, str) or not text.strip():
        raise A2AFehler("Text fehlt")
    if len(text.encode("utf-8")) > MAX_TEXT:
        raise A2AFehler("Text zu lang (höchstens %d KB)" % (MAX_TEXT // 1024))
    return text


def _rate(d, von):
    """Höchstens MAX_PRO_MINUTE Sendungen je Absender und Minute."""
    p = os.path.join(d, "rate", von + ".json")
    jetzt = time.time()
    liste = [t for t in (_lies(p, []) or []) if jetzt - t < 60]
    if len(liste) >= MAX_PRO_MINUTE:
        raise A2AFehler("Zu viele Nachrichten (höchstens %d pro Minute) – bitte warten" % MAX_PRO_MINUTE, -32603)
    liste.append(jetzt)
    _schreib(p, liste)


def _alle_aufgaben(d):
    for fn in os.listdir(os.path.join(d, "aufgaben")):
        if fn.endswith(".json"):
            t = _lies(os.path.join(d, "aufgaben", fn))
            if t:
                yield t


def senden(von, an, text, task_id=None, aus_aufgabe=None, context_id=None):
    """Nachricht an einen Agenten. Ohne task_id entsteht eine neue Aufgabe, mit task_id ein Folgetext
    (nur vom ursprünglichen Absender, nur bei nicht beendeter Aufgabe). aus_aufgabe: die Aufgabe, an der der
    Absender gerade arbeitet – zählt die Kettentiefe hoch (Schleifenschutz). Gibt (Task, Empfängername) zurück."""
    _pruefe_name(von, "Absender")
    _pruefe_name(an, "Empfänger")
    _text(text)
    d = verzeichnis()
    if von == an:
        raise A2AFehler("An sich selbst senden ist nicht erlaubt")
    with _sperre(d):
        if not agent(an):
            raise A2AFehler("Empfänger unbekannt oder nicht aktiv: %s (a2a_agenten zeigt die erreichbaren)" % an, -32001)
        _rate(d, von)
        if task_id:
            t = _lies(_pfad(d, task_id))
            if not t:
                raise A2AFehler("Aufgabe nicht gefunden", -32001)
            if t["metadata"]["von"] != von or t["metadata"]["an"] != an:
                raise A2AFehler("Folgetext nur vom Absender dieser Aufgabe an deren Empfänger", -32001)
            if t["status"]["state"] in ENDZUSTAENDE:
                raise A2AFehler("Aufgabe ist beendet (%s) – bitte eine neue Aufgabe senden" % t["status"]["state"], -32004)
        else:
            hops = 0
            if aus_aufgabe:
                eltern = _lies(_pfad(d, aus_aufgabe))
                if not eltern or von not in (eltern["metadata"]["an"], eltern["metadata"]["von"]):
                    raise A2AFehler("aus_aufgabe gehört nicht zu diesem Agenten")
                hops = int(eltern["metadata"].get("hops", 0)) + 1
                context_id = context_id or eltern["contextId"]
            if hops > MAX_HOPS:
                raise A2AFehler("Kettentiefe %d überschritten – Weitergabe gestoppt (mögliche Schleife)" % MAX_HOPS, -32603)
            offen = sum(1 for x in _alle_aufgaben(d)
                        if x["metadata"]["an"] == an and x["status"]["state"] not in ENDZUSTAENDE)
            if offen >= MAX_OFFEN:
                raise A2AFehler("%s hat schon %d offene Aufgaben" % (an, offen), -32603)
            tid = _neue_id()
            ctx = context_id or _neue_id()
            t = {"id": tid, "contextId": ctx, "status": {"state": OFFEN, "timestamp": _jetzt()},
                 "history": [], "artifacts": [], "metadata": {"von": von, "an": an, "hops": hops}}
        m = _nachricht("ROLE_USER", text, von, t["id"], t["contextId"])
        t["history"].append(m)
        t["status"] = {"state": OFFEN, "timestamp": _jetzt(), "message": m}
        _schreib(_pfad(d, t["id"]), t)
    anstossen(an, "Neue A2A-Aufgabe %s von %s. Mit a2a_posteingang lesen." % (t["id"][:8], von))
    return t


def posteingang(name, annehmen=True):
    """Offene Aufgaben für diesen Agenten (neueste zuletzt). Neue (SUBMITTED) wechseln beim Lesen auf WORKING."""
    _pruefe_name(name)
    d = verzeichnis()
    with _sperre(d):
        aus = []
        for t in _alle_aufgaben(d):
            if t["metadata"]["an"] != name or t["status"]["state"] in ENDZUSTAENDE:
                continue
            if t["status"]["state"] == OFFEN and annehmen:
                t["status"] = {"state": ARBEIT, "timestamp": _jetzt(), "message": t["status"].get("message")}
                _schreib(_pfad(d, t["id"]), t)
            aus.append(t)
    aus.sort(key=lambda x: x["status"]["timestamp"])
    return aus


def antworten(name, task_id, text, zustand="fertig"):
    """Der Empfänger meldet Zwischenstand, Rückfrage oder Ergebnis."""
    _pruefe_name(name)
    if zustand not in ANTWORT_ZUSTAND:
        raise A2AFehler("zustand: %s" % ", ".join(sorted(ANTWORT_ZUSTAND)))
    _text(text)
    d = verzeichnis()
    with _sperre(d):
        t = _lies(_pfad(d, task_id))
        if not t or t["metadata"]["an"] != name:
            raise A2AFehler("Aufgabe nicht gefunden (oder nicht an dich gerichtet)", -32001)
        if t["status"]["state"] in ENDZUSTAENDE:
            raise A2AFehler("Aufgabe ist schon beendet (%s)" % t["status"]["state"], -32004)
        z = ANTWORT_ZUSTAND[zustand]
        m = _nachricht("ROLE_AGENT", text, name, t["id"], t["contextId"])
        t["history"].append(m)
        t["status"] = {"state": z, "timestamp": _jetzt(), "message": m}
        if z == FERTIG:
            t["artifacts"].append({"artifactId": _neue_id(), "name": "ergebnis", "parts": [{"text": text}]})
        _schreib(_pfad(d, t["id"]), t)
    if z != ARBEIT:
        anstossen(t["metadata"]["von"], "A2A-Aufgabe %s: %s von %s. Mit a2a_aufgabe lesen." % (
            t["id"][:8], {FERTIG: "Ergebnis", FEHLER: "Fehler", FRAGE: "Rückfrage", ABGELEHNT: "Ablehnung"}[z], name))
    return t


def abbrechen(name, task_id):
    """Absender oder Empfänger beenden die Aufgabe."""
    _pruefe_name(name)
    d = verzeichnis()
    with _sperre(d):
        t = _lies(_pfad(d, task_id))
        if not t or name not in (t["metadata"]["von"], t["metadata"]["an"]):
            raise A2AFehler("Aufgabe nicht gefunden", -32001)
        if t["status"]["state"] in ENDZUSTAENDE:
            raise A2AFehler("Aufgabe ist schon beendet (%s)" % t["status"]["state"], -32002)
        t["status"] = {"state": ABGEBROCHEN, "timestamp": _jetzt()}
        _schreib(_pfad(d, t["id"]), t)
    gegenueber = t["metadata"]["an"] if name == t["metadata"]["von"] else t["metadata"]["von"]
    anstossen(gegenueber, "A2A-Aufgabe %s wurde von %s abgebrochen." % (t["id"][:8], name))
    return t


def aufgabe(task_id, name=None, history_length=None):
    """Aufgabe lesen; mit name nur, wenn dieser Agent beteiligt ist."""
    d = verzeichnis()
    t = _lies(_pfad(d, task_id))
    if not t or (name and name not in (t["metadata"]["von"], t["metadata"]["an"])):
        raise A2AFehler("Aufgabe nicht gefunden", -32001)
    if history_length is not None:
        t = dict(t)
        t["history"] = t["history"][-int(history_length):] if int(history_length) > 0 else []
    return t


def aufgaben(name, rolle="alle", zustand=None, context_id=None):
    """Aufgaben, an denen name beteiligt ist (rolle: gesendet|empfangen|alle)."""
    _pruefe_name(name)
    d = verzeichnis()
    aus = []
    for t in _alle_aufgaben(d):
        v, a = t["metadata"]["von"], t["metadata"]["an"]
        if not ((rolle in ("gesendet", "alle") and v == name) or (rolle in ("empfangen", "alle") and a == name)):
            continue
        if zustand and t["status"]["state"] != zustand:
            continue
        if context_id and t["contextId"] != context_id:
            continue
        aus.append(t)
    aus.sort(key=lambda x: x["status"]["timestamp"])
    return aus


def aufraeumen(tage=7):
    """Beendete Aufgaben, die älter als tage sind, löschen."""
    d = verzeichnis()
    grenze = time.time() - tage * 86400
    n = 0
    for fn in os.listdir(os.path.join(d, "aufgaben")):
        p = os.path.join(d, "aufgaben", fn)
        t = _lies(p)
        if t and t["status"]["state"] in ENDZUSTAENDE and os.path.getmtime(p) < grenze:
            with contextlib.suppress(OSError):
                os.unlink(p)
                n += 1
    return n


# ── Anstoß in die tmux-Sitzung des Empfängers ───────────────────────────────

def anstossen(name, text):
    """Eine feste Hinweiszeile in die tmux-Sitzung des Agenten tippen, damit er den Posteingang liest.
    In die Zeile gelangt nie Text eines anderen Agenten – nur Aufgaben-Kürzel und Namen (nach Namensregel).
    Abschaltbar mit CLAU_A2A_PING=0. Fehler werden still ignoriert."""
    if os.environ.get("CLAU_A2A_PING", "1") == "0":
        return False
    try:
        a = agent(name)
    except A2AFehler:
        return False
    if not a or not a.get("tmux_pane") or not re.match(r"^%[0-9]+$", a["tmux_pane"]):
        return False
    text = re.sub(r"[^A-Za-z0-9äöüÄÖÜß_ .:,()-]", "", text)[:200]
    cmd = ["tmux"]
    if a.get("tmux_socket"):
        cmd += ["-S", a["tmux_socket"]]
    try:
        subprocess.run(cmd + ["send-keys", "-t", a["tmux_pane"], "-l", "[" + text + "]"],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=5, check=True)
        subprocess.run(cmd + ["send-keys", "-t", a["tmux_pane"], "Enter"],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=5, check=True)
        return True
    except (OSError, subprocess.SubprocessError):
        return False
