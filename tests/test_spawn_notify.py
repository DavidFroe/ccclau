#!/usr/bin/env python3
"""spawn_notify: Meldung Sub → Master (Hook-Eingang, Sperre, Zusammenführung der Settings, belegte Eingabezeile; eigener tmux-Server, Attrappe)."""
import json, os, shutil, subprocess, sys, tempfile, time

HIER = os.path.dirname(os.path.abspath(__file__))
WURZEL = os.path.dirname(HIER)
sys.path.insert(0, WURZEL)
fehler = []

def pruefe(name, ok, info=""):
    print(("ok   " if ok else "FEHLER ") + name + ((" – " + str(info)[:300]) if (info and not ok) else ""))
    if not ok:
        fehler.append(name)

T = tempfile.mkdtemp(prefix="sn")
S = tempfile.mkdtemp(prefix="sns", dir="/tmp")
os.environ["XDG_CACHE_HOME"] = os.path.join(T, "cache")
os.environ["TMUX_TMPDIR"] = S
for k in ("TMUX", "TMUX_PANE", "CLAU_SPARSAM"):
    os.environ.pop(k, None)
import spawn_notify as sn

# Text aus dem Protokoll, bereinigt und gekürzt
prot = os.path.join(T, "p.jsonl")
with open(prot, "w") as f:
    f.write(json.dumps({"message": {"role": "assistant", "content": [{"type": "text", "text": "Alt"}]}}) + "\n")
    f.write(json.dumps({"message": {"role": "assistant", "content": [{"type": "text", "text": "Fertig.\x1b[31m\nZeile2 " + "x" * 500}]}}) + "\n")
m = sn.meldung_bauen({"hook_event_name": "Stop", "transcript_path": prot}, "basis-e2b")
pruefe("Stop: letzte Antwort, gekennzeichnet, ohne Steuerzeichen, gekürzt", m.startswith("[automatische Meldung") and "Sub basis-e2b fertig" in m and "\x1b" not in m and "\n" not in m and len(m) < 520 and "Alt" not in m, m)
prot2 = os.path.join(T, "p2.jsonl")
with open(prot2, "w") as f:
    f.write(json.dumps({"message": {"role": "assistant", "content": [{"type": "text", "text": "Let me run the probe…"}]}}) + "\n")
m = sn.meldung_bauen({"hook_event_name": "Stop", "transcript_path": prot2}, "q")
pruefe("Zwischensatz („…“ am Ende) gilt nicht als fertig", "Zwischensatz" in m and "fertig / wartet" not in m, m)
m = sn.meldung_bauen({"hook_event_name": "Notification", "message": "Claude needs your permission"}, "x")
pruefe("Notification: braucht dich", "braucht dich" in m and "permission" in m, m)

# Sperre: zweite Meldung innerhalb einer Minute wird unterdrückt
pruefe("Sperre: erste Meldung erlaubt", sn.gesperrt("clau-aaaa0001", 1000.0) is False)
pruefe("Sperre: zweite binnen 60 s unterdrückt", sn.gesperrt("clau-aaaa0001", 1030.0) is True)
pruefe("Sperre: nach 60 s wieder erlaubt", sn.gesperrt("clau-aaaa0001", 1100.0) is False)

# Settings: Meldehooks, mit Sparsam zusammengeführt
h = json.load(open(sn.settings_schreiben()))["hooks"]
pruefe("Settings ohne Sparsam: Stop + Notification", set(h) == {"Stop", "Notification"}, list(h))
os.environ["CLAU_SPARSAM"] = "1"
h = json.load(open(sn.settings_schreiben()))["hooks"]
pruefe("Settings mit Sparsam: zusätzlich Pre/PostToolUse", {"Stop", "Notification", "PreToolUse", "PostToolUse"} <= set(h), list(h))
os.environ.pop("CLAU_SPARSAM")

if not shutil.which("tmux"):
    print("tmux fehlt – Rest übersprungen"); sys.exit(1 if fehler else 0)

tui = os.path.join(T, "tui.py")
open(tui, "w").write(r'''
import os, sys, tty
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
    if ch == "\r" and not paste: hist.append(buf); buf = ""
    elif ch == "\r": buf += " "
    else: buf += ch
    draw()
''')
env = dict(os.environ)

def tm(*a):
    return subprocess.run(["tmux", *a], env=env, capture_output=True, text=True)

def pane(n):
    return tm("capture-pane", "-p", "-t", "=" + n + ":").stdout

try:
    for n in ("clau-mast0001", "clau-mast0002"):
        tm("new-session", "-d", "-s", n, "-x", "140", "-y", "20", "python3", tui)
    time.sleep(1)
    os.makedirs(os.path.join(T, "cache", "clau", "tmux"))
    for sub, mast in (("clau-sub00001", "clau-mast0001"), ("clau-sub00002", "clau-pid4242")):
        open(os.path.join(T, "cache", "clau", "tmux", sub + ".eltern"), "w").write(mast + "\n")
    hook_env = dict(env, CLAU_SPAWN_SID="sub00001-aaaa", CLAU_A2A_NAME="demo-sub")
    r = subprocess.run([sys.executable, os.path.join(WURZEL, "spawn_notify.py"), "hook"], env=hook_env, capture_output=True, text=True, timeout=30,
                       input=json.dumps({"hook_event_name": "Stop", "transcript_path": prot}))
    for _ in range(40):
        if "Sub demo-sub fertig" in pane("clau-mast0001"): break
        time.sleep(0.5)
    p = pane("clau-mast0001")
    pruefe("Hook → Meldung kommt im Master an (abgeschickt)", r.returncode == 0 and "❯ [automatische Meldung" in p and "Sub demo-sub fertig" in p, r.stderr + p)
    # Master im Terminal ohne tmux (clau-pid…): nichts senden, kein Fehler
    r = subprocess.run([sys.executable, os.path.join(WURZEL, "spawn_notify.py"), "hook"], env=dict(hook_env, CLAU_SPAWN_SID="sub00002-bbbb"),
                       capture_output=True, text=True, timeout=30, input=json.dumps({"hook_event_name": "Stop", "transcript_path": prot}))
    pruefe("Master ohne tmux: kein Fehler", r.returncode == 0 and not r.stderr.strip(), r.stderr)
    pruefe("Master ohne tmux: Meldung liegt im Postfach (Zähler 1)", sn.post_lesen("clau-pid4242", True) != [] and len(sn.post_lesen("clau-pid4242", True)) == 1, sn.post_lesen("clau-pid4242", True))
    cli = lambda *a: subprocess.run([sys.executable, os.path.join(WURZEL, "spawn_notify.py"), *a], env=env, capture_output=True, text=True, timeout=30)
    pruefe("zaehlen", cli("zaehlen", "clau-pid4242").stdout.strip() == "1")
    po = cli("post", "clau-pid4242")
    pruefe("post: zeigt Meldung mit Sub-Namen und leert danach", "Sub" in po.stdout and "automatische Meldung" in po.stdout and "Keine Meldungen" in cli("post", "clau-pid4242").stdout, po.stdout)
    pruefe("Postfach: höchstens 50 Zeilen", (lambda: ([sn.ablegen("clau-pid9", "m%d" % i) for i in range(60)], len(sn.post_lesen("clau-pid9", True)))[1] == 50)())
    pruefe("Ohne CLAU_SPAWN_SID: nichts", subprocess.run([sys.executable, os.path.join(WURZEL, "spawn_notify.py"), "hook"], env={k: v for k, v in env.items() if k != "CLAU_SPAWN_SID"},
                                                         capture_output=True, text=True, timeout=30, input="{}").returncode == 0)
    # belegte Eingabezeile: es wird nichts hineingeschoben
    tm("send-keys", "-t", "=clau-mast0002:", "-l", "halbfertiger Satz")
    time.sleep(0.5)
    rc = sn.senden_mit_wiederholung("clau-mast0002", "[automatische Meldung] Test", versuche=2, abstand=0.3)
    p2 = pane("clau-mast0002")
    pruefe("belegte Eingabezeile: nichts gesendet, Rückgabe 1", rc == 1 and "halbfertiger Satz" in p2 and "automatische" not in p2, p2)
    pruefe("belegte Eingabezeile: Meldung stattdessen im Postfach", any("Test" in z for z in sn.post_lesen("clau-mast0002")), p2)
    tm("send-keys", "-t", "=clau-mast0002:", "C-u")
finally:
    subprocess.run(["tmux", "-S", os.path.join(S, "tmux-%d" % os.getuid(), "default"), "kill-server"], env=env, capture_output=True)
    shutil.rmtree(T, ignore_errors=True); shutil.rmtree(S, ignore_errors=True)

print("\n%d Fehler" % len(fehler) if fehler else "\nalle ok")
sys.exit(1 if fehler else 0)
