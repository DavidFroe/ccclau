#!/usr/bin/env python3
"""Prozess- und Systemwerte für Sitzungsliste und Panel (Linux, über /proc; sonst leer).

  clau_proz.py sitzungen ID...   je ID mit laufendem Claude Code: ID<TAB>ort<TAB>speicher<TAB>zustand<TAB>anzahl
                                 ort = tmux | term, speicher = z. B. 313M (Prozess + Kindprozesse),
                                 zustand = arbeitet | bereit. ID darf ein Anfang der Sitzungs-ID sein (z. B. 8 Zeichen).
  clau_proz.py system            eine Zeile: cpu%<TAB>ram_used_kb<TAB>ram_total_kb<TAB>swap_used_kb<TAB>swap_total_kb<TAB>load1
  clau_proz.py zeile             lesbar: "CPU 12%  RAM 5.1/15.6 GB (33%)  Swap 0.4/2.0 GB"

Quelle der Zuordnung: ~/.claude/sessions/<pid>.json (sessionId, status busy/idle, tmux). Der Prozess muss leben.
"""
import glob
import json
import os
import sys
import time

CLAUDE_DIR = os.environ.get("CLAUDE_CONFIG_DIR") or os.path.join(os.path.expanduser("~"), ".claude")
CACHE = os.path.join(os.environ.get("XDG_CACHE_HOME") or os.path.join(os.path.expanduser("~"), ".cache"), "clau")
PAGE_KB = (os.sysconf("SC_PAGE_SIZE") // 1024) if hasattr(os, "sysconf") and os.name != "nt" else 4


def _lies(pfad):
    try:
        with open(pfad, encoding="utf-8") as f:
            return f.read()
    except OSError:
        return ""


def prozessbaum():
    """{pid: (ppid, rss_kb, comm)} aus /proc; leer ohne /proc."""
    aus = {}
    for d in glob.glob("/proc/[0-9]*"):
        try:
            pid = int(os.path.basename(d))
            stat = _lies(d + "/stat")
            if not stat:
                continue
            comm = stat[stat.index("(") + 1:stat.rindex(")")]
            rest = stat[stat.rindex(")") + 2:].split()
            ppid = int(rest[1])
            rss = int(_lies(d + "/statm").split()[1]) * PAGE_KB
            aus[pid] = (ppid, rss, comm)
        except (ValueError, IndexError):
            continue
    return aus


def baum_rss(pid, baum):
    kinder = {}
    for p, (pp, _r, _c) in baum.items():
        kinder.setdefault(pp, []).append(p)
    summe, stapel, gesehen = 0, [pid], set()
    while stapel:
        p = stapel.pop()
        if p in gesehen or p not in baum:
            continue
        gesehen.add(p)
        summe += baum[p][1]
        stapel.extend(kinder.get(p, []))
    return summe


def mb(kb):
    m = kb / 1024.0
    return ("%.1fG" % (m / 1024.0)) if m >= 1024 else ("%dM" % round(m))


def sitzungen(ids):
    baum = prozessbaum()
    if not baum:
        return []
    treffer = {}
    for pfad in glob.glob(os.path.join(CLAUDE_DIR, "sessions", "*.json")):
        try:
            d = json.loads(_lies(pfad))
            pid, sid = int(d["pid"]), d["sessionId"]
        except (ValueError, KeyError, TypeError):
            continue
        if pid not in baum or "claude" not in baum[pid][2].lower() and "node" not in baum[pid][2].lower():
            continue                                    # Prozess weg (oder PID wiederverwendet)
        t = treffer.setdefault(sid, {"rss": 0, "n": 0, "tmux": False, "busy": False})
        t["rss"] += baum_rss(pid, baum)
        t["n"] += 1
        t["tmux"] = t["tmux"] or bool(d.get("tmux"))
        t["busy"] = t["busy"] or d.get("status") == "busy"
    aus = []
    for i in ids:
        for sid, t in treffer.items():
            if sid.startswith(i):
                aus.append((i, "tmux" if t["tmux"] else "term", mb(t["rss"]), "arbeitet" if t["busy"] else "bereit", t["n"]))
                break
    return aus


def _cpu_zeiten():
    z = _lies("/proc/stat").split("\n", 1)[0].split()[1:]
    w = [int(x) for x in z]
    leer = w[3] + (w[4] if len(w) > 4 else 0)            # idle + iowait
    return sum(w[:8]), leer


def cpu_prozent():
    """Auslastung seit dem letzten Aufruf (Stand in der Cache-Datei); beim ersten Mal 0,2 s messen."""
    try:
        jetzt = _cpu_zeiten()
    except (OSError, ValueError, IndexError):
        return 0.0
    pfad = os.path.join(CACHE, "cpu.prev")
    alt = None
    try:
        a = _lies(pfad).split()
        if len(a) == 3 and time.time() - float(a[0]) < 30:
            alt = (int(a[1]), int(a[2]))
    except ValueError:
        alt = None
    if alt is None:
        time.sleep(0.2)
        alt, jetzt = jetzt, _cpu_zeiten()
    try:
        os.makedirs(CACHE, exist_ok=True)
        with open(pfad, "w", encoding="utf-8") as f:
            f.write("%f %d %d" % (time.time(), jetzt[0], jetzt[1]))
    except OSError:
        pass
    gesamt, leer = jetzt[0] - alt[0], jetzt[1] - alt[1]
    return max(0.0, min(100.0, 100.0 * (gesamt - leer) / gesamt)) if gesamt > 0 else 0.0


def speicher():
    m = {}
    for z in _lies("/proc/meminfo").splitlines():
        k, _, v = z.partition(":")
        try:
            m[k] = int(v.split()[0])
        except (ValueError, IndexError):
            pass
    gesamt = m.get("MemTotal", 0)
    frei = m.get("MemAvailable", m.get("MemFree", 0))
    sg = m.get("SwapTotal", 0)
    return gesamt - frei, gesamt, sg - m.get("SwapFree", 0), sg


def system():
    ru, rt, su, st = speicher()
    try:
        last = float(_lies("/proc/loadavg").split()[0])
    except (ValueError, IndexError):
        last = 0.0
    return cpu_prozent(), ru, rt, su, st, last


def gb(kb):
    return "%.1f" % (kb / 1048576.0)


def zeile():
    c, ru, rt, su, st, _l = system()
    if not rt:
        return ""
    s = "CPU %d%%  RAM %s/%s GB (%d%%)" % (round(c), gb(ru), gb(rt), round(100.0 * ru / rt))
    s += "  Swap %s/%s GB" % (gb(su), gb(st)) if st else "  Swap -"
    if 100.0 * ru / rt >= 90 or (st and 100.0 * su / st >= 80):
        s += "  ⚠"                                      # Speicher knapp
    return s


if __name__ == "__main__":
    cmd, args = (sys.argv[1] if len(sys.argv) > 1 else ""), sys.argv[2:]
    if cmd == "sitzungen":
        for z in sitzungen(args):
            print("\t".join(str(x) for x in z))
    elif cmd == "system":
        c, ru, rt, su, st, last = system()
        print("%d\t%d\t%d\t%d\t%d\t%.2f" % (round(c), ru, rt, su, st, last))
    elif cmd == "zeile":
        print(zeile())
