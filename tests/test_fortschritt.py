#!/usr/bin/env python3
"""clau_fortschritt.py: Aufgabenliste aus dem Verlauf, Selbstmeldung, Vorrang, Fehlerfälle (Wegwerf-HOME)."""
import json, os, shutil, subprocess, sys, tempfile

PY = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "clau_fortschritt.py")
T = tempfile.mkdtemp(prefix="fs")
fehler = []

def pruefe(n, ok, info=""):
    print(("ok   " if ok else "FEHLER ") + n + ((" – " + str(info)) if (info and not ok) else ""))
    if not ok: fehler.append(n)

def run(*a, sid=None):
    env = dict(os.environ, HOME=T, XDG_CACHE_HOME=os.path.join(T, "cache"))
    env.pop("CLAU_SPAWN_SID", None)
    if sid: env["CLAU_SPAWN_SID"] = sid
    return subprocess.run([sys.executable, "-I", PY, *a], env=env, capture_output=True, text=True)

SID = "abcd1234-0000-4000-8000-000000000000"
pd = os.path.join(T, ".claude", "projects", "-x"); os.makedirs(pd)
def todo(items):
    return json.dumps({"message": {"content": [{"type": "tool_use", "name": "TodoWrite", "input": {"todos": items}}]}}) + "\n"
try:
    pruefe("ohne Daten: -", run("lesen", "abcd1234").stdout.strip() == "-")
    r = run("set", "40", "Compiler", sid=SID)
    pruefe("set schreibt", r.returncode == 0 and "40" in r.stdout, r.stderr)
    out = run("lesen", "abcd1234").stdout
    pruefe("Selbstmeldung 40%", "40%" in out and "Compiler" in out, out)
    pruefe("set ohne Sitzung → Fehler", run("set", "10").returncode != 0)
    pruefe("set Prozent ungültig → Fehler", run("set", "abc", sid=SID).returncode != 0)
    pruefe("set begrenzt auf 100", "100" in run("set", "250", sid=SID).stdout)
    with open(os.path.join(pd, SID + ".jsonl"), "w") as f:
        f.write("kaputt{\n")
        f.write(todo([{"content": "a", "status": "completed"}, {"content": "b", "status": "pending"}]))
        f.write(todo([{"content": "a", "status": "completed"}, {"content": "b", "status": "completed"},
                      {"content": "c", "status": "in_progress", "activeForm": "Teste c"}, {"content": "d", "status": "pending"}]))
    out = run("lesen", "abcd1234").stdout
    pruefe("Aufgabenliste hat Vorrang: 2/4", "2/4" in out and "Teste c" in out, out)
    k = run("kurz", "abcd1234-0000", "unbekannt").stdout.splitlines()
    pruefe("kurz: eine Zeile, nur Sitzungen mit Fortschritt", len(k) == 1 and k[0].endswith("\t▓▓░░░ 2/4"), k)
    j = json.loads(run("json", "abcd1234").stdout)
    pruefe("json: Quelle todo, 50%", j["quelle"] == "todo" and j["prozent"] == 50, j)
finally:
    shutil.rmtree(T, ignore_errors=True)
print("\n%d Fehler" % len(fehler) if fehler else "\nalle ok"); sys.exit(1 if fehler else 0)
