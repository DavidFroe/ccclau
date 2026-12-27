#!/usr/bin/env python3
"""Weboberfläche: Sitzungen anzeigen, lesen, Text senden, Dateien annehmen (Handyseite). Eigener tmux-Server mit Attrappe, Wegwerf-HOME."""
import base64, json, os, shutil, socket, subprocess, sys, tempfile, threading, time, urllib.error, urllib.request

HIER = os.path.dirname(os.path.abspath(__file__))
WURZEL = os.path.dirname(HIER)
sys.path.insert(0, WURZEL)
fehler = []

def pruefe(name, ok, info=""):
    print(("ok   " if ok else "FEHLER ") + name + ((" – " + str(info)[:300]) if (info and not ok) else ""))
    if not ok:
        fehler.append(name)

if not shutil.which("tmux"):
    print("übersprungen: tmux fehlt"); sys.exit(0)

T = tempfile.mkdtemp(prefix="wsz")
S = tempfile.mkdtemp(prefix="wszs", dir="/tmp")
home = os.path.join(T, "home"); os.makedirs(home)
os.environ.update(HOME=home, XDG_CACHE_HOME=os.path.join(T, "cache"), XDG_CONFIG_HOME=os.path.join(T, "cfg"), XDG_DATA_HOME=os.path.join(T, "data"),
                  XDG_STATE_HOME=os.path.join(T, "state"), CLAU_WEBUI_STATE=os.path.join(T, "ws"), TMUX_TMPDIR=S, CLAU_UPDATE_CHECK="0")
for k in ("TMUX", "TMUX_PANE", "CLAU_WEBUI_PASSWORT"):
    os.environ.pop(k, None)
import clau_webui as w
import webui_sitzungen as ws

tui = os.path.join(T, "tui.py")
open(tui, "w").write(r'''
import os, sys, tty
fd = sys.stdin.fileno(); tty.setraw(fd)
hist, buf, paste = [], "", False
def draw():
    sys.stdout.write("\x1b[2J\x1b[H")
    for h in hist[-6:]: sys.stdout.write("❯ " + h + "\r\n● erledigt\r\n")
    sys.stdout.write("────────\r\n❯ " + buf + "\r\n────────\r\n"); sys.stdout.flush()
draw(); data = b""
while True:
    c = os.read(fd, 1)
    if not c: break
    data += c
    if data.endswith(b"\x1b[200~"): paste = True; data = b""; continue
    if data.endswith(b"\x1b[201~"): paste = False; data = b""; continue
    if len(data) < 6 and data.startswith(b"\x1b"): continue
    ch = data.decode("utf-8", "ignore"); data = b""
    if ch == "\r" and not paste: hist.append(buf); buf = ""
    elif ch == "\r": buf += " "
    else: buf += ch
    draw()
''')

def frei():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close(); return p

def anfrage(port, pfad, methode="GET", daten=None, kopf=None, auth=None):
    h = dict(kopf or {})
    if auth:
        h["Authorization"] = "Basic " + base64.b64encode(auth.encode()).decode()
    r = urllib.request.Request("http://127.0.0.1:%d%s" % (port, pfad), data=daten, method=methode, headers=h)
    try:
        with urllib.request.urlopen(r, timeout=40) as x:
            return x.status, x.read().decode("utf-8", "replace"), dict(x.headers)
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "replace"), dict(e.headers)

def pane(n):
    return subprocess.run(["tmux", "capture-pane", "-p", "-t", "=" + n + ":"], capture_output=True, text=True).stdout

srv = srv2 = None
try:
    subprocess.run(["tmux", "new-session", "-d", "-s", "clau-webt0001", "-x", "120", "-y", "24", "python3", tui], check=True)
    subprocess.run(["tmux", "new-session", "-d", "-s", "fremd-sitzung", "-x", "80", "-y", "24", "sleep", "600"], check=True)
    time.sleep(1)
    port = frei()
    srv = w.Server(("127.0.0.1", port), "")
    threading.Thread(target=srv.serve_forever, daemon=True).start()

    c, b, h = anfrage(port, "/sitzungen")
    nonce = (h.get("Content-Security-Policy", "").split("'nonce-")[1:] or [""])[0].split("'")[0]
    pruefe("Handyseite: viewport, Skript mit Nonce, kein Fremdskript", c == 200 and 'name="viewport"' in b and nonce and ('nonce="%s"' % nonce) in b and "script-src 'nonce-" in h["Content-Security-Policy"], h)
    pruefe("Alias /m", anfrage(port, "/m")[0] == 200)
    pruefe("Reiter „Sitzungen“ im Rahmen", "tab=sitzungen" in anfrage(port, "/")[1])
    c, b, _ = anfrage(port, "/api/sitzungen")
    d = json.loads(b)
    pruefe("Liste zeigt clau-Sitzung, aber keine fremde tmux-Sitzung", c == 200 and any(x["tmux"] == "clau-webt0001" for x in d) and not any("fremd" in x["tmux"] for x in d), b[:300])
    c, b, _ = anfrage(port, "/api/sitzung/clau-webt0001/lesen?n=20")
    pruefe("Lesen: Bildschirmtext", c == 200 and "❯" in json.loads(b)["text"], b[:200])
    pruefe("Lesen: fremde/unbekannte Sitzung → 404", anfrage(port, "/api/sitzung/clau-nixda/lesen")[0] == 404 and anfrage(port, "/api/sitzung/fremd-sitzung/lesen")[0] == 404)

    # Senden
    J = json.dumps({"text": "Hallo vom Handy 42"}).encode()
    c, b, _ = anfrage(port, "/api/sitzung/clau-webt0001/senden", "POST", J, {"Content-Type": "application/json"})
    pruefe("POST ohne X-Clau → 403 (kein Missbrauch von fremden Seiten)", c == 403, b)
    c, b, _ = anfrage(port, "/api/sitzung/clau-webt0001/senden", "POST", J, {"Content-Type": "application/json", "X-Clau": "1"})
    pruefe("Senden: abgeschickt, steht im Verlauf der Sitzung", c == 200 and "❯ Hallo vom Handy 42" in pane("clau-webt0001"), b + pane("clau-webt0001"))
    c, b, _ = anfrage(port, "/api/sitzung/clau-nixda/senden", "POST", J, {"X-Clau": "1"})
    pruefe("Senden an unbekannte Sitzung → 409", c == 409, b)
    pruefe("Name mit Sonderzeichen → 404", anfrage(port, "/api/sitzung/clau-x;rm/senden", "POST", J, {"X-Clau": "1"})[0] == 404)
    pruefe("Leerer Text → 409", anfrage(port, "/api/sitzung/clau-webt0001/senden", "POST", json.dumps({"text": "  "}).encode(), {"X-Clau": "1"})[0] == 409)

    # Datei
    inhalt = b"\x89PNG-Testbild" * 100
    c, b, _ = anfrage(port, "/api/sitzung/clau-webt0001/datei?name=..%2F..%2Fetc%2Fbild.png&melden=1&text=Bitte+ansehen", "POST", inhalt, {"X-Clau": "1"})
    d = json.loads(b)
    ordner = os.path.join(T, "cache", "clau", "eingang", "clau-webt0001")
    dateien = os.listdir(ordner) if os.path.isdir(ordner) else []
    pruefe("Datei: unter eingang/<Sitzung>/, Name bereinigt, Inhalt gleich", c == 200 and len(dateien) == 1 and dateien[0].endswith("-bild.png") and ".." not in dateien[0]
           and open(os.path.join(ordner, dateien[0]), "rb").read() == inhalt, b + str(dateien))
    pruefe("Datei: Rechte nur für den Benutzer", dateien and oct(os.stat(os.path.join(ordner, dateien[0])).st_mode & 0o777) == "0o600")
    pruefe("Datei: Sitzung bekommt Pfad und Begleittext", "Datei geschickt" in pane("clau-webt0001").replace("\n", " ") or "bild.png" in pane("clau-webt0001"), pane("clau-webt0001"))
    sk = socket.create_connection(("127.0.0.1", port)); sk.sendall(("POST /api/sitzung/clau-webt0001/datei?name=x HTTP/1.1\r\nHost: 127.0.0.1\r\nX-Clau: 1\r\nContent-Length: %d\r\n\r\n" % (ws.MAX_DATEI + 1)).encode())
    ant = sk.recv(300).decode("utf-8", "replace"); sk.close()
    pruefe("Datei über 25 MB → 413, ohne sie zu lesen", " 413 " in ant.split("\r\n")[0], ant[:120])
    pruefe("dateiname_sauber", ws.dateiname_sauber("../../.ssh/id rsa;rm.txt") == "id_rsa_rm.txt" and ws.dateiname_sauber("") == "datei", ws.dateiname_sauber("../../.ssh/id rsa;rm.txt"))

    # Passwort + Sperre
    port2 = frei()
    srv2 = w.Server(("127.0.0.1", port2), "geheim")
    threading.Thread(target=srv2.serve_forever, daemon=True).start()
    pruefe("mit Passwort: ohne Anmeldung 401 (Seite, Liste, Senden)", all(anfrage(port2, p, m, b"{}" if m == "POST" else None, {"X-Clau": "1"})[0] == 401 for p, m in
           (("/sitzungen", "GET"), ("/api/sitzungen", "GET"), ("/api/sitzung/clau-webt0001/senden", "POST"))))
    pruefe("mit Passwort: richtig angemeldet → 200", anfrage(port2, "/api/sitzungen", auth="clau:geheim")[0] == 200)
    for _ in range(10):
        anfrage(port2, "/api/sitzungen", auth="clau:falsch")
    pruefe("nach 10 falschen Anmeldungen: gesperrt (429), auch mit richtigem Kennwort", anfrage(port2, "/api/sitzungen", auth="clau:geheim")[0] == 429)
finally:
    for sv in (srv, srv2):
        if sv:
            sv.shutdown()
    subprocess.run(["tmux", "-S", os.path.join(S, "tmux-%d" % os.getuid(), "default"), "kill-server"], capture_output=True)
    shutil.rmtree(T, ignore_errors=True); shutil.rmtree(S, ignore_errors=True)

print("\n%d Fehler" % len(fehler) if fehler else "\nalle ok")
sys.exit(1 if fehler else 0)
