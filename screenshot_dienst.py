#!/usr/bin/env python3
"""screenshot_dienst.py – Screenshot-Werkzeug für Subagenten (clau --spawn --screenshot).

Läuft auf dem Rechner, NICHT in der Sandbox des Subagenten: ein kleiner MCP-Server (HTTP, nur 127.0.0.1, Adresse mit
Zufallsanteil) bietet das Werkzeug "screenshot" an. Es rendert eine HTML-Datei aus dem Arbeitsordner des Subagenten mit
chrome-headless-shell und liefert ein PNG als Bildblock zurück.

Sicherheit (der Seitencode ist fremder Code): Chrome läuft in einer eigenen systemd-Einheit (flüchtiger Benutzer ohne Rechte,
PrivateNetwork = kein Netz, /root und /home leer, Dateisystem nur lesbar, keine Capabilities, temporäres Profil). Gerendert wird
eine Kopie des Arbeitsordners (nur normale Dateien, keine Links), die als einziger Pfad sichtbar ist (file:///site/…).
Ressourcen: eine Aufnahme gleichzeitig über alle Spawns (Dateisperre), 30 s Zeitlimit, Speichergrenze 400 MB, höchstens N
Aufrufe je Lauf, bei zu wenig freiem Arbeitsspeicher wird abgelehnt statt den Rechner in den Engpass zu treiben.

Fehler der Seite werden mitgeliefert: Chrome schreibt Meldungen der Konsole (SyntaxError, geworfene Ausnahmen, console.error)
auf stderr. Ein SyntaxError lässt Chrome weiterlaufen – Exit 0, Bild wird geschrieben, die Seite bleibt aber leer. Deshalb
hängt der Dienst die Konsolenzeilen an die Antwort an und nennt beim Fehlschlag den Abbruchgrund aus Chromes Ausgabe.

  screenshot_dienst.py start <tmux-name> <ordner> [--max N]   startet den Dienst abgekoppelt, gibt die MCP-Adresse aus
  screenshot_dienst.py vision <modell-id>                     ja | nein | unbekannt (nach /v1/models)
  screenshot_dienst.py rendern <ordner> <pfad> [warte_ms] [breite] [hoehe] <ausgabe.png>   einmal rendern (zum Prüfen)
Umgebung: CLAU_CHROME_SHELL (Pfad zu chrome-headless-shell), CLAU_SCREENSHOT_MIN_MEM_MB (freier Speicher, Standard 250;
Alias CLAU_SHOT_MIN_MB), CLAU_SCREENSHOT_JS_MB (JS-Haus-Deckel, Standard 128), CLAU_SHOT_MEM (Speichergrenze, Standard 400M),
CLAU_SHOT_ZEIT (Sekunden, Standard 30)."""
import base64
import fcntl
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HIER = os.path.dirname(os.path.abspath(__file__))
CACHE = os.path.join(os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache"), "clau")
STATUSDIR = os.path.join(CACHE, "screenshot")
LOCKDATEI = os.path.join(CACHE, "screenshot.lock")
CHROME_STANDARD = ("/root/katze-dev/qa/node/browsers/chrome-headless-shell/linux-158.0.8127.88/"
                   "chrome-headless-shell-linux64/chrome-headless-shell")
MAX_KOPIE = 64 * 1024 * 1024          # Arbeitsordner-Kopie höchstens so groß
MAX_PNG = 8 * 1024 * 1024
SPERRE_WARTE_S = 20
TOOL = {
    "name": "screenshot",
    "description": ("Rendert eine HTML-Datei aus deinem Arbeitsordner (headless Chrome, WebGL über Software-Rendering, kein Netz) "
                    "und gibt das Bild zurück, damit du dein Ergebnis ansehen und nachbessern kannst. "
                    "Nur Dateien im Arbeitsordner; Aufrufe sind begrenzt."),
    "inputSchema": {"type": "object", "properties": {
        "pfad": {"type": "string", "description": "HTML-Datei relativ zum Arbeitsordner, z. B. index.html"},
        "warte_ms": {"type": "integer", "description": "Wartezeit vor der Aufnahme in ms (Standard 1500, höchstens 5000)"},
        "breite": {"type": "integer", "description": "Fensterbreite in Pixel (Standard 1280)"},
        "hoehe": {"type": "integer", "description": "Fensterhöhe in Pixel (Standard 800)"}},
        "required": ["pfad"]},
}


class Fehler(Exception):
    pass


def chrome_pfad():
    for p in (os.environ.get("CLAU_CHROME_SHELL"), CHROME_STANDARD, shutil.which("chrome-headless-shell")):
        if p and os.path.isfile(p) and os.access(p, os.X_OK):
            return p
    return None


def frei_mb():
    try:
        for z in open("/proc/meminfo"):
            if z.startswith("MemAvailable:"):
                return int(z.split()[1]) // 1024
    except (OSError, ValueError, IndexError):
        pass
    return 10 ** 6


def isolation_moeglich():
    return os.geteuid() == 0 and os.path.isdir("/run/systemd/system") and bool(shutil.which("systemd-run"))


def _zahl(v, standard, lo, hi):
    try:
        v = int(v)
    except (TypeError, ValueError):
        return standard
    return max(lo, min(hi, v))


def pfad_pruefen(ordner, pfad):
    """Relativer Pfad in den Arbeitsordner; Rückgabe (relativer sauberer Pfad). Alles andere → Fehler."""
    if not isinstance(pfad, str) or not pfad.strip() or "\x00" in pfad:
        raise Fehler("pfad fehlt")
    if os.path.isabs(pfad) or "://" in pfad:
        raise Fehler("pfad muss relativ zum Arbeitsordner sein (keine Adresse, kein absoluter Pfad)")
    wurzel = os.path.realpath(ordner)
    ziel = os.path.realpath(os.path.join(wurzel, pfad))
    if ziel != wurzel and not ziel.startswith(wurzel + os.sep):
        raise Fehler("pfad liegt außerhalb des Arbeitsordners")
    if not os.path.isfile(ziel):
        raise Fehler("Datei nicht gefunden: %s" % pfad)
    return os.path.relpath(ziel, wurzel)


def kopieren(ordner, ziel):
    """Kopie des Arbeitsordners: nur normale Dateien und Ordner (keine Links, keine Sonderdateien), mit Größenlimit."""
    gesamt = 0
    wurzel = os.path.realpath(ordner)
    for d, dirs, files in os.walk(wurzel, followlinks=False):
        dirs[:] = [x for x in dirs if x != ".git" and not os.path.islink(os.path.join(d, x))]
        rel = os.path.relpath(d, wurzel)
        os.makedirs(os.path.join(ziel, rel), exist_ok=True)
        for f in files:
            q = os.path.join(d, f)
            if os.path.islink(q) or not os.path.isfile(q):
                continue
            gesamt += os.path.getsize(q)
            if gesamt > MAX_KOPIE:
                raise Fehler("Arbeitsordner zu groß zum Rendern (über %d MB); lege die Seite in einen kleineren Ordner" % (MAX_KOPIE >> 20))
            shutil.copyfile(q, os.path.join(ziel, rel, f))
    for d, dirs, files in os.walk(ziel):                       # die flüchtige Einheit läuft unter fremder Benutzerkennung
        os.chmod(d, 0o755)
        for f in files:
            os.chmod(os.path.join(d, f), 0o644)


class Sperre:
    """Eine Aufnahme gleichzeitig über alle Spawns und alle Dienste (Dateisperre)."""
    def __enter__(self):
        os.makedirs(CACHE, exist_ok=True)
        self.f = open(LOCKDATEI, "a+")
        ende = time.time() + SPERRE_WARTE_S
        while True:
            try:
                fcntl.flock(self.f, fcntl.LOCK_EX | fcntl.LOCK_NB)
                return self
            except OSError:
                if time.time() > ende:
                    self.f.close()
                    raise Fehler("Ein anderer Screenshot läuft gerade (der Rechner hat wenig Arbeitsspeicher, es geht nur einer "
                                 "gleichzeitig). Versuche es in einigen Sekunden noch einmal.")
                time.sleep(0.3)

    def __exit__(self, *a):
        try:
            fcntl.flock(self.f, fcntl.LOCK_UN)
        finally:
            self.f.close()


def konsolenmeldungen(ausgabe, hoechstens=8):
    """Die Meldungen der Seite aus Chromes Ausgabe (stderr) ziehen.

    Chrome schreibt sie als  INFO:CONSOLE:<zeile> "<text>", source: <datei> (<zeile>)
    Ein SyntaxError oder eine geworfene Ausnahme laesst Chrome weiterlaufen: Exit 0,
    Bild wird geschrieben, die Seite bleibt aber leer. Ohne diese Zeilen sieht das
    Modell nur ein leeres Bild und raet, woran es liegt."""
    meldungen = []
    for z in (ausgabe or "").splitlines():
        m = re.search(r'INFO:CONSOLE:\d+\]\s*"(.*?)",\s*source:\s*(\S+)\s*\((\d+)\)', z)
        if not m:
            continue
        text = m.group(1).replace("\\n", " ").replace('\\"', '"').strip()
        datei = os.path.basename(m.group(2))
        meldungen.append("%s Zeile %s: %s" % (datei, m.group(3), text))
        if len(meldungen) >= hoechstens:
            break
    return meldungen


def chrome_grund(ausgabe):
    """Die eine wichtige Zeile aus Chromes Ausgabe, wenn kein Bild entstand.
    dbus/bluez/vaapi-Meldungen sind in der Sandbox normal und werden uebergangen."""
    wichtig = ("ERR_FILE_NOT_FOUND", "ERR_", "Unexpected renderer destruction",
               "Page load failed", "GPU state invalid", "Out of memory", "FATAL")
    for z in reversed((ausgabe or "").splitlines()):
        if any(w in z for w in wichtig):
            return z.split("] ", 1)[-1].strip()[:200]
    return ""


def rendern(ordner, pfad, warte_ms=1500, breite=1280, hoehe=800):
    """(PNG-Bytes, (breite, hoehe, warte_ms, rel), konsolenmeldungen). Wirft Fehler mit klarer Meldung."""
    rel = pfad_pruefen(ordner, pfad)
    warte_ms = _zahl(warte_ms, 1500, 0, 5000)
    breite, hoehe = _zahl(breite, 1280, 100, 2560), _zahl(hoehe, 800, 100, 2000)
    chrome = chrome_pfad()
    if not chrome:
        raise Fehler("chrome-headless-shell nicht gefunden (CLAU_CHROME_SHELL setzen)")
    if not isolation_moeglich():
        raise Fehler("Screenshots brauchen root und systemd (abgeschottete Einheit für den fremden Seitencode) – hier nicht vorhanden")
    zeit = _zahl(os.environ.get("CLAU_SHOT_ZEIT"), 30, 5, 120)
    mem = os.environ.get("CLAU_SHOT_MEM") or "400M"
    # Schwelle für freien Speicher: kleinste Rechner (1,8 GB) laufen mit mehreren Subagenten/Sandboxen schnell unter 400 MB.
    # Standard 250 MB; Chrome deckelt seinen JS-Haus zusätzlich (max-old-space-size), damit ein Lauf nicht alles frisst.
    mindest = _zahl(os.environ.get("CLAU_SCREENSHOT_MIN_MEM_MB") or os.environ.get("CLAU_SHOT_MIN_MB"), 250, 100, 100000)
    js_heap = _zahl(os.environ.get("CLAU_SCREENSHOT_JS_MB"), 128, 32, 2048)
    with Sperre():
        f = frei_mb()
        if f < mindest:
            raise Fehler("Zu wenig freier Arbeitsspeicher für Chrome (%d MB verfügbar, nötig %d MB). Der Screenshot wurde "
                         "abgelehnt, damit der Rechner nicht in den Speicherengpass läuft. Versuche es in etwa 30 Sekunden "
                         "noch einmal – meist geben andere Läufe oder pausierte Sitzungen dann Speicher frei." % (f, mindest))
        tmp = tempfile.mkdtemp(prefix="clau-shot.")
        try:
            os.chmod(tmp, 0o711)
            site, out = os.path.join(tmp, "site"), os.path.join(tmp, "out")
            os.mkdir(site)
            os.mkdir(out)
            os.chmod(out, 0o777)
            kopieren(ordner, site)
            os.chmod(site, 0o755)
            cd = os.path.dirname(chrome)
            cmd = ["systemd-run", "--quiet", "--wait", "--pipe", "--collect",
                   "-p", "DynamicUser=yes", "-p", "PrivateNetwork=yes", "-p", "PrivateDevices=yes", "-p", "PrivateTmp=yes",
                   "-p", "NoNewPrivileges=yes", "-p", "CapabilityBoundingSet=", "-p", "ProtectSystem=strict",
                   "-p", "ProtectKernelTunables=yes", "-p", "ProtectControlGroups=yes", "-p", "RestrictSUIDSGID=yes",
                   "-p", "TemporaryFileSystem=/root /home",
                   "-p", "BindReadOnlyPaths=%s %s:/site" % (cd, site), "-p", "BindPaths=%s:/out" % out,
                   "-p", "MemoryMax=" + mem, "-p", "MemorySwapMax=0", "-p", "TasksMax=200",
                   "-p", "RuntimeMaxSec=%d" % zeit,
                   chrome, "--no-sandbox", "--disable-dev-shm-usage", "--disable-extensions", "--no-first-run",
                   "--js-flags=--max-old-space-size=%d" % js_heap,
                   "--use-angle=swiftshader", "--enable-unsafe-swiftshader", "--hide-scrollbars",
                   "--window-size=%d,%d" % (breite, hoehe), "--virtual-time-budget=%d" % warte_ms,
                   "--user-data-dir=/tmp/profil", "--screenshot=/out/s.png",
                   "file:///site/" + urllib.parse.quote(rel)]
            try:
                p = subprocess.run(cmd, capture_output=True, text=True, timeout=zeit + 10)
            except subprocess.TimeoutExpired:
                raise Fehler("Zeitlimit (%d s) beim Rendern – Seite zu schwer oder Endlosschleife" % zeit)
            # Chrome schreibt Fehler der Seite und Abbruchgruende auf stderr. Das ist
            # die einzige Spur, wenn kein Bild entsteht oder die Seite leer bleibt.
            ausgabe = (p.stderr or "") + "\n" + (p.stdout or "")
            meldungen = konsolenmeldungen(ausgabe)
            png = os.path.join(out, "s.png")
            if not os.path.isfile(png):
                grund = "Zeit-/Speicherlimit erreicht" if p.returncode in (-9, 137, 143) else "Chrome meldete Rückgabewert %d" % p.returncode
                spur = chrome_grund(ausgabe)
                if spur:
                    grund += ": " + spur
                raise Fehler("Kein Bild erzeugt (%s). Prüfe die Seite; sie lief ohne Netz, nur mit Dateien aus dem Arbeitsordner." % grund)
            if os.path.getsize(png) > MAX_PNG:
                raise Fehler("Bild zu groß (über %d MB); kleineres Fenster wählen" % (MAX_PNG >> 20))
            return open(png, "rb").read(), (breite, hoehe, warte_ms, rel), meldungen
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


# ── MCP über HTTP ────────────────────────────────────────────────────────────────────────────────────────
class Zustand:
    def __init__(self, tn, ordner, maximum, geheim):
        self.tn, self.ordner, self.max, self.geheim = tn, ordner, maximum, geheim
        self.aufrufe = 0
        self.lock = threading.Lock()
        self.datei = os.path.join(STATUSDIR, tn + ".json")
        self.port = 0

    def schreiben(self):
        os.makedirs(STATUSDIR, exist_ok=True)
        tmp = self.datei + ".tmp"
        with open(tmp, "w") as f:
            json.dump({"pid": os.getpid(), "port": self.port, "ordner": self.ordner, "max": self.max, "aufrufe": self.aufrufe}, f)
        os.replace(tmp, self.datei)

    def aufruf(self, args):
        """Ergebnis-Inhalt (Liste Blöcke) oder Fehler."""
        pfad_pruefen(self.ordner, args.get("pfad"))              # Fehlaufrufe verbrauchen kein Kontingent
        # max=0 heisst unbegrenzt (Standard); mit --max N gilt die Grenze weiter.
        with self.lock:
            if self.max > 0 and self.aufrufe >= self.max:
                raise Fehler("Screenshot-Grenze erreicht (%d von %d Aufrufen in diesem Lauf). Mach mit dem, was du gesehen hast, weiter "
                             "oder schließe die Arbeit ab." % (self.aufrufe, self.max))
        # Erst rendern, dann zaehlen: ein Versuch, der scheitert (zu wenig Speicher,
        # Dienst nicht erreichbar, Zeitueberschreitung), verbraucht KEIN Kontingent.
        png, (b, h, w, rel), meldungen = rendern(self.ordner, args.get("pfad"), args.get("warte_ms"), args.get("breite"), args.get("hoehe"))
        with self.lock:
            self.aufrufe += 1
            n = self.aufrufe
            self.schreiben()
        text = ("Screenshot %d von höchstens %d: " % (n, self.max) if self.max > 0 else "Screenshot %d: " % n) + "%s, %dx%d, %d ms gewartet" % (rel, b, h, w)
        if meldungen:
            text += "\nDie Seite meldet Fehler:\n  " + "\n  ".join(meldungen)
        return [{"type": "image", "data": base64.b64encode(png).decode("ascii"), "mimeType": "image/png"},
                {"type": "text", "text": text}]


def antwort(z, msg):
    """JSON-RPC-Antwort auf eine Anfrage; None bei Benachrichtigungen."""
    if not isinstance(msg, dict) or "method" not in msg:
        return None
    m, i = msg["method"], msg.get("id")
    if i is None:
        return None
    if m == "initialize":
        v = (msg.get("params") or {}).get("protocolVersion") or "2025-03-26"
        return {"jsonrpc": "2.0", "id": i, "result": {"protocolVersion": v, "capabilities": {"tools": {}},
                                                      "serverInfo": {"name": "clau-screenshot", "version": "1"}}}
    if m == "ping":
        return {"jsonrpc": "2.0", "id": i, "result": {}}
    if m == "tools/list":
        return {"jsonrpc": "2.0", "id": i, "result": {"tools": [TOOL]}}
    if m == "tools/call":
        p = msg.get("params") or {}
        if p.get("name") != "screenshot":
            return {"jsonrpc": "2.0", "id": i, "error": {"code": -32602, "message": "unbekanntes Werkzeug"}}
        try:
            inhalt = z.aufruf(p.get("arguments") or {})
            return {"jsonrpc": "2.0", "id": i, "result": {"content": inhalt}}
        except Fehler as e:
            return {"jsonrpc": "2.0", "id": i, "result": {"content": [{"type": "text", "text": str(e)}], "isError": True}}
        except Exception as e:                                         # nie den Dienst sterben lassen
            return {"jsonrpc": "2.0", "id": i, "result": {"content": [{"type": "text", "text": "Screenshot fehlgeschlagen: %s" % e}],
                                                          "isError": True}}
    return {"jsonrpc": "2.0", "id": i, "error": {"code": -32601, "message": "Methode unbekannt"}}


def handler(z):
    class H(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *a):
            pass

        def _senden(self, code, body=b"", typ="application/json"):
            self.send_response(code)
            self.send_header("Content-Type", typ)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_POST(self):
            if self.path.split("?")[0] != "/mcp/" + z.geheim:
                return self._senden(404)
            try:
                n = int(self.headers.get("Content-Length") or 0)
                msg = json.loads(self.rfile.read(min(n, 1 << 20)) or b"null")
            except (ValueError, OSError):
                return self._senden(400)
            if isinstance(msg, list):
                r = [x for x in (antwort(z, m) for m in msg) if x]
                return self._senden(200, json.dumps(r).encode()) if r else self._senden(202)
            r = antwort(z, msg)
            self._senden(200, json.dumps(r).encode()) if r else self._senden(202)

        def do_GET(self):
            self._senden(405)

        def do_DELETE(self):
            self._senden(200)
    return H


def tmux_da(tn):
    try:
        return subprocess.run(["tmux", "has-session", "-t", "=" + tn], capture_output=True, timeout=5,
                              env={k: v for k, v in os.environ.items() if k != "TMUX"}).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return True                        # im Zweifel weiterlaufen


def dienst(tn, ordner, maximum):
    z = Zustand(tn, ordner, maximum, base64.urlsafe_b64encode(os.urandom(12)).decode().rstrip("="))
    srv = ThreadingHTTPServer(("127.0.0.1", 0), handler(z))
    srv.daemon_threads = True
    z.port = srv.server_address[1]
    z.schreiben()
    info = os.path.join(STATUSDIR, tn + ".url")
    with open(info + ".tmp", "w") as f:
        f.write("http://127.0.0.1:%d/mcp/%s\n" % (z.port, z.geheim))
    os.replace(info + ".tmp", info)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    start = time.time()
    try:
        while True:                        # endet mit der Sitzung (nach 90 s Anlaufzeit)
            time.sleep(5)
            if time.time() - start > 90 and os.environ.get("CLAU_SHOT_OHNE_TMUX") != "1" and not tmux_da(tn):
                break
    finally:
        for f in (z.datei, info):
            try:
                os.unlink(f)
            except OSError:
                pass


def starten(tn, ordner, maximum):
    """Dienst abgekoppelt starten, MCP-Adresse zurückgeben."""
    os.makedirs(STATUSDIR, exist_ok=True)
    info = os.path.join(STATUSDIR, tn + ".url")
    try:
        os.unlink(info)
    except OSError:
        pass
    subprocess.Popen([sys.executable, os.path.abspath(__file__), "dienst", tn, ordner, str(maximum)], stdin=subprocess.DEVNULL,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    for _ in range(100):
        try:
            return open(info).read().strip()
        except OSError:
            time.sleep(0.1)
    raise Fehler("Screenshot-Dienst startete nicht")


def vision(modell):
    """ja | nein | unbekannt – nach dem, was /v1/models meldet (Claude-Modelle können Bilder)."""
    if not modell.startswith("owl:"):
        return "ja"
    sys.path.insert(0, HIER)
    try:
        import modelle_live
        d = modelle_live.modelle(kennung=modell[4:])
        n = (d.get("modelle") or [None])[0]
    except Exception:
        return "unbekannt"
    f = [x for x in (n or {}).get("faehigkeiten") or [] if x not in ("denken", "tools")]     # "denken"/"tools" sagen nichts über Bilder
    if not f:
        return "unbekannt"                                                                   # QuiteQue meldet es nicht → anbieten
    return "ja" if "vision" in f else "nein"


def main(argv):
    if len(argv) >= 3 and argv[0] == "start":
        m = 0                      # 0 = unbegrenzt (Standard)
        if "--max" in argv:
            m = _zahl(argv[argv.index("--max") + 1] if argv.index("--max") + 1 < len(argv) else 0, 0, 0, 100000)
        try:
            print(starten(argv[1], os.path.realpath(argv[2]), m))
        except Fehler as e:
            print(str(e), file=sys.stderr)
            return 1
        return 0
    if len(argv) == 4 and argv[0] == "dienst":
        dienst(argv[1], argv[2], int(argv[3]))
        return 0
    if argv == ["pruefen"]:
        if not chrome_pfad():
            print("chrome-headless-shell nicht gefunden (CLAU_CHROME_SHELL setzen)")
            return 1
        if not isolation_moeglich():
            print("braucht root und systemd (abgeschottete Einheit für den fremden Seitencode)")
            return 1
        return 0
    if len(argv) == 2 and argv[0] == "vision":
        print(vision(argv[1]))
        return 0
    if len(argv) >= 4 and argv[0] == "rendern":
        a = argv[1:]
        try:
            png, _, meldungen = rendern(a[0], a[1], *(a[2:-1] + [None] * 3)[:3])
        except Fehler as e:
            print(str(e), file=sys.stderr)
            return 1
        open(a[-1], "wb").write(png)
        for m in meldungen:
            print("Konsole: " + m, file=sys.stderr)
        return 0
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
