#!/usr/bin/env python3
"""Feste Nummern für Sessions, rechnerweit je Benutzer.

    printf '<zeit>\\t<sid>\\n' ... | session_ids.py <projects-ordner>   -> "<nr>\\t<sid>" je Zeile

Eine Session behält ihre Nummer, solange es sie gibt. Eine neue bekommt die kleinste freie; frei wird
eine Nummer erst, wenn Verlaufsdatei bzw. tmux-Sitzung wirklich weg sind (nicht schon, wenn sie in
einer Liste fehlt). Merkdatei: ~/.local/share/clau/session-ids.json, gesperrt gegen gleichzeitige Aufrufe.
"""
import glob
import json
import os
import re
import sqlite3
import subprocess
import sys
import tempfile

from clau_plattform import lock as sperren

HOME = os.path.expanduser("~")
DATA = os.environ.get("XDG_DATA_HOME") or os.path.join(HOME, ".local/share")
STORE = os.environ.get("CLAU_ID_FILE") or os.path.join(DATA, "clau", "session-ids.json")
NANO = os.path.join(HOME, ".nano_claude", "sessions")


def key_of(sid):
    """cc-<uuid>.json (Qode) und <uuid> (Claude) sind dieselbe Session."""
    m = re.match(r"^cc-(.+)\.json$", sid)
    return m.group(1) if m else sid


def exists(key, projects):
    try:
        if key.startswith("tmux:"):
            return subprocess.run(["tmux", "has-session", "-t", "=" + key[5:]], capture_output=True).returncode == 0
        if key.startswith(("pi:", "atomic:")):
            return os.path.exists(key.split(":", 1)[1])
        if key.startswith("oc:"):
            con = sqlite3.connect("file:%s?mode=ro" % os.path.join(DATA, "opencode", "opencode.db"), uri=True, timeout=2)
            try:
                return con.execute("select 1 from session where id=?", (key[3:],)).fetchone() is not None
            finally:
                con.close()
        if key.endswith(".json"):
            return os.path.exists(os.path.join(NANO, key))
        return os.path.exists(os.path.join(NANO, "cc-%s.json" % key)) or bool(
            glob.glob(os.path.join(glob.escape(projects), "*", glob.escape(key) + ".jsonl")))
    except Exception:
        return True      # im Zweifel behalten: eine Nummer darf nie versehentlich weitergereicht werden


def assign(ids, wanted, projects):
    """ids: {key: nr} (wird geändert). wanted: [(zeit, sid)]."""
    keys = {key_of(s) for _, s in wanted}
    for k in [k for k in ids if k not in keys]:
        if not exists(k, projects):
            del ids[k]
    used = set(ids.values())
    free = 1
    for _, sid in sorted(wanted, key=lambda w: -w[0]):       # beim ersten Mal: neueste = 1
        k = key_of(sid)
        if k in ids:
            continue
        # Aus der tmux-Sitzung ist inzwischen eine Session mit Verlauf geworden: Nummer mitnehmen
        old = "tmux:clau-" + k[:8]
        if not k.startswith("tmux:") and old in ids:
            ids[k] = ids.pop(old)
            continue
        while free in used:
            free += 1
        ids[k] = free
        used.add(free)
    return {sid: ids[key_of(sid)] for _, sid in wanted}


def main():
    projects = sys.argv[1]
    wanted = []
    for line in sys.stdin.read().splitlines():
        when, _, sid = line.partition("\t")
        if sid:
            wanted.append((int(when) if when.isdigit() else 0, sid))
    os.makedirs(os.path.dirname(STORE) or ".", exist_ok=True)
    with open(STORE + ".lock", "a") as lock:
        sperren(lock)
        try:
            with open(STORE) as f:
                ids = {k: v for k, v in json.load(f)["ids"].items() if isinstance(v, int)}
        except FileNotFoundError:
            ids = {}
        except Exception:
            os.replace(STORE, STORE + ".defekt")
            ids = {}
        before = dict(ids)
        result = assign(ids, wanted, projects)
        if ids != before:
            fd, tmp = tempfile.mkstemp(dir=os.path.dirname(STORE) or ".", suffix=".tmp")
            with os.fdopen(fd, "w") as f:
                json.dump({"v": 1, "ids": ids}, f, indent=1)
            os.replace(tmp, STORE)
    for sid, nr in result.items():
        print("%d\t%s" % (nr, sid))


if __name__ == "__main__":
    main()
