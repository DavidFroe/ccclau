#!/usr/bin/env python3
"""Eine Session spurlos löschen (Menü m → d<Nr>).

    session_delete.py [--force] <projects-ordner> <sid> <arbeitsordner> <tmux-name>

Entfernt Verlauf, Titel, Merker, Eingabe-Historie, Datei-Sicherungen, Verbrauchs- und
Zwischendateien dieser einen Session. Läuft sie noch, passiert ohne --force nichts.
Exit: 0 gelöscht · 3 läuft noch · 1 abgelehnt
"""
import glob
import json
import os
import re
import shutil
import signal
import sqlite3
import subprocess
import sys
import tempfile
import time

from clau_plattform import WINDOWS, pid_alive

UUID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
HOME = os.path.expanduser("~")
CLAUDE = os.environ.get("CLAUDE_CONFIG_DIR") or os.path.join(HOME, ".claude")
DATA = os.environ.get("XDG_DATA_HOME") or os.path.join(HOME, ".local/share")
CACHE = os.environ.get("XDG_CACHE_HOME") or os.path.join(HOME, ".cache")
NANO = os.path.join(HOME, ".nano_claude", "sessions")
TMPBASE = os.environ.get("CLAU_TMP_BASE") or "/tmp"

removed = []


def load(path):
    try:
        with open(path) as f:
            return json.load(f)
    except Exception:
        return None


def rm(path):
    if os.path.islink(path) or os.path.isfile(path):
        os.remove(path)
    elif os.path.isdir(path):
        shutil.rmtree(path)
    else:
        return
    removed.append(path)


def rewrite(path, text):
    """Atomar ersetzen, Rechte behalten."""
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path) or ".", suffix=".tmp")
    with os.fdopen(fd, "w") as f:
        f.write(text)
    shutil.copymode(path, tmp)
    os.replace(tmp, path)


def drop_keys(path, keys):
    data = load(path)
    if isinstance(data, dict) and any(k in data for k in keys):
        rewrite(path, json.dumps({k: v for k, v in data.items() if k not in keys},
                                 indent=1, ensure_ascii=False) + "\n")


def classify(sid):
    """-> (art, uuid-oder-leer). Alles Unbekannte wird abgelehnt, damit nie ein Muster zu viel trifft."""
    if sid.startswith("tmux:"):
        return "tmux", ""
    if sid.startswith("oc:") and re.match(r"^[\w-]{6,}$", sid[3:]):
        return "opencode", ""
    for label in ("pi", "atomic"):
        if sid.startswith(label + ":"):
            base = os.environ.get("CLAU_%s_HOME" % label.upper()) or os.path.join(DATA, "clau", label)
            path = os.path.realpath(sid[len(label) + 1:])
            if path.startswith(os.path.realpath(os.path.join(base, "agent", "sessions")) + os.sep) \
                    and path.endswith(".jsonl"):
                return "pi", ""
            return None, ""
    if UUID.match(sid):
        return "claude", sid
    if sid.endswith(".json") and "/" not in sid and not sid.startswith(("_", ".")) and sid != "autosave_latest.json":
        inner = sid[3:-5] if sid.startswith("cc-") else ""
        return "nano", inner if UUID.match(inner) else ""
    return None, ""


def ancestors():
    pids, pid = set(), os.getpid()
    while pid > 1 and pid not in pids:
        pids.add(pid)
        try:
            with open("/proc/%d/stat" % pid) as f:
                pid = int(f.read().rsplit(")", 1)[1].split()[1])
        except Exception:
            break
    return pids


def live_pids(ids):
    """Prozesse, die genau diese Session offen haben (Startargumente oder Claudes Prozessliste)."""
    found, own = set(), ancestors()
    for d in os.listdir("/proc") if os.path.isdir("/proc") else []:     # Windows: nur Claudes Prozessliste
        if not d.isdigit() or int(d) in own:
            continue
        try:
            with open("/proc/%s/cmdline" % d, "rb") as f:
                argv = f.read().decode("utf-8", "replace").split("\0")
        except Exception:
            continue
        for i, a in enumerate(argv):
            prev = argv[i - 1] if i else ""
            for s in ids:
                if (a == s and prev in ("--resume", "--session-id", "-r", "resume", "new")) \
                        or a in ("--resume=" + s, "--session-id=" + s) \
                        or (prev == "--resume" and os.path.basename(a) in (s, s + ".jsonl")):
                    found.add(int(d))
    for reg in glob.glob(os.path.join(CLAUDE, "sessions", "*.json")):
        d = load(reg) or {}
        pid = d.get("pid")
        if d.get("sessionId") in ids and isinstance(pid, int) and pid not in own:
            if WINDOWS:
                if pid_alive(pid):
                    found.add(pid)
                continue
            try:
                with open("/proc/%d/cmdline" % pid, "rb") as f:
                    if b"claude" in f.read():       # PID kann inzwischen neu vergeben sein
                        found.add(pid)
            except Exception:
                pass
    return found


def tmux(*args):
    try:
        return subprocess.run(["tmux", *args], capture_output=True).returncode == 0
    except OSError:
        return False


def stop(pids):
    if WINDOWS:
        for p in pids:
            subprocess.run(["taskkill", "/PID", str(p), "/T", "/F"], capture_output=True)
        return
    for sig, wait in ((signal.SIGTERM, 5.0), (signal.SIGKILL, 2.0)):
        for p in list(pids):
            try:
                os.kill(p, sig)
            except ProcessLookupError:
                pids.discard(p)
        end = time.time() + wait
        while pids and time.time() < end:
            for p in list(pids):
                try:
                    with open("/proc/%d/stat" % p) as f:
                        if f.read().rsplit(")", 1)[1].split()[0] == "Z":
                            pids.discard(p)
                except OSError:
                    pids.discard(p)
            time.sleep(0.1)
        if not pids:
            return


def wipe_history(uid):
    """Eingaben dieser Session aus Claudes history.jsonl und die nur dort benutzten Einfügungen."""
    path = os.path.join(CLAUDE, "history.jsonl")
    if not os.path.isfile(path):
        return
    keep, gone, kept_hashes = [], set(), set()
    changed = False
    with open(path, errors="surrogateescape") as f:
        for line in f:
            try:
                d = json.loads(line)
                hashes = {v.get("contentHash") for v in (d.get("pastedContents") or {}).values()} - {None}
                mine = d.get("sessionId") == uid
            except Exception:
                hashes, mine = set(), False
            if mine:
                gone |= hashes
                changed = True
            else:
                keep.append(line)
                kept_hashes |= hashes
    if not changed:
        return
    fd, tmp = tempfile.mkstemp(dir=CLAUDE, suffix=".tmp")
    with os.fdopen(fd, "w", errors="surrogateescape") as f:
        f.writelines(keep)
    shutil.copymode(path, tmp)
    os.replace(tmp, path)
    removed.append(path + " (Zeilen)")
    for h in gone - kept_hashes:
        if re.match(r"^\w+$", str(h)):
            rm(os.path.join(CLAUDE, "paste-cache", h + ".txt"))


def wipe_nano(name):
    path = os.path.join(NANO, name)
    data = load(path) or {}
    auto = os.path.join(NANO, "autosave_latest.json")
    other = load(auto) or {}
    # Die automatische Sicherung ist oft eine Kopie genau dieser Session
    if other and ((data.get("messages") and other.get("messages") == data.get("messages"))
                  or (name.startswith("cc-") and other.get("title") == "[cc] " + name[3:11])):
        rm(auto)
    latest = os.path.join(NANO, "_latest.json")
    target = (load(latest) or {}).get("path", "")
    if target and os.path.basename(target) in (name, "autosave_latest.json") \
            and (os.path.basename(target) == name or not os.path.exists(auto)):
        rm(latest)
    rm(path)


def main():
    args = sys.argv[1:]
    force = args[:1] == ["--force"]
    if force:
        args = args[1:]
    projects, sid, cwd, tname = args
    kind, uid = classify(sid)
    if kind is None:
        print("Unbekannte Session-Kennung — nichts gelöscht.")
        return 1
    ids = {x for x in (sid, uid) if x}
    stem = sid[:-5] if kind == "nano" else sid
    pids = live_pids(ids)
    in_tmux = bool(tname) and re.match(r"^[\w-]+$", tname) is not None and tmux("has-session", "-t", "=" + tname)
    # Kein Blick aufs Dateialter: eine gerade beendete Session soll sich sofort löschen lassen
    if (pids or in_tmux) and not force:
        why = "läuft in tmux (%s)" % tname if in_tmux else \
            "läuft noch (PID %s)" % ", ".join(map(str, sorted(pids)))
        print("Session %s — nichts gelöscht." % why)
        return 3
    if in_tmux:
        tmux("kill-session", "-t", "=" + tname)
    stop(live_pids(ids))

    if kind == "tmux":
        tname = sid[5:]
    if kind == "pi":
        rm(os.path.realpath(sid.split(":", 1)[1]))
    if kind == "opencode":
        db = os.path.join(DATA, "opencode", "opencode.db")
        if os.path.isfile(db):
            con = sqlite3.connect(db, timeout=5)
            con.execute("PRAGMA foreign_keys=ON")
            con.execute("PRAGMA secure_delete=ON")
            with con:
                con.execute("delete from session where parent_id=?", (sid[3:],))
                if con.execute("delete from session where id=?", (sid[3:],)).rowcount:
                    removed.append(db + " (Zeilen)")
            con.close()
    if kind == "nano":
        wipe_nano(sid)
    if uid:
        u = glob.escape(uid)
        wipe_nano("cc-%s.json" % uid)
        for pattern in (os.path.join(glob.escape(projects), "*", u + "*"),
                        os.path.join(glob.escape(CLAUDE), "file-history", u),
                        os.path.join(glob.escape(CLAUDE), "session-env", u),
                        os.path.join(glob.escape(CLAUDE), "tasks", u),
                        os.path.join(glob.escape(CLAUDE), "todos", u + "*"),
                        os.path.join(glob.escape(CLAUDE), "debug", u + "*"),
                        os.path.join(glob.escape(CLAUDE), "telemetry", "*" + u + "*"),
                        os.path.join(glob.escape(TMPBASE), "claude-*", "*", u)):
            for p in glob.glob(pattern):
                rm(p)
        for state in glob.glob(os.path.join(glob.escape(CLAUDE), "jobs", "*", "state.json")):
            if (load(state) or {}).get("sessionId") == uid:
                rm(os.path.dirname(state))
        for reg in glob.glob(os.path.join(glob.escape(CLAUDE), "sessions", "*.json")):
            if (load(reg) or {}).get("sessionId") == uid:
                rm(reg)
                for key in glob.glob(glob.escape(reg[:-5]) + ".*.key"):
                    rm(key)
        wipe_history(uid)
    for bucket in glob.glob(os.path.join(glob.escape(projects), "*")):
        for side in (".clau-session-titles.json", ".clau-session-meta.json"):
            drop_keys(os.path.join(bucket, side), ids | {stem})
    for key in {stem, uid} - {""}:
        if "/" not in key and ":" not in key:
            for p in glob.glob(os.path.join(glob.escape(os.path.join(DATA, "clau", "usage")), glob.escape(key) + ".*")):
                rm(p)
    if tname and re.match(r"^[\w-]+$", tname):
        rm(os.path.join(CACHE, "clau", "tmux", tname + ".sh"))
        rm(os.path.join(CACHE, "clau", "tmux", tname + ".name"))
    if uid:
        for p in glob.glob(os.path.join(glob.escape(CACHE), "clau", "proxy", glob.escape(uid) + "-*.log")):
            rm(p)
    scan = os.path.join(CACHE, "clau", "sessionscan.json")
    data = load(scan)
    if isinstance(data, dict) and isinstance(data.get("files"), dict):
        before = len(data["files"])
        data["files"] = {k: v for k, v in data["files"].items() if os.path.exists(k)}
        if len(data["files"]) != before:
            rewrite(scan, json.dumps(data))
    # Gemerkte "letzte Session" im Arbeitsordner
    conf = os.path.join(cwd, ".clau.conf")
    if os.path.isfile(conf) and os.access(conf, os.W_OK):
        with open(conf, errors="surrogateescape") as f:
            text = f.read()
        new = text
        for s in ids:
            new = new.replace('CLAU_SESSION_ID="%s"' % s, 'CLAU_SESSION_ID=""')
        if new != text:
            rewrite(conf, new)
    print("✓ Gelöscht (%d Dateien/Einträge)." % len(removed))
    return 0


if __name__ == "__main__":
    sys.exit(main())
