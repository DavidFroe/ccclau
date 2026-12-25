#!/usr/bin/env python3
"""spawn_send: Enter wird wiederholt, wenn der erste verschluckt wird (Attrappe einer Claude-Code-Eingabezeile, eigener tmux-Server)."""
import os, shutil, subprocess, sys, tempfile, time

HIER = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HIER))
fehler = []

def pruefe(name, ok, info=""):
    print(("ok   " if ok else "FEHLER ") + name + ((" – " + info) if (info and not ok) else ""))
    if not ok:
        fehler.append(name)

import spawn_send as ss
# reine Erkennung
pruefe("haengt: Text in der Eingabezeile", ss.haengt("alt\n────\n❯ Mach das bitte jetzt sofort\n────\n", "Mach das bitte jetzt sofort"))
pruefe("haengt: Pasted-Platzhalter", ss.haengt("────\n❯ [Pasted text #1 +4 lines]\n────\n", "a\nb\nc"))
pruefe("abgeschickt: Eingabezeile leer", not ss.haengt("❯ Mach das bitte jetzt sofort\n● ok\n────\n❯ \n────\n", "Mach das bitte jetzt sofort"))

if not shutil.which("tmux"):
    print("tmux fehlt – Rest übersprungen"); sys.exit(1 if fehler else 0)

T = tempfile.mkdtemp(prefix="ssd")
S = tempfile.mkdtemp(prefix="sss", dir="/tmp")
tui = os.path.join(T, "tui.py")
open(tui, "w").write(r'''
import os, sys, termios, tty
swallow = int(sys.argv[1])
fd = sys.stdin.fileno(); tty.setraw(fd)
hist, buf, paste = [], "", False
def draw():
    sys.stdout.write("\x1b[2J\x1b[H")
    for h in hist[-5:]: sys.stdout.write("❯ " + h + "\r\n● erledigt\r\n")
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
    if ch == "\r" and not paste:
        if swallow > 0: swallow -= 1
        else: hist.append(buf); buf = ""
    elif ch == "\r": buf += " "
    else: buf += ch
    draw()
''')
env = dict(os.environ, TMUX_TMPDIR=S); env.pop("TMUX", None); env.pop("TMUX_PANE", None)
os.environ.update(TMUX_TMPDIR=S); os.environ.pop("TMUX", None); os.environ.pop("TMUX_PANE", None)

def pane(n):
    return subprocess.run(["tmux", "capture-pane", "-p", "-t", "=" + n + ":"], env=env, capture_output=True, text=True).stdout

try:
    for n, schl in (("clau-test0001", 0), ("clau-test0002", 2), ("clau-test0003", 9)):
        subprocess.run(["tmux", "new-session", "-d", "-s", n, "-x", "100", "-y", "20", "python3", tui, str(schl)], env=env, check=True)
    time.sleep(1)
    ok, m, rc = ss.senden("clau-test0001", "Erster Auftrag", warte=0.5)
    pruefe("kein Verlust: ein Enter genügt", ok and rc == 0 and "Enter 1" in m, m)
    ok, m, rc = ss.senden("clau-test0002", "Zweiter Auftrag", warte=0.5)
    pruefe("zwei verschluckte Enter: dritter kommt an", ok and rc == 0 and "Enter 3" in m and "❯ Zweiter Auftrag" in pane("clau-test0002"), m)
    ok, m, rc = ss.senden("clau-test0003", "Dritter Auftrag", warte=0.4)
    pruefe("dauerhaft hängend wird gemeldet (Ausgang 1)", (not ok) and rc == 1, m)
    ok, m, rc = ss.senden("clau-test0001", "Mehrzeilig 1\nZeile 2\nZeile 3", warte=0.5)
    pruefe("mehrzeilig bleibt ein Prompt", ok and rc == 0, m)
    ok, m, rc = ss.senden("clau-gibtsnicht", "x")
    pruefe("unbekannte Sitzung: Ausgang 2", (not ok) and rc == 2, m)
finally:
    subprocess.run(["tmux", "-S", os.path.join(S, "tmux-%d" % os.getuid(), "default"), "kill-server"], env=env, capture_output=True)
    shutil.rmtree(T, ignore_errors=True); shutil.rmtree(S, ignore_errors=True)

print("\n%d Fehler" % len(fehler) if fehler else "\nalle ok")
sys.exit(1 if fehler else 0)
