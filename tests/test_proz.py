#!/usr/bin/env python3
"""clau_proz: Claude-Prozess je Sitzung (tmux/Terminal, Speicher, Zustand) und Systemzeile (CPU/RAM/Swap)."""
import json, os, re, shutil, subprocess, sys, tempfile, time

if not os.path.isdir("/proc/self"):
    print("übersprungen: kein /proc"); sys.exit(0)
R = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROZ = os.path.join(R, "clau_proz.py")
T = tempfile.mkdtemp(prefix="pz")
cfg, cache = os.path.join(T, "cfg"), os.path.join(T, "cache")
os.makedirs(os.path.join(cfg, "sessions")); os.makedirs(cache)
fake = os.path.join(T, "claude")                       # Prozessname "claude" wie beim echten Programm
shutil.copy(shutil.which("sleep"), fake)
env = dict(os.environ, CLAUDE_CONFIG_DIR=cfg, XDG_CACHE_HOME=cache)
fehler = []
def pruefe(n, ok, info=""):
    print(("ok   " if ok else "FEHLER ") + n + ((" – " + str(info)) if (info and not ok) else ""))
    if not ok: fehler.append(n)
def proz(*a):
    return subprocess.run([sys.executable, PROZ, *a], env=env, capture_output=True, text=True, timeout=30).stdout
def datei(pid, sid, **extra):
    with open(os.path.join(cfg, "sessions", "%d.json" % pid), "w") as f:
        json.dump(dict({"pid": pid, "sessionId": sid, "status": "idle"}, **extra), f)
p1 = subprocess.Popen([fake, "60"]); p2 = subprocess.Popen([fake, "60"])
try:
    S1, S2, S3 = "11111111-aaaa-bbbb-cccc-000000000001", "22222222-aaaa-bbbb-cccc-000000000002", "33333333-aaaa-bbbb-cccc-000000000003"
    datei(p1.pid, S1, status="busy", tmux="clau-11111111:@1.%1")
    datei(p2.pid, S2)
    datei(999999, S3)                                  # Prozess gibt es nicht
    time.sleep(0.3)
    z = {l.split("\t")[0]: l.split("\t") for l in proz("sitzungen", "11111111", "22222222", "33333333", "44444444").splitlines()}
    pruefe("tmux-Sitzung erkannt, arbeitet", z.get("11111111", [None] * 5)[1:4:2] == ["tmux", "arbeitet"], z)
    pruefe("Terminal-Sitzung erkannt, bereit", z.get("22222222", [None] * 5)[1:4:2] == ["term", "bereit"], z)
    pruefe("Speicher mit Einheit", bool(re.fullmatch(r"\d+M|\d+\.\dG", z.get("11111111", ["", "", ""])[2])), z)
    pruefe("toter Prozess und unbekannte ID fehlen", "33333333" not in z and "44444444" not in z, z)
    s = proz("system").strip().split("\t")
    pruefe("system: 6 Felder, CPU 0-100", len(s) == 6 and 0 <= int(s[0]) <= 100 and int(s[2]) > 0, s)
    pruefe("zweiter system-Aufruf nutzt Cache", os.path.isfile(os.path.join(cache, "clau", "cpu.prev")))
    pruefe("zeile: CPU, RAM, Swap", bool(re.fullmatch(r"CPU \d+%  RAM [\d.]+/[\d.]+ GB \(\d+%\)  Swap (-|[\d.]+/[\d.]+ GB)(  ⚠)?", proz("zeile").strip())), proz("zeile"))
finally:
    for p in (p1, p2): p.kill()
    shutil.rmtree(T, ignore_errors=True)
print("alle ok" if not fehler else "FEHLER: %d" % len(fehler)); sys.exit(1 if fehler else 0)
