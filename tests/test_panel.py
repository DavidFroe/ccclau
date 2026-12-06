#!/usr/bin/env python3
"""clau --panel: zeigt gestartete Spawn-Sitzungen mit Modell, Ordner und Fortschritt (Wegwerf-HOME, eigener tmux-Socket, Attrappe)."""
import glob, os, shutil, subprocess, sys, tempfile, time

CLAU = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "clau.sh")
if not shutil.which("tmux"):
    print("übersprungen: tmux fehlt"); sys.exit(0)
T = tempfile.mkdtemp(prefix="pn"); S = tempfile.mkdtemp(prefix="pns", dir="/tmp")
home, bin_, proj = (os.path.join(T, x) for x in ("home", "bin", "proj"))
for d in (home, bin_, proj): os.makedirs(d)
open(os.path.join(home, ".claude.json"), "w").write("{}")
fake = os.path.join(bin_, "claude")
open(fake, "w").write("#!/bin/bash\nsleep 120\n"); os.chmod(fake, 0o755)
env = dict(os.environ, HOME=home, TMUX_TMPDIR=S, PATH=bin_ + os.pathsep + os.environ["PATH"]); env.pop("TMUX", None)
fehler = []
def pruefe(n, ok, info=""):
    print(("ok   " if ok else "FEHLER ") + n + ((" – " + str(info)) if (info and not ok) else ""))
    if not ok: fehler.append(n)
def clau(*a, inp=None, extra=None):
    return subprocess.run(["bash", CLAU, *a], cwd=proj, env=dict(env, **(extra or {})), input=inp, capture_output=True, text=True, timeout=60)
try:
    r = clau("--spawn", "--name", "Alpha", "-m", "haiku", "-p", "tu was")
    sid = next((l.split()[1] for l in r.stdout.splitlines() if l.strip().startswith("Session:")), "")
    pruefe("spawn ok", len(sid) == 36, r.stdout + r.stderr)
    clau("--fortschritt", "set", "40", "Compiler", extra={"CLAU_SPAWN_SID": sid, "XDG_CACHE_HOME": os.path.join(home, ".cache")})
    time.sleep(2)
    out = clau("--panel", inp="q").stdout
    pruefe("Panel zeigt Name", "Alpha" in out, out)
    pruefe("Panel zeigt Modell", "haiku" in out, out)
    pruefe("Panel zeigt Fortschritt 40% + Text", "40%" in out and "Compiler" in out, out)
    pruefe("Panel zeigt Ordner", "proj" in out, out)
    pruefe("Panel zeigt Tasten", "q" in out and "1-9" in out)
    pruefe("leeres Panel ohne Sitzungen", (clau("--spawn-stop", "Alpha").returncode == 0) and "No running" in clau("--panel", inp="q", extra={"CLAU_LANG": "en"}).stdout or "Keine laufenden" in clau("--panel", inp="q").stdout)
finally:
    subprocess.run(["tmux", "-S", os.path.join(S, "tmux-%d" % os.getuid(), "default"), "kill-server"], capture_output=True)
    shutil.rmtree(T, ignore_errors=True); shutil.rmtree(S, ignore_errors=True)
print("\n%d Fehler" % len(fehler) if fehler else "\nalle ok"); sys.exit(1 if fehler else 0)
