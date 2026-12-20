#!/usr/bin/env python3
"""
overlord.py — clau --overlord: mehrere clau-Systeme auf anderen Rechnern per SSH steuern.

Zwei Seiten:
  Overlord (steuernder Rechner):  add / list / remove / test / authline / run / status-all / panel
  Gegenstelle (Zielrechner):      agent <befehl> '<json>'   (festes Befehlsmenge, JSON-Ausgabe)

Zustand (nie im Repo):
  ~/.config/clau/overlord.json   {"name": {"ssh": "...", "clau": "clau", "beschreibung": "..."}}
  ~/.ssh/clau_overlord_<name>    eigener ed25519-Schlüssel je Rechner (ohne Passwort)
  ~/.cache/clau/overlord.log     jeder Fernaufruf: Zeit, Rechner, Befehl (ohne Inhalte)

Sicherheit: nur Schlüsselanmeldung, BatchMode (kein Passwort-Prompt bei Fernaufrufen),
StrictHostKeyChecking=yes, feste Befehlsmenge auf der Gegenstelle (kein freies bash),
Namen/Pfade nie ungeprüft in eine Shell (Allowlist + shlex.quote).
"""

import concurrent.futures
import json
import os
import shlex
import subprocess
import signal
import re
import sys
import time
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
# clau-Repo (clau.sh, git): als Plugin liegt diese Datei in <clau>/plugins/overlord/
ROOT = os.environ.get("CLAU_DIR") or os.path.abspath(os.path.join(HERE, "..", ".."))

# ── Pfade (per Umgebung überschreibbar, für Tests) ────────────────────────────
def _home():
    return os.environ.get("HOME") or os.path.expanduser("~")

def cfg_path():
    return os.environ.get("OVERLORD_CONFIG") or os.path.join(
        os.environ.get("XDG_CONFIG_HOME") or os.path.join(_home(), ".config"), "clau", "overlord.json")

def log_path():
    return os.environ.get("OVERLORD_LOG") or os.path.join(
        os.environ.get("XDG_CACHE_HOME") or os.path.join(_home(), ".cache"), "clau", "overlord.log")

def ssh_dir():
    return os.environ.get("OVERLORD_SSH_DIR") or os.path.join(_home(), ".ssh")

def clau_bin():
    return os.environ.get("CLAU_BIN") or os.path.join(ROOT, "clau.sh")

# Feste Befehlsmenge der Gegenstelle — nichts anderes wird ausgeführt.
AGENT_BEFEHLE = ("status", "sessions", "panel", "verlauf", "beenden", "verlaeufe", "presets", "endpunkte", "sitzungsliste", "uebernehmen", "anhaengen", "spawn", "send", "lesen", "stop", "update",
                 "plugins", "plugin_schalten", "plugin_update", "plugin_installieren", "rechner", "weiter",
                 "preset_anlegen", "preset_aendern", "preset_loeschen", "spawn_ergebnis")
# Zerstörende Aktionen: der Overlord verlangt vor dem Aufruf eine Bestätigung des Menschen.
ZERSTOEREND = ("stop", "update", "beenden", "preset_aendern", "preset_loeschen")

# ── Konfiguration ─────────────────────────────────────────────────────────────

def load():
    try:
        with open(cfg_path()) as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}

def save(d):
    os.makedirs(os.path.dirname(cfg_path()), exist_ok=True)
    tmp = cfg_path() + ".tmp"
    with open(tmp, "w") as f:
        json.dump(d, f, indent=2, ensure_ascii=False)
    os.replace(tmp, cfg_path())

def log_call(name, befehl):
    """Nur Zeit/Rechner/Befehl — keine Argumente, keine Auftragstexte."""
    try:
        os.makedirs(os.path.dirname(log_path()), exist_ok=True)
        with open(log_path(), "a") as f:
            f.write(f"{datetime.now().isoformat(timespec='seconds')} {name} {befehl}\n")
    except Exception:
        pass

# ── Schlüssel ─────────────────────────────────────────────────────────────────

def key_paths(name):
    base = os.path.join(ssh_dir(), f"clau_overlord_{name}")
    return base, base + ".pub"

def gen_key(name):
    priv, pub = key_paths(name)
    os.makedirs(ssh_dir(), exist_ok=True)
    if not os.path.exists(priv):
        subprocess.run(["ssh-keygen", "-t", "ed25519", "-N", "", "-C", f"clau-overlord-{name}",
                        "-f", priv, "-q"], check=True)
    os.chmod(priv, 0o600)
    with open(pub) as f:
        return f.read().strip()

def read_pub(name):
    _, pub = key_paths(name)
    try:
        with open(pub) as f:
            return f.read().strip()
    except Exception:
        return ""

# ── SSH ───────────────────────────────────────────────────────────────────────

def ssh_prefix(name, entry, batch=True, timeout=10):
    priv, _ = key_paths(name)
    args = ["ssh", "-i", priv, "-o", "IdentitiesOnly=yes",
            "-o", "StrictHostKeyChecking=yes", "-o", f"ConnectTimeout={int(timeout)}"]
    if batch:
        args += ["-o", "BatchMode=yes", "-o", "NumberOfPasswordPrompts=0"]
    if str(entry.get("port") or "").isdigit() and entry.get("port") not in (22, "22"):
        args += ["-p", str(entry["port"])]
    args.append(entry["ssh"])
    return args

def remote_cmd(entry, befehl, args_json):
    """Befehl für die Gegenstelle. befehl kommt aus der Allowlist, JSON wird gequotet."""
    return f"{shlex.quote(entry.get('clau') or 'clau')} --overlord-agent {befehl} {shlex.quote(args_json)}"

MAX_TIEFE = 4   # höchstens so viele Overlord-Stufen hintereinander (Schutz vor Schleifen)

def run_remote(name, befehl, args=None, timeout=15, _tiefe=0):
    """Führt `clau --overlord-agent <befehl>` per SSH auf dem Zielrechner aus.
    name darf ein Pfad "mitte/ziel" sein (Kaskade): die mittlere Instanz reicht den Befehl an ihren Rechner weiter.
    Liefert (ok, obj) — obj ist das geparste JSON oder ein Fehler-Objekt."""
    if "/" in name:
        erst, rest = name.split("/", 1)
        if _tiefe >= MAX_TIEFE:
            return False, {"ok": False, "fehler": f"Kaskade zu tief (höchstens {MAX_TIEFE} Stufen)"}
        ok, obj = run_remote(erst, "weiter", {"rechner": rest, "befehl": befehl, "args": args or {},
                                              "tiefe": _tiefe + 1, "timeout": timeout},
                             timeout=timeout + 10, _tiefe=_tiefe)
        if not ok:
            return False, obj
        inner = obj.get("ergebnis")
        if not isinstance(inner, dict):
            return False, {"ok": False, "fehler": "Zwischenstufe lieferte kein Ergebnis"}
        return inner.get("ok", True), inner
    d = load()
    if name not in d:
        return False, {"ok": False, "fehler": f"Rechner unbekannt: {name}"}
    entry = d[name]
    cmd = ssh_prefix(name, entry, batch=True, timeout=timeout) + [remote_cmd(entry, befehl, json.dumps(args or {}))]
    log_call(name, befehl)
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout + 5)
    except subprocess.TimeoutExpired:
        return False, {"ok": False, "fehler": f"Zeitüberschreitung ({timeout}s) bei {name}"}
    out = (p.stdout or "").strip()
    if p.returncode != 0:
        return False, {"ok": False, "fehler": (p.stderr or out or f"ssh-Exit {p.returncode}").strip()[:400],
                       "exit": p.returncode}
    try:
        obj = json.loads(out)
    except ValueError:
        return False, {"ok": False, "fehler": "Gegenstelle lieferte kein JSON", "roh": out[:400]}
    return obj.get("ok", True), obj

def status_parallel(names, timeout=8):
    """Status mehrerer Rechner parallel, Zeitlimit je Rechner. {name: status-obj}"""
    res = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, len(names))) as ex:
        fut = {ex.submit(run_remote, n, "status", {}, timeout): n for n in names}
        for f in concurrent.futures.as_completed(fut):
            n = fut[f]
            _, obj = f.result()
            res[n] = obj
    return res

# ── Gegenstelle (läuft auf dem Zielrechner) ───────────────────────────────────

def _tmux(*args, input_text=None, timeout=10):
    return subprocess.run(["tmux", *args], capture_output=True, text=True,
                          input=input_text, timeout=timeout)

def _tmux_sessions():
    try:
        r = _tmux("list-sessions", "-F", "#{session_name}")
        return [l for l in r.stdout.splitlines() if l.startswith("clau-")]
    except Exception:
        return []

def _clau_revision():
    try:
        n = subprocess.run(["git", "-C", ROOT, "rev-list", "--count", "HEAD"],
                           capture_output=True, text=True).stdout.strip()
        h = subprocess.run(["git", "-C", ROOT, "rev-parse", "--short", "HEAD"],
                           capture_output=True, text=True).stdout.strip()
        return f"{n} ({h})"
    except Exception:
        return "?"

def _clau_release():
    try:
        with open(os.path.join(ROOT, "clau.sh"), errors="replace") as f:
            for line in f:
                if line.startswith('CLAU_RELEASE='):
                    return line.split("=", 1)[1].strip().strip('"')
    except Exception:
        pass
    return "?"

def agent_status(_a):
    tmux_ok = subprocess.run(["tmux", "-V"], capture_output=True).returncode == 0
    return {"ok": True, "clau": _clau_release(), "revision": _clau_revision(),
            "tmux": tmux_ok, "sessions": len(_tmux_sessions()),
            "zeit": datetime.now().isoformat(timespec="seconds")}

def agent_sessions(_a):
    out = []
    for s in _tmux_sessions():
        try:
            r = _tmux("list-panes", "-s", "-t", "=" + s, "-F", "#{pane_current_path}")
            pfad = r.stdout.splitlines()[0] if r.stdout.strip() else ""
        except Exception:
            pfad = ""
        out.append({"sitzung": s, "ordner": pfad})
    return {"ok": True, "sessions": out}

def agent_panel(_a):
    """Nur lesend: alles, was clau --panel auf diesem Rechner zeigt — clau-Sitzungen (clau --spawn-list),
    Läufe ohne tmux (Headless, Plugin-Agenten, Terminal) und Systemlast."""
    erg = {"ok": True, "clau": _clau_release(), "revision": _clau_revision()}
    try:
        p = subprocess.run([clau_bin(), "--spawn-list"], capture_output=True, text=True, timeout=20,
                           env=dict(os.environ, CLAU_LANG=os.environ.get("CLAU_LANG", "de"), NO_COLOR="1"))
        erg["sitzungen"] = [z.rstrip() for z in p.stdout.splitlines()
                            if z.strip() and not z.lstrip().startswith(("Name", "Keine", "No "))][:40]
    except Exception as e:
        erg["sitzungen"], erg["fehler_sitzungen"] = [], str(e)[:200]
    try:
        sys.path.insert(0, ROOT)
        import clau_proz
        erg["ohne_tmux"] = [list(z) for z in clau_proz.ohne_tmux()][:40]
        c, ru, rt, su, st, last = clau_proz.system()
        erg["system"] = {"cpu": round(c), "ram_mb": ru // 1024, "ram_gesamt_mb": rt // 1024,   # system() liefert kB
                         "last": round(last, 2)}
    except Exception as e:
        erg["ohne_tmux"], erg["fehler_proz"] = [], str(e)[:200]
    return erg


def panel_parallel(names=None, timeout=8):
    """panel aller (oder der genannten) Rechner parallel; [{name, ok, ...}] in Listenreihenfolge."""
    d = load()
    sel = [n for n in (names or list(d)) if n in d]
    res = {}
    if sel:
        with concurrent.futures.ThreadPoolExecutor(max_workers=len(sel)) as ex:
            fut = {ex.submit(run_remote, n, "panel", {}, timeout): n for n in sel}
            for f in concurrent.futures.as_completed(fut):
                res[fut[f]] = f.result()[1]
    return [dict(res.get(n, {}), name=n, beschreibung=d[n].get("beschreibung", "")) for n in sel]


def cmd_panel(js=False, timeout=8):
    alle = panel_parallel(timeout=timeout)
    if js:
        print(json.dumps(alle, ensure_ascii=False)); return 0
    for r in alle:
        if not r.get("ok"):
            print(f"── {r['name']}: nicht erreichbar ({str(r.get('fehler') or '')[:80]})"); continue
        sy = r.get("system") or {}
        print(f"── {r['name']}  clau {r.get('clau')} · {r.get('revision')}  CPU {sy.get('cpu', '?')}%  "
              f"RAM {sy.get('ram_mb', 0) / 1024:.1f}/{sy.get('ram_gesamt_mb', 0) / 1024:.1f} GB")
        for z in r.get("sitzungen") or []:
            print("   " + z)
        for z in r.get("ohne_tmux") or []:
            pid, art, name, modell, ram, sek, zustand, ordner = (list(z) + [""] * 8)[:8]
            print(f"   ohne tmux  {zustand:9} {art:12} {name:20} {modell:18} {ram:6} {ordner}  pid {pid}")
        if not (r.get("sitzungen") or r.get("ohne_tmux")):
            print("   (keine laufenden Sitzungen)")
    return 0


def _ohne_tmux_pids():
    """{pid: eintrag} der Läufe ohne tmux, wie sie das Panel zeigt (nur diese darf der Overlord anfassen)."""
    sys.path.insert(0, ROOT)
    import clau_proz
    return {int(z[0]): z for z in clau_proz.ohne_tmux()}


def _transkript(pid):
    """Pfad der Sitzungs-Aufzeichnung (~/.claude/projects/<ordner>/<sitzung>.jsonl) für einen Lauf ohne tmux."""
    import clau_proz
    d = json.loads(clau_proz._lies(os.path.join(clau_proz.CLAUDE_DIR, "sessions", f"{pid}.json")) or "{}")
    sid, cwd = d.get("sessionId") or "", d.get("cwd") or ""
    if not re.fullmatch(r"[0-9a-fA-F-]{8,64}", sid) or not cwd:
        return ""
    enc = re.sub(r"[^A-Za-z0-9]", "-", cwd)
    return os.path.join(clau_proz.CLAUDE_DIR, "projects", enc, sid + ".jsonl")


def agent_verlauf(a):
    """Nur lesend: letzte Nachrichten einer Sitzung OHNE tmux (Terminal/Headless) aus ihrer Aufzeichnung."""
    try:
        pid = int(a.get("pid"))
    except (TypeError, ValueError):
        return {"ok": False, "fehler": "pid fehlt"}
    n = max(1, min(60, int(a.get("zeilen") or 12)))
    if pid not in _ohne_tmux_pids():
        return {"ok": False, "fehler": f"PID {pid} ist kein clau-Lauf ohne tmux (siehe panel)"}
    pfad = _transkript(pid)
    if not pfad or not os.path.isfile(pfad):
        return {"ok": False, "fehler": "keine Aufzeichnung gefunden"}
    try:
        with open(pfad, "rb") as f:
            f.seek(0, 2)
            f.seek(max(0, f.tell() - 400000))
            zeilen = f.read().decode("utf-8", "replace").splitlines()[1:]
    except OSError as e:
        return {"ok": False, "fehler": str(e)[:200]}
    aus = []
    for z in zeilen:
        try:
            o = json.loads(z)
            m = o.get("message") or {}
            rolle = o.get("type")
            if rolle not in ("user", "assistant"):
                continue
            c = m.get("content")
            if isinstance(c, list):
                c = " ".join(b.get("text", "") for b in c if isinstance(b, dict) and b.get("type") == "text")
            c = " ".join(str(c or "").split())
            if c:
                aus.append(f"{rolle}: {c[:300]}")
        except (ValueError, AttributeError):
            continue
    return {"ok": True, "pid": pid, "nachrichten": aus[-n:],
            "hinweis": "Nur lesen: Text senden geht bei Läufen ohne tmux nicht."}


def _lebt(pid):
    """Prozess existiert und ist kein Zombie (ein beendeter, noch nicht abgeholter Prozess gilt als beendet)."""
    try:
        with open(f"/proc/{pid}/stat") as f:
            st = f.read()
        return st[st.rindex(")") + 2:][:1] != "Z"
    except (OSError, ValueError):
        return False


def agent_beenden(a):
    """Beendet einen Lauf ohne tmux, der im Panel steht (SIGTERM; mit hart=true danach SIGKILL)."""
    try:
        pid = int(a.get("pid"))
    except (TypeError, ValueError):
        return {"ok": False, "fehler": "pid fehlt"}
    if pid not in _ohne_tmux_pids():
        return {"ok": False, "fehler": f"PID {pid} ist kein clau-Lauf ohne tmux (siehe panel) – nichts beendet"}
    import clau_proz
    baum, vorfahr, p = clau_proz.prozessbaum(), set(), os.getpid()
    while p in baum and p not in vorfahr:
        vorfahr.add(p)
        p = baum[p][0]
    if pid == os.getpid() or pid in vorfahr:
        return {"ok": False, "fehler": "Dieser Lauf führt gerade diese Anfrage aus – nicht beendet"}
    try:
        os.kill(pid, signal.SIGTERM)
    except ProcessLookupError:
        return {"ok": True, "pid": pid, "zustand": "schon beendet"}
    except OSError as e:
        return {"ok": False, "fehler": str(e)[:200]}
    for _ in range(25):
        time.sleep(0.2)
        if not _lebt(pid):
            return {"ok": True, "pid": pid, "zustand": "beendet"}
    if a.get("hart") in (True, "true", 1, "1"):
        try:
            os.kill(pid, signal.SIGKILL)
        except OSError:
            pass
        time.sleep(0.5)
        return {"ok": True, "pid": pid, "zustand": "beendet (hart)"}
    return {"ok": False, "pid": pid, "zustand": "läuft noch",
            "hinweis": "SIGTERM gesendet, Prozess lebt noch; mit hart=true erzwingen (nach Bestätigung)"}


def agent_verlaeufe(a):
    """Nur lesend: gespeicherte Claude-Code-Sitzungen je Projektordner, jüngste zuerst (mit Hinweis auf Weggelassenes)."""
    sys.path.insert(0, ROOT)
    import clau_proz
    n = max(1, min(200, int(a.get("anzahl") or 30)))
    wurzel = os.path.join(clau_proz.CLAUDE_DIR, "projects")
    alle = []
    try:
        for proj in os.listdir(wurzel):
            d = os.path.join(wurzel, proj)
            if not os.path.isdir(d):
                continue
            for f in os.listdir(d):
                if f.endswith(".jsonl"):
                    try:
                        st = os.stat(os.path.join(d, f))
                    except OSError:
                        continue
                    alle.append((st.st_mtime, proj, f[:-6], st.st_size))
    except OSError:
        return {"ok": True, "gesamt": 0, "sitzungen": [], "projekte": {}}
    alle.sort(reverse=True)
    je = {}
    for _t, proj, _i, _g in alle:
        je[proj] = je.get(proj, 0) + 1
    return {"ok": True, "gesamt": len(alle), "gezeigt": min(n, len(alle)), "weggelassen": max(0, len(alle) - n),
            "projekte": je,
            "sitzungen": [{"projekt": proj, "id": i[:8], "mb": round(g / 1048576, 1),
                           "geaendert": datetime.fromtimestamp(t).isoformat(timespec="minutes")} for t, proj, i, g in alle[:n]]}


def _sessions_json():
    """Die Sitzungen, die 'clau' dort im Menü m zeigt (clau --sessions-json all), jüngste zuerst."""
    p = subprocess.run([clau_bin(), "--sessions-json", "all"], capture_output=True, text=True, timeout=90,
                       env=dict(os.environ, NO_COLOR="1"))
    aus = []
    for z in p.stdout.splitlines():
        try:
            o = json.loads(z)
        except ValueError:
            continue
        if isinstance(o, dict) and o.get("sid"):
            aus.append(o)
    return sorted(aus, key=lambda o: o.get("epoch") or 0, reverse=True)


def _laufende_pids():
    """{sitzungs-id: pid} der Läufe ohne tmux (Terminal/Headless)."""
    import clau_proz
    aus = {}
    for pid in _ohne_tmux_pids():
        try:
            d = json.loads(clau_proz._lies(os.path.join(clau_proz.CLAUDE_DIR, "sessions", f"{pid}.json")) or "{}")
        except ValueError:
            continue
        if d.get("sessionId"):
            aus[d["sessionId"]] = pid
    return aus


def agent_sitzungsliste(a):
    """Nur lesend: was 'clau' dort im Menü m zeigt – mit Zustand: tmux (anhängbar) / terminal (läuft ohne tmux) / gespeichert."""
    sys.path.insert(0, ROOT)
    n = max(1, min(100, int(a.get("anzahl") or 30)))
    alle = _sessions_json()
    tm = set(_tmux_sessions())
    pids = _laufende_pids()
    aus = []
    for o in alle[:n]:
        sid = str(o["sid"])
        tname = "clau-" + sid[:8]
        z = "tmux" if tname in tm else ("terminal" if sid in pids else "gespeichert")
        aus.append({"sid": sid, "zustand": z, "tmux": tname if z == "tmux" else "", "pid": pids.get(sid, 0),
                    "name": str(o.get("name") or "")[:60], "modell": o.get("model") or "", "harness": o.get("harness") or "claude",
                    "ordner": o.get("cwd") or "", "geaendert": o.get("mtime") or "", "tokens": o.get("tokens") or 0,
                    "vorschau": str(o.get("preview") or "")[:80]})
    return {"ok": True, "gesamt": len(alle), "gezeigt": len(aus), "weggelassen": max(0, len(alle) - len(aus)), "sitzungen": aus}


SID_RE = re.compile(r"[0-9a-fA-F-]{8,64}")


def agent_uebernehmen(a):
    """Lädt eine gespeicherte Claude-Sitzung als tmux-Sitzung (clau --resume), damit man sich anhängen kann."""
    sys.path.insert(0, ROOT)
    sid = str(a.get("sid") or "")
    if not SID_RE.fullmatch(sid):
        return {"ok": False, "fehler": "sid ungültig"}
    o = next((x for x in _sessions_json() if x.get("sid") == sid), None)
    if not o:
        return {"ok": False, "fehler": "Sitzung unbekannt (siehe sitzungsliste)"}
    if (o.get("harness") or "claude") != "claude":
        return {"ok": False, "fehler": f"Harness {o.get('harness')}: nur Claude-Sitzungen lassen sich übernehmen"}
    tname = "clau-" + sid[:8]
    if tname in _tmux_sessions():
        return {"ok": True, "tmux": tname, "zustand": "läuft schon in tmux"}
    pid = _laufende_pids().get(sid)
    if pid:
        return {"ok": False, "fehler": f"Die Sitzung läuft noch im Terminal (PID {pid}). Erst beenden (beenden_pid), sonst gibt es zwei Kopien."}
    cwd = str(o.get("cwd") or "")
    if not os.path.isdir(cwd):
        return {"ok": False, "fehler": f"Ordner existiert nicht: {cwd}"}
    r = _tmux("new-session", "-d", "-s", tname, "-c", cwd, f"{shlex.quote(clau_bin())} --resume {sid}")
    if r.returncode != 0:
        return {"ok": False, "fehler": "tmux: " + (r.stderr.strip() or "Start fehlgeschlagen")[:200]}
    return {"ok": True, "tmux": tname, "zustand": "als tmux geladen", "ordner": cwd}


def agent_presets(_a):
    """Nur lesend: Subagenten-Presets dieses Rechners (ohne Prompt-Text)."""
    sys.path.insert(0, ROOT)
    import rollen
    return {"ok": True, "presets": [{k: x.get(k, "") for k in ("name", "harness", "modell", "effort", "info", "tools", "sandbox",
                                                                 "sandbox_mem", "sandbox_cpu", "sandbox_zeit", "max_turns", "budget_usd", "budget_tokens", "screenshot", "screenshot_max") if x.get(k, "") != "" or k in ("name", "harness", "modell", "effort", "info")}
                                    for x in rollen.presets()],
            "hinweis": "starten mit preset=NAME geht nur für harness=claude (--spawn startet nur Claude Code)"}


def _preset_args(a):
    """Eingabe des MCP (deutsche Feldnamen) → Felder des Preset-Assistenten (rollen.assistent)."""
    felder = ("name", "modell", "harness", "effort", "werkzeuge", "sandbox", "sandbox_mem", "sandbox_cpu", "sandbox_zeit", "max_turns",
              "budget_usd", "budget_tokens", "screenshot", "screenshot_max", "beschreibung", "prompt")
    return {k: a[k] for k in felder if a.get(k) not in (None, "")}


def _preset_aktion(aktion, a):
    sys.path.insert(0, ROOT)
    import rollen
    if aktion in ("aendern", "loeschen") and a.get("bestaetigt") is not True:
        return {"ok": False, "fehler": f"Preset {aktion}: ZERSTÖREND – nur nach ausdrücklicher Bestätigung des Menschen (bestaetigt=true)"}
    if not a.get("name"):
        return {"ok": False, "fehler": "name fehlt"}
    return rollen.assistent(aktion, _preset_args(a), erzwingen=a.get("erzwingen") is True)


def agent_preset_anlegen(a):
    """Preset anlegen; das Modell wird live gegen QuiteQue geprüft (unbekannt/ausgefallen → klare Ablehnung)."""
    return _preset_aktion("anlegen", a)


def agent_preset_aendern(a):
    return _preset_aktion("aendern", a)


def agent_preset_loeschen(a):
    return _preset_aktion("loeschen", a)


def agent_spawn_ergebnis(a):
    """Wie clau --spawn-result --json [--wait]: Auswertung einer Spawn-Sitzung ohne das Protokoll selbst zu lesen."""
    sitz = str(a.get("sitzung") or "")
    if not re.fullmatch(r"[0-9A-Za-z_.-]{1,60}", sitz):
        return {"ok": False, "fehler": "sitzung (id8 oder Name) fehlt oder ist ungültig"}
    wait = max(0, min(3000, int(a.get("wait_sek") or 0)))
    cmd = [sys.executable, os.path.join(ROOT, "spawn_auswertung.py"), sitz, "--json"] + (["--wait", str(wait)] if wait else [])
    p = subprocess.run(cmd, capture_output=True, text=True, timeout=wait + 40)
    try:
        d = json.loads(p.stdout)
    except ValueError:
        return {"ok": False, "fehler": (p.stderr or p.stdout).strip()[:300] or "keine Auswertung"}
    d["ok"] = True
    if p.returncode == 3:
        d["zeitlimit"] = True
    return d


def agent_endpunkte(_a):
    """Nur lesend: Endpunkte/Anbieter und ob sie eingerichtet sind (nie Schlüssel)."""
    p = subprocess.run([sys.executable, os.path.join(ROOT, "endpunkte.py"), "liste"], capture_output=True, text=True, timeout=20)
    out = []
    for z in p.stdout.splitlines():
        t = z.split("\t")
        if len(t) >= 3:
            out.append({"id": t[0], "name": t[1], "status": t[2], "hinweis": t[3] if len(t) > 3 else ""})
    return {"ok": p.returncode == 0, "endpunkte": out}


def agent_spawn(a):
    auftrag = str(a.get("auftrag") or "").strip()
    if a.get("preset"):
        sys.path.insert(0, ROOT)
        import rollen
        pr = rollen.preset(str(a["preset"]))
        if not pr:
            return {"ok": False, "fehler": f"Preset unbekannt: {a['preset']} (siehe presets)"}
        if (pr.get("harness") or "claude") != "claude":
            return {"ok": False, "fehler": f"Preset {pr['name']} nutzt harness={pr.get('harness')}; --spawn startet nur Claude Code"}
        a = dict(a, modell=a.get("modell") or pr.get("modell"), effort=a.get("effort") or pr.get("effort"))
        a["_preset"] = pr["name"]
        if pr.get("prompt") and auftrag:
            auftrag = str(pr["prompt"]).strip() + "\n\n" + auftrag
    ordner = os.path.abspath(os.path.expanduser(str(a.get("ordner") or os.getcwd())))
    if not auftrag:
        return {"ok": False, "fehler": "auftrag fehlt"}
    if not os.path.isdir(ordner):
        return {"ok": False, "fehler": f"Ordner existiert nicht: {ordner}"}
    name = str(a.get("name") or os.path.basename(ordner) or "spawn")
    cmd = [clau_bin(), "--spawn", "--name", name, "-f", ordner]
    if a.get("modell"):
        cmd += ["-m", str(a["modell"])]
    if a.get("effort"):
        cmd += ["--effort", str(a["effort"])]
    if a.get("_preset"):
        cmd += ["--preset", a["_preset"]]            # Werkzeuge und Sandbox-Grenzen des Presets (Modell/Effort stehen schon oben)
    tools = a.get("werkzeuge") or a.get("tools")
    if tools:
        if not re.fullmatch(r"[A-Za-z0-9_,:.*-]+", str(tools)):
            return {"ok": False, "fehler": "werkzeuge erwartet Werkzeugnamen mit Komma, z. B. Read,Glob,Grep"}
        cmd += ["--tools", str(tools)]
    if a.get("sandbox"):
        cmd += ["--sandbox"]
    if a.get("screenshot"):
        cmd += ["--screenshot"]
    for k, o in (("max_turns", "--max-turns"), ("sandbox_mem", "--sandbox-mem"), ("sandbox_cpu", "--sandbox-cpu"), ("sandbox_zeit", "--sandbox-zeit"),
                 ("screenshot_max", "--screenshot-max"), ("budget_tokens", "--budget-tokens"), ("budget_usd", "--budget-usd")):
        if a.get(k):
            if not re.fullmatch(r"[0-9]+(\.[0-9]+)?[KMGT%]?", str(a[k])):
                return {"ok": False, "fehler": f"{k}: ungültiger Wert {a[k]!r}"}
            cmd += [o, str(a[k])]
    cmd += ["-p", auftrag]
    p = subprocess.run(cmd, cwd=ordner, capture_output=True, text=True, timeout=120)
    out = p.stdout
    sid = next((l.split("Session:", 1)[1].strip() for l in out.splitlines() if "Session:" in l), "")
    if p.returncode != 0 or not sid:
        return {"ok": False, "fehler": (p.stderr or out).strip()[:400]}
    return {"ok": True, "session": sid, "tmux": f"clau-{sid[:8]}", "ordner": ordner}

def agent_send(a):
    sitz = str(a.get("sitzung") or "")
    text = str(a.get("text") or "")
    if not sitz or not text:
        return {"ok": False, "fehler": "sitzung und text erforderlich"}
    buf = f"overlord-{sitz}"
    r = _tmux("load-buffer", "-b", buf, "-", input_text=text)
    if r.returncode != 0:
        return {"ok": False, "fehler": f"tmux: {r.stderr.strip()}"}
    _tmux("paste-buffer", "-p", "-d", "-b", buf, "-t", "=" + sitz)
    time.sleep(0.3)
    _tmux("send-keys", "-t", "=" + sitz, "Enter")
    return {"ok": True, "sitzung": sitz}

def agent_lesen(a):
    sitz = str(a.get("sitzung") or "")
    n = max(1, min(500, int(a.get("zeilen") or 50)))
    if not sitz:
        return {"ok": False, "fehler": "sitzung fehlt"}
    r = _tmux("capture-pane", "-p", "-t", "=" + sitz)
    if r.returncode != 0:
        return {"ok": False, "fehler": f"Sitzung nicht erreichbar: {r.stderr.strip()}"}
    lines = [l for l in r.stdout.splitlines()]
    return {"ok": True, "sitzung": sitz, "zeilen": lines[-n:]}

def agent_stop(a):
    sitz = str(a.get("sitzung") or "")
    if not sitz:
        return {"ok": False, "fehler": "sitzung fehlt"}
    for _ in range(2):
        _tmux("send-keys", "-t", "=" + sitz, "C-c")
        time.sleep(0.4)
    for _ in range(20):
        if not _tmux_sessions() or sitz not in _tmux_sessions():
            return {"ok": True, "sitzung": sitz, "zustand": "beendet"}
        time.sleep(0.3)
    _tmux("kill-session", "-t", "=" + sitz)
    return {"ok": True, "sitzung": sitz, "zustand": "beendet (hart)"}

def agent_update(_a):
    p = subprocess.run(["git", "-C", ROOT, "pull", "--ff-only"],
                       capture_output=True, text=True, timeout=120)
    return {"ok": p.returncode == 0, "exit": p.returncode,
            "out": (p.stdout or p.stderr).strip()[:400], "revision": _clau_revision()}

# ── Plugins auf der Gegenstelle (für KI-Agenten: kleine, feste, JSON-Antworten) ────

def _plugins_modul():
    """plugins.py der Gegenstelle laden (liest dieselben Ordner/Einstellungen wie clau selbst)."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("clau_plugins_remote", os.path.join(ROOT, "plugins.py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m

def _plugin_name(a, m, key="plugin", pflicht=True):
    n = str(a.get(key) or "")
    if not n:
        return None, ({"ok": False, "fehler": f"{key} fehlt"} if pflicht else None)
    if not m.NAME_RE.match(n):
        return None, {"ok": False, "fehler": "Pluginname ungültig"}
    return n, None

def agent_plugins(_a):
    m = _plugins_modul()
    out = []
    for p in m.finden():
        e = {"name": p["name"], "titel": p.get("titel", ""), "ort": p.get("ort", ""),
             "an": m.aktiv(p["name"]) == "1", "schalter": p.get("schalter", "")}
        if p.get("repo"):
            e["quelle"] = m._git_origin(p["ordner"]) or "(lokal)"
            e["commit"] = (m._git_head(p["ordner"]) or "")[:8]
        out.append(e)
    return {"ok": True, "plugins": out, "katalog": sorted(m.KATALOG)}

def agent_plugin_schalten(a):
    m = _plugins_modul()
    n, fehler = _plugin_name(a, m)
    if fehler:
        return fehler
    if not any(p["name"] == n for p in m.finden()):
        return {"ok": False, "fehler": f"Plugin nicht installiert: {n}"}
    if not isinstance(a.get("an"), bool):
        return {"ok": False, "fehler": "an muss true oder false sein"}
    m.setze_aktiv(n, "1" if a["an"] else "0")
    return {"ok": True, "plugin": n, "an": a["an"], "hinweis": "gilt für neu gestartete clau-Sitzungen"}

def _plugins_py(*args, timeout=300):
    p = subprocess.run([sys.executable, os.path.join(ROOT, "plugins.py"), *args], capture_output=True,
                       text=True, timeout=timeout, stdin=subprocess.DEVNULL)
    return {"ok": p.returncode == 0, "exit": p.returncode, "out": (p.stdout + p.stderr).strip()[-600:]}

def agent_plugin_update(a):
    m = _plugins_modul()
    n, fehler = _plugin_name(a, m, pflicht=False)
    if fehler:
        return fehler
    return _plugins_py("update", *([n] if n else []))

def agent_plugin_installieren(a):
    """Nur Kurznamen aus dem festen Katalog – nie eine frei wählbare URL (kein Fremdcode aus der Ferne)."""
    m = _plugins_modul()
    n, fehler = _plugin_name(a, m)
    if fehler:
        return fehler
    if n not in m.KATALOG:
        return {"ok": False, "fehler": f"nicht im Katalog: {n}", "katalog": sorted(m.KATALOG)}
    return _plugins_py("add", n, "--yes")

def agent_rechner(_a):
    """Welche Rechner stehen unter dieser Instanz? (nur Namen + Beschreibung, nie SSH-Ziele)"""
    d = load()
    return {"ok": True, "rechner": [{"name": n, "beschreibung": e.get("beschreibung", "")} for n, e in sorted(d.items())]}

def agent_weiter(a):
    """Kaskade: Befehl an einen Rechner (oder Pfad mitte/ziel) dieser Instanz weiterreichen. Dieselbe feste Befehlsliste."""
    ziel = str(a.get("rechner") or "")
    befehl = str(a.get("befehl") or "")
    try:
        tiefe = int(a.get("tiefe") or 0)
        zeit = max(5, min(int(a.get("timeout") or 15), 300))
    except (TypeError, ValueError):
        return {"ok": False, "fehler": "tiefe/timeout ungültig"}
    if not ziel or not all(_valid_name(t) for t in ziel.split("/")):
        return {"ok": False, "fehler": "rechner ungültig"}
    if befehl not in AGENT_BEFEHLE or befehl in ("weiter", "anhaengen"):
        return {"ok": False, "fehler": f"Befehl nicht erlaubt: {befehl}"}
    if tiefe > MAX_TIEFE:
        return {"ok": False, "fehler": f"Kaskade zu tief (höchstens {MAX_TIEFE} Stufen)"}
    args = a.get("args") if isinstance(a.get("args"), dict) else {}
    ok, obj = run_remote(ziel, befehl, args, timeout=zeit, _tiefe=tiefe)
    return {"ok": True, "ergebnis": obj, "ziel_ok": bool(ok)}

AGENT_DISPATCH = {
    "status": agent_status, "sessions": agent_sessions, "panel": agent_panel, "verlaeufe": agent_verlaeufe, "sitzungsliste": agent_sitzungsliste, "uebernehmen": agent_uebernehmen, "presets": agent_presets, "endpunkte": agent_endpunkte, "verlauf": agent_verlauf, "beenden": agent_beenden, "spawn": agent_spawn,
    "send": agent_send, "lesen": agent_lesen, "stop": agent_stop, "update": agent_update,
    "plugins": agent_plugins, "plugin_schalten": agent_plugin_schalten, "plugin_update": agent_plugin_update,
    "plugin_installieren": agent_plugin_installieren, "rechner": agent_rechner, "weiter": agent_weiter,
    "preset_anlegen": agent_preset_anlegen, "preset_aendern": agent_preset_aendern, "preset_loeschen": agent_preset_loeschen,
    "spawn_ergebnis": agent_spawn_ergebnis,
}

def cmd_agent(befehl, args_json):
    if befehl not in AGENT_BEFEHLE:
        print(json.dumps({"ok": False, "fehler": f"Befehl nicht erlaubt: {befehl}",
                          "erlaubt": list(AGENT_BEFEHLE)}))
        return 1
    try:
        args = json.loads(args_json) if args_json else {}
        if not isinstance(args, dict):
            raise ValueError
    except ValueError:
        print(json.dumps({"ok": False, "fehler": "Argumente müssen ein JSON-Objekt sein"}))
        return 1
    if befehl == "anhaengen":
        # Interaktiv: braucht ein Terminal (ssh -t). Nur an vorhandene clau-tmux-Sitzungen.
        sitz = str(args.get("sitzung") or "")
        if not re.fullmatch(r"clau-[0-9a-zA-Z_-]{1,40}", sitz) or sitz not in _tmux_sessions():
            print(json.dumps({"ok": False, "fehler": "Sitzung nicht gefunden (nur clau-tmux-Sitzungen)"}))
            return 1
        if not (sys.stdin.isatty() and sys.stdout.isatty()):
            print(json.dumps({"ok": False, "fehler": "Anhängen braucht ein Terminal (ssh -t)"}))
            return 1
        os.execvp("tmux", ["tmux", "attach-session", "-t", "=" + sitz])
    try:
        res = AGENT_DISPATCH[befehl](args)
    except Exception as e:
        res = {"ok": False, "fehler": repr(e)}
    print(json.dumps(res, ensure_ascii=False))
    return 0 if res.get("ok") else 1

# ── Overlord: Befehle ─────────────────────────────────────────────────────────

def _valid_name(name):
    return bool(name) and all(c.isalnum() or c in "-_" for c in name) and not name.startswith("-")

def cmd_add(name, target, beschreibung="", copy=False, ja=False):
    if not _valid_name(name):
        print(f"Ungültiger Rechnername: {name}", file=sys.stderr); return 1
    if not target:
        print("SSH-Ziel fehlt (Alias oder user@host)", file=sys.stderr); return 1
    d = load()
    if name in d and not ja:
        print(f"Rechner '{name}' existiert schon — mit --ja überschreiben.", file=sys.stderr); return 1
    pub = gen_key(name)
    d[name] = {"ssh": target, "clau": "clau", "beschreibung": beschreibung}
    save(d)
    print(f"✓ {name} → {target}")
    print(f"  Schlüssel: {key_paths(name)[0]}")
    print(f"  öffentlich:\n    {pub}")
    if copy:
        r = subprocess.run(["ssh-copy-id", "-i", key_paths(name)[1], "-o", "StrictHostKeyChecking=yes", target])
        if r.returncode != 0:
            print("ssh-copy-id fehlgeschlagen — Schlüssel manuell übertragen.", file=sys.stderr); return 1
        print("  Schlüssel übertragen.")
    else:
        print("  Übertragen (Passwort am Terminal eingeben):")
        print(f"    ssh-copy-id -i {key_paths(name)[1]} {shlex.quote(target)}")
        print("  Danach auf dem Ziel die authorized_keys-Zeile setzen:  clau --overlord-agent --forced-command")
    return 0

def cmd_list(js=False):
    d = load()
    if js:
        print(json.dumps(d, ensure_ascii=False, indent=1)); return 0
    if not d:
        print("Keine Rechner. Hinzufügen:  clau --overlord add <name> <ssh-ziel>")
        return 0
    for n, e in d.items():
        desc = f"  — {e['beschreibung']}" if e.get("beschreibung") else ""
        print(f"{n:16} {e.get('ssh','')}  (clau: {e.get('clau','clau')}){desc}")
    return 0

def cmd_remove(name):
    d = load()
    if name not in d:
        print(f"Rechner unbekannt: {name}", file=sys.stderr); return 1
    del d[name]
    save(d)
    print(f"✓ Entfernt: {name} (Schlüssel bleibt unter {key_paths(name)[0]})")
    return 0

def cmd_test(name):
    ok, obj = run_remote(name, "status", {}, timeout=12)
    if not ok:
        print(f"✗ {name}: {obj.get('fehler')}"); return 1
    print(f"✓ {name} erreichbar")
    print(f"  clau:     {obj.get('clau')} · Revision {obj.get('revision')}")
    print(f"  tmux:     {'ja' if obj.get('tmux') else 'nein'} · Sessions: {obj.get('sessions')}")
    return 0

def cmd_authline(name=None, ziel_clau=None):
    """Zeigt die authorized_keys-Zeile (command=... ,restrict) für die Gegenstelle.
    Die Zeile steht auf dem ZIEL, also gehört dort dessen clau-Pfad hinein: --clau PFAD
    (auf dem Ziel: command -v clau). Ohne --clau wird der eigene Pfad genommen, mit Hinweis."""
    if not ziel_clau:
        print("Hinweis: command= nutzt den clau-Pfad DIESES Rechners. Liegt clau auf dem Ziel woanders,"
              " den Pfad angeben: authline <name> --clau <pfad auf dem ziel> (dort: command -v clau)",
              file=sys.stderr)
    clau = shlex.quote(ziel_clau or clau_bin())
    line = f'command="{clau} --overlord-agent",restrict,pty'
    if name:
        pub = read_pub(name)
        if pub:
            print(f"{line} {pub}")
            return 0
        print(f"Kein Schlüssel für '{name}' gefunden.", file=sys.stderr); return 1
    print(line + " <öffentlicher Schlüssel>")
    return 0

def cmd_run(name, befehl, args_json, timeout=15):
    if befehl not in AGENT_BEFEHLE:
        print(json.dumps({"ok": False, "fehler": f"Befehl nicht erlaubt: {befehl}"})); return 1
    try:
        args = json.loads(args_json) if args_json else {}
    except ValueError:
        print(json.dumps({"ok": False, "fehler": "Argumente müssen ein JSON-Objekt sein"})); return 1
    ok, obj = run_remote(name, befehl, args, timeout=timeout)
    print(json.dumps(obj, ensure_ascii=False, indent=1))
    return 0 if ok else 1

def cmd_hint():
    """Systemhinweis für die Overlord-Sitzung (Server): eigene Daten, angemeldete Rechner mit Systeminfos, Regeln."""
    import beitritt
    d = load()
    ich = beitritt.systeminfo()
    ich_zeile = " · ".join(x for x in (ich.get("rechner"), ich.get("os"), ich.get("cpu"), ich.get("ram"), ich.get("bauform"),
                                       "clau " + str(ich.get("clau")) + " Rev " + str(ich.get("revision"))) if x)
    if not d:
        rechner = ("  (noch keine Rechner angemeldet — der Mensch öffnet dafür hier `clau --overlord server an`; "
                   "am anderen Rechner: Einstellungen → „An einem Overlord anmelden“)")
    else:
        zeilen = []
        for n in d:
            e = d[n]
            i = e.get("info") or {}
            teile = [x for x in (i.get("os"), i.get("modell"), i.get("bauform"), i.get("cpu"),
                                 ("%s Kerne" % i["kerne"]) if i.get("kerne") else "", i.get("ram"),
                                 ("clau Rev " + i["revision"]) if i.get("revision") else "") if x]
            zeilen.append(f"  - {n}: {e.get('ssh','')}" + (" — " + " · ".join(teile) if teile else
                          (" — " + e["beschreibung"] if e.get("beschreibung") else "")))
        rechner = "\n".join(zeilen)
    return (
        "Rolle: Du bist der MASTER eines Agenten-Frameworks. Du arbeitest nicht selbst auf den Rechnern, sondern verteilst Aufträge, "
        "überwachst die Sitzungen und sammelst die Ergebnisse; die Arbeiter sind die clau-Sitzungen auf den angemeldeten Rechnern.\n"
        "Reihenfolge: ZUERST die Overlord-Werkzeuge nehmen. Direktes SSH nur, wenn kein Werkzeug passt – dann vorher ankündigen, "
        "nur lesen, und nie Schlüssel oder Zugangsdaten ausgeben.\n"
        "Du bist der Overlord (Server): du steuerst mehrere clau-Systeme auf anderen Rechnern "
        "über die MCP-Werkzeuge (rechner_liste, rechner_unter, rechner_status, panel, verlauf, verlaeufe, presets, preset_anlegen, preset_aendern, preset_loeschen, spawn_ergebnis, endpunkte, beenden_pid, sitzungen, starten (auch mit preset, sandbox, werkzeuge, max_turns), "
        "senden, lesen, stoppen, aktualisieren, plugin_liste, plugin_schalten, plugin_aktualisieren, "
        "plugin_installieren). Verbindung nur per SSH mit Schlüssel; ein Rechnername darf ein Pfad sein "
        "(mitte/ziel), wenn dort wieder ein Overlord läuft.\n"
        "Dieser Server: " + ich_zeile + "\n"
        "Angemeldete Rechner (Name: Ziel — System · Gerät · Bauform · Prozessor · Kerne · Arbeitsspeicher · clau-Revision; "
        "die Angaben sind der Stand beim Beitritt – die aktuelle Revision liefert `rechner_status`):\n"
        + rechner + "\n"
        "Was auf einem Rechner läuft: `panel` (zeigt auch Läufe ohne tmux); `sitzungen` kennt nur tmux-Sitzungen – 0 dort heißt nicht, dass nichts läuft.\n"
        "Läufe ohne tmux (Terminal/Headless): lesen mit `verlauf` (PID aus dem Panel), beenden mit `beenden_pid` (nur nach Bestätigung des Menschen, nur PIDs aus dem Panel); Text senden geht dort nicht.\n"
        "Neue Rechner melden sich selbst an (Server-Modus: `clau --overlord server an`); du bestätigst sie nicht selbst, "
        "das macht der Mensch. Bei unterschiedlicher clau-Revision zuerst aktualisieren lassen (nach Bestätigung).\n"
        "Regeln: Zerstörende Aktionen (stoppen, aktualisieren, Löschen, Plugins installieren) NUR nach "
        "ausdrücklicher Bestätigung des Menschen ausführen. Status/Sitzungen mehrerer "
        "Rechner parallel abfragen (Zeitlimit je Rechner). Auftragstexte mit möglichen "
        "Geheimnissen nicht in Antworten oder Logs wiederholen.")

def attach_remote(name, sitzung):
    """Hängt dieses Terminal an eine tmux-Sitzung auf dem Rechner (ssh -t, Gegenstelle 'anhaengen')."""
    d = load()
    if name not in d:
        print(f"Unbekannter Rechner: {name}", file=sys.stderr)
        return 1
    args = ssh_prefix(name, d[name], batch=True, timeout=10)
    args.insert(1, "-t")
    args.append(remote_cmd(d[name], "anhaengen", json.dumps({"sitzung": sitzung})))
    rc = subprocess.call(args)
    if rc not in (0, 130):
        print("\nAnhängen ging nicht. Erschien 'PTY allocation request failed', ist der Rechner noch mit einem älteren "
              "Schlüssel angemeldet (ohne Terminal-Erlaubnis): dort erneut beitreten.", file=sys.stderr)
    return rc


def cmd_sitzungen(frage=input, ausgabe=print, anhaengen=None):
    """Menü: Rechner wählen → deren Sitzungen (wie 'clau' → m dort) → anhängen. Gespeicherte Sitzungen lassen sich
    als tmux laden. `frage`/`ausgabe`/`anhaengen` sind für Tests austauschbar."""
    anhaengen = anhaengen or attach_remote
    while True:
        d = load()
        if not d:
            ausgabe("Keine Rechner angemeldet (clau --overlord server an / Einstellungen → o).")
            return 0
        namen = sorted(d)
        ausgabe("\nRechner:")
        for i, n in enumerate(namen, 1):
            i_ = d[n].get("info") or {}
            ausgabe(f"  {i}) {n:<26} {d[n].get('ssh','')}  {i_.get('os','')}")
        w = frage("Rechner [Nr, Enter=zurück]: ").strip()
        if not w:
            return 0
        if not w.isdigit() or not 1 <= int(w) <= len(namen):
            ausgabe("Ungültige Nummer.")
            continue
        name = namen[int(w) - 1]
        ok, obj = run_remote(name, "sitzungsliste", {"anzahl": 30}, timeout=60)
        if not ok:
            ausgabe(f"✗ {name}: {obj.get('fehler') or obj}")
            continue
        while True:
            lst = obj.get("sitzungen") or []
            ausgabe(f"\nSitzungen auf {name} ({obj.get('gezeigt')} von {obj.get('gesamt')}"
                    + (f", {obj.get('weggelassen')} ältere weggelassen" if obj.get("weggelassen") else "") + "):")
            for i, z in enumerate(lst, 1):
                marke = {"tmux": "tmux  ", "terminal": "Term. ", "gespeichert": "      "}.get(z["zustand"], "      ")
                ausgabe(f"  {i:>2}) {marke} {z['name'] or z['vorschau']:<34.34} {z['modell']:<12.12} {z['geaendert']:<17} {z['ordner']}")
            ausgabe("  (tmux = läuft, direkt anhängen · Term. = läuft im Terminal, ohne tmux · sonst gespeichert → als tmux laden)")
            w = frage("Sitzung [Nr, Enter=zurück]: ").strip()
            if not w:
                break
            if not w.isdigit() or not 1 <= int(w) <= len(lst):
                ausgabe("Ungültige Nummer.")
                continue
            z = lst[int(w) - 1]
            ziel = z["tmux"]
            if z["zustand"] == "terminal":
                ausgabe(f"Läuft im Terminal ohne tmux (PID {z['pid']}). Zum Anhängen erst beenden (Overlord-Werkzeug beenden_pid), "
                        "dann als tmux laden.")
                continue
            if z["zustand"] == "gespeichert":
                if frage(f"Als tmux auf {name} laden (clau --resume) und anhängen? [J/n]: ").strip().lower() in ("n", "nein"):
                    continue
                ok, r = run_remote(name, "uebernehmen", {"sid": z["sid"]}, timeout=40)
                if not ok:
                    ausgabe(f"✗ {r.get('fehler') or r}")
                    continue
                ziel = r.get("tmux", "")
                time.sleep(2)
            ausgabe(f"Hänge mich an {name}:{ziel} — loslösen mit Strg-b d")
            anhaengen(name, ziel)
            ok, obj = run_remote(name, "sitzungsliste", {"anzahl": 30}, timeout=60)
            if not ok:
                break


def cmd_status_all(timeout=8, js=False, names=None):
    d = load()
    sel = [n for n in (names or list(d)) if n in d]
    res = status_parallel(sel, timeout=timeout)
    merged = []
    for n in sel:
        e = d[n]
        s = res.get(n, {})
        merged.append({"name": n, "ssh": e.get("ssh"), "beschreibung": e.get("beschreibung", ""),
                       "ok": bool(s.get("ok")), "clau": s.get("clau"), "revision": s.get("revision"),
                       "sessions": s.get("sessions"), "fehler": s.get("fehler")})
    if js:
        print(json.dumps(merged, ensure_ascii=False, indent=1)); return 0
    if not merged:
        print("Keine Rechner."); return 0
    print(f"{'Rechner':16} {'OK':4} {'clau':6} {'Rev':12} {'Sitz':5} Status")
    for m in merged:
        st = "✓" if m["ok"] else "✗"
        fehler = f"  {m['fehler']}" if m["fehler"] else ""
        print(f"{m['name']:16} {st:4} {str(m.get('clau') or '-'):6} {str(m.get('revision') or '-'):12} "
              f"{str(m.get('sessions') if m['ok'] else '-'):5} {('erreichbar' if m['ok'] else 'nicht erreichbar')}{fehler}")
    return 0

# ── main ──────────────────────────────────────────────────────────────────────

def main(argv):
    if not argv:
        print(__doc__); return 1
    cmd = argv[0]
    if cmd == "agent":
        rest = argv[1:]
        if not rest:
            # Zwang per authorized_keys (command="…"): OpenSSH verwirft die Argumente des Clients und
            # reicht den gesendeten Befehl nur in SSH_ORIGINAL_COMMAND weiter. Daraus nur Befehl + JSON nehmen;
            # die Allowlist in cmd_agent entscheidet, was erlaubt ist.
            try:
                toks = shlex.split(os.environ.get("SSH_ORIGINAL_COMMAND", ""))
            except ValueError:
                toks = []
            if "--overlord-agent" in toks:
                rest = toks[toks.index("--overlord-agent") + 1:]
        if not rest:
            print(json.dumps({"ok": False, "fehler": "Befehl fehlt"})); return 1
        return cmd_agent(rest[0], rest[1] if len(rest) > 1 else "{}")
    if cmd in ("server", "beitreten", "koppel-anfrage"):
        import beitritt
        if cmd == "koppel-anfrage":
            return beitritt.cmd_koppel_anfrage()
        return beitritt.main(argv)
    if cmd in ("koppel-eintragen", "leuchtfeuer", "suchen", "koppeln"):
        # Erste Fassung (Leuchtfeuer + Einmal-Passwort): vorerst abgeschaltet, nur mit CLAU_LEUCHTFEUER_ALT=1
        if os.environ.get("CLAU_LEUCHTFEUER_ALT") != "1":
            print("Deaktiviert: Leuchtfeuer/Suchen/Koppeln sind abgeschaltet. Neu: am Server `clau --overlord server an`, "
                  "am Client Einstellungen → „An einem Overlord anmelden“ (oder `clau --overlord beitreten <Adresse>`).", file=sys.stderr)
            return 1
        import kopplung
        if cmd == "koppel-eintragen":
            return kopplung.cmd_koppel_eintragen()
        if cmd == "suchen":
            return kopplung.cmd_suchen()
        if cmd == "koppeln":
            return kopplung.cmd_koppeln(argv[1:])
        return kopplung.main(argv)
    if cmd == "add":
        name, target = (argv[1] if len(argv) > 1 else ""), (argv[2] if len(argv) > 2 else "")
        beschreibung, copy, ja = "", False, False
        i = 3
        while i < len(argv):
            if argv[i] == "--beschreibung" and i + 1 < len(argv): beschreibung = argv[i+1]; i += 2
            elif argv[i] == "--copy": copy = True; i += 1
            elif argv[i] == "--ja": ja = True; i += 1
            else: i += 1
        return cmd_add(name, target, beschreibung, copy, ja)
    if cmd == "list":
        return cmd_list(js="--json" in argv)
    if cmd == "remove":
        return cmd_remove(argv[1] if len(argv) > 1 else "")
    if cmd == "test":
        return cmd_test(argv[1] if len(argv) > 1 else "")
    if cmd == "authline":
        rest = argv[1:]
        ziel_clau = None
        if "--clau" in rest:
            i = rest.index("--clau")
            ziel_clau = rest[i + 1] if i + 1 < len(rest) else None
            rest = rest[:i] + rest[i + 2:]
        return cmd_authline(rest[0] if rest else None, ziel_clau)
    if cmd == "hint":
        print(cmd_hint()); return 0
    if cmd == "run":
        timeout = 15
        if "--timeout" in argv:
            timeout = int(argv[argv.index("--timeout") + 1])
        return cmd_run(argv[1], argv[2], argv[3] if len(argv) > 3 else "{}", timeout)
    if cmd == "panel":
        timeout = int(argv[argv.index("--timeout") + 1]) if "--timeout" in argv else 8
        return cmd_panel(js="--json" in argv, timeout=timeout)
    if cmd == "sitzungen":
        return cmd_sitzungen()
    if cmd == "status-all":
        timeout, js = 8, "--json" in argv
        if "--timeout" in argv:
            timeout = int(argv[argv.index("--timeout") + 1])
        return cmd_status_all(timeout=timeout, js=js)
    print(f"Unbekannter Befehl: {cmd}\n", file=sys.stderr); print(__doc__); return 1

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
