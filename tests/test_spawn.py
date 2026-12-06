#!/usr/bin/env python3
"""clau --spawn / --spawn-list / --spawn-stop: Wegwerf-HOME, eigener tmux-Socket-Ordner, Attrappe statt claude."""
import json, os, shutil, subprocess, sys, tempfile, time, glob

HIER = os.path.dirname(os.path.abspath(__file__))
CLAU = os.path.join(os.path.dirname(HIER), "clau.sh")
fehler = []

def pruefe(name, ok, info=""):
    print(("ok   " if ok else "FEHLER ") + name + ((" – " + info) if (info and not ok) else ""))
    if not ok:
        fehler.append(name)

if not shutil.which("tmux"):
    print("übersprungen: tmux fehlt"); sys.exit(0)

T = tempfile.mkdtemp(prefix="sp")
S = tempfile.mkdtemp(prefix="sps", dir="/tmp")           # kurzer Pfad: Unix-Socket-Limit
home, bin_, proj = (os.path.join(T, x) for x in ("home", "bin", "proj"))
for d in (home, bin_, os.path.join(proj, "subagenten"), os.path.join(proj, "tracker", "auftraege")):
    os.makedirs(d)
open(os.path.join(proj, "subagenten", "subagent_demo.md"), "w").write("# x\n")
open(os.path.join(proj, "tracker", "auftraege", "demo-2026-12-06.md"), "w").write("# a\n")
open(os.path.join(home, ".claude.json"), "w").write("{}")
argsf = os.path.join(T, "args.txt")
fake = os.path.join(bin_, "claude")
open(fake, "w").write('#!/bin/bash\necho "ARGS: $*" > %s\nsleep 120\n' % argsf)
os.chmod(fake, 0o755)
env = dict(os.environ, HOME=home, TMUX_TMPDIR=S, PATH=bin_ + os.pathsep + os.environ["PATH"])
env.pop("TMUX", None)

def clau(*a):
    return subprocess.run(["bash", CLAU, *a], cwd=proj, env=env, capture_output=True, text=True, timeout=60)

try:
    r = clau("--spawn", "--name", "Demo", "-m", "haiku", "--effort", "low", "--agent", "demo")
    sid = next((l.split()[1] for l in r.stdout.splitlines() if l.strip().startswith("Session:")), "")
    pruefe("spawn gibt Session-ID aus", r.returncode == 0 and len(sid) == 36, r.stdout + r.stderr)
    for _ in range(40):
        if os.path.exists(argsf): break
        time.sleep(0.25)
    a = open(argsf).read() if os.path.exists(argsf) else ""
    pruefe("Auftrag als Startargument", "subagent_demo.md" in a and "demo-2026-12-06.md" in a, a)
    pruefe("Denktiefe low", "--effort low" in a, a)
    pruefe("Modell haiku", "haiku" in a, a)
    m = {}
    for f in glob.glob(os.path.join(home, ".claude", "projects", "*", ".clau-session-meta.json")):
        m = json.load(open(f))
    pruefe("Meta: fixiert + Modell", (m.get(sid) or {}).get("tmux") is True and (m.get(sid) or {}).get("model") == "haiku", str(m))
    pruefe("Ordner-Vertrauen gesetzt", json.load(open(os.path.join(home, ".claude.json")))["projects"][proj]["hasTrustDialogAccepted"])
    l = clau("--spawn-list").stdout
    pruefe("Liste zeigt clau-<id8> und Name", "clau-" + sid[:8] in l and "Demo" in l, l)
    pruefe("Fehler ohne Auftrag", clau("--spawn", "--name", "x").returncode != 0)
    pruefe("Fehler bei unbekanntem Agent", clau("--spawn", "--agent", "nix").returncode != 0)
    pruefe("stop unbekannt → Fehler", clau("--spawn-stop", "gibtsnicht").returncode != 0)
    pruefe("stop nach Name", clau("--spawn-stop", "Demo").returncode == 0)
    pruefe("danach keine Sitzung", "Keine clau-tmux-Sitzungen" in clau("--spawn-list").stdout)
finally:
    subprocess.run(["tmux", "-S", os.path.join(S, "tmux-%d" % os.getuid(), "default"), "kill-server"], capture_output=True)
    shutil.rmtree(T, ignore_errors=True); shutil.rmtree(S, ignore_errors=True)

print("\n%d Fehler" % len(fehler) if fehler else "\nalle ok")
sys.exit(1 if fehler else 0)
