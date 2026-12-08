#!/usr/bin/env python3
"""Sitzungsdienst (clau_sitzungen.py): starten/senden/ausgabe, offene Frage →
antworten → weiter, MAX=1, pausieren+fortsetzen mit --resume, Leerlauf-Pause,
neu_aufsetzen, Dateien 600, keine Tokens, Dateiablage, Sicherungspunkte,
Zurücksetzen. Claude-Attrappe (stream-json) + Wegwerf-HOME. Kein echter claude-Start."""
import json, os, shutil, socket, stat, subprocess, sys, tempfile, threading, time, urllib.error, urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
T = tempfile.mkdtemp(prefix="sitz")
fehler = []

def pruefe(n, ok, info=""):
    print(("ok   " if ok else "FEHLER ") + n + ((" – " + str(info)) if (info and not ok) else ""))
    if not ok:
        fehler.append(n)

def warte_bis(pred, timeout=15.0, step=0.2):
    t0 = time.time()
    while time.time() - t0 < timeout:
        try:
            if pred():
                return True
        except Exception:
            pass
        time.sleep(step)
    return False

# ── Wegwerf-Umgebung VOR dem Import einrichten ─────────────────────────────
os.environ["HOME"] = T
os.environ["XDG_CACHE_HOME"] = os.path.join(T, "cache")
os.environ["CLAU_SITZUNGEN_DIR"] = os.path.join(T, "sitz")
os.environ["CLAU_SITZUNGEN_TOKEN_DATEI"] = os.path.join(T, "sitz", "api.token")
os.environ["CLAU_PLUGINS_DIR"] = os.path.join(T, "plug")
os.environ["CLAU_SITZUNG_MEDIA_DIR"] = os.path.join(T, "media")
os.environ["CLAU_SITZUNGEN_MAX"] = "1"
os.environ["CLAU_DUMMY_LOG"] = os.path.join(T, "dummy.log")
os.environ.pop("CLAU_SITZUNGEN_API", None)

# Test-Plugin (wird von plugins.finden() entdeckt)
plug = os.path.join(T, "plug", "testplug")
os.makedirs(plug)
with open(os.path.join(plug, "plugin.json"), "w") as f:
    json.dump({"name": "testplug", "titel": "Test", "mcp": "mcp.py",
               "schalter": "CLAU_TESTPLUG", "standard": "1"}, f)
with open(os.path.join(plug, "mcp.py"), "w") as f:
    f.write("# Attrappe-Plugin-MCP\n")
os.makedirs(os.path.join(T, "media"))

# Claude-Attrappe (stream-json)
DUMMY = os.path.join(T, "dummy_claude.py")
with open(DUMMY, "w") as f:
    f.write('''#!/usr/bin/env python3
import sys, os, json, urllib.request
API = os.environ.get("CLAU_SITZUNGEN_API", "")
LOG = os.environ.get("CLAU_DUMMY_LOG", "")
a = sys.argv[1:]
resume = a[a.index("--resume") + 1] if "--resume" in a else None
sid = resume if resume else ("dumm-%d" % os.getpid())
if LOG:
    with open(LOG, "a") as fh:
        fh.write(json.dumps({"resume": resume, "session_id": sid}) + "\\n")
def emit(o):
    sys.stdout.write(json.dumps(o, ensure_ascii=False) + "\\n"); sys.stdout.flush()
emit({"type": "system", "subtype": "init", "session_id": sid})
n = 0
for line in sys.stdin:
    line = line.strip()
    if not line:
        continue
    try:
        ev = json.loads(line)
    except ValueError:
        continue
    if ev.get("type") != "user":
        continue
    c = ev.get("message", {}).get("content", "")
    if isinstance(c, list):
        c = " ".join(b.get("text", "") for b in c if isinstance(b, dict))
    n += 1
    try:
        with open(os.path.join(os.getcwd(), "zug-%d.txt" % n), "w") as fh:
            fh.write(c)
    except OSError:
        pass
    antwort = ""
    if "FRAGE" in c:
        s = os.path.basename(os.path.dirname(os.getcwd()))
        try:
            req = urllib.request.Request(API + "/frage_warten",
                data=json.dumps({"id": s, "frage": {"frage": "Testfrage?",
                    "optionen": ["Option 1", "Option 2"], "standard": "Option 1"},
                    "zeitlimit_s": 60}).encode(),
                headers={"Content-Type": "application/json", "X-Clau-Sitzungen-Token":
                         open(os.environ["CLAU_SITZUNGEN_TOKEN_DATEI"]).read().strip()}, method="POST")
            with urllib.request.urlopen(req, timeout=90) as r:
                antwort = json.loads(r.read().decode()).get("antwort", "")
        except Exception as e:
            antwort = "FEHLER %r" % e
    emit({"type": "assistant", "message": {"role": "assistant",
        "content": [{"type": "text", "text": "Antwort zu: %s | %s" % (c, antwort)}]}})
    emit({"type": "result", "subtype": "success",
        "result": "fertig: %s | %s" % (c, antwort),
        "usage": {"input_tokens": 10, "output_tokens": 5}})
''')
os.chmod(DUMMY, 0o755)
os.environ["CLAU_SITZUNGEN_CLAUDE"] = DUMMY

sys.path.insert(0, ROOT)
import clau_sitzungen as cs  # noqa: E402

# ── Dienst in-process + HTTP-Server in Thread ──────────────────────────────
def _freier_port():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close(); return p

PORT = _freier_port()
os.environ["CLAU_SITZUNGEN_API"] = "http://127.0.0.1:%d" % PORT
mgr = cs.Manager()
mgr.laden()
srv = cs.http_start(mgr, PORT)
threading.Thread(target=srv.serve_forever, daemon=True).start()

def dummy_log():
    out = []
    try:
        with open(os.environ["CLAU_DUMMY_LOG"]) as f:
            for z in f:
                if z.strip():
                    out.append(json.loads(z))
    except OSError:
        pass
    return out

def _roh(pfad, header):
    req = urllib.request.Request("http://127.0.0.1:%d%s" % (PORT, pfad), headers=header)
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status
    except urllib.error.HTTPError as e:
        return e.code

try:
    # 0) Zugang: Schlüsseldatei 600, ohne/mit falschem Schlüssel oder fremdem Host → 403
    tdatei = cs.token_datei()
    pruefe("API-Schlüssel 600", os.path.isfile(tdatei) and stat.S_IMODE(os.stat(tdatei).st_mode) == 0o600)
    pruefe("ohne Schlüssel abgewiesen", _roh("/liste", {}) == 403)
    pruefe("falscher Schlüssel abgewiesen", _roh("/liste", {cs.TOKEN_HEADER: "falsch"}) == 403)
    pruefe("fremder Host abgewiesen (DNS-Rebinding)",
           _roh("/liste", {cs.TOKEN_HEADER: cs.api_token(), "Host": "boese.example:%d" % PORT}) == 403)
    pruefe("mit Schlüssel erlaubt", _roh("/liste", {cs.TOKEN_HEADER: cs.api_token()}) == 200)

    # 1) starten
    s, fe = mgr.starten("testplug", "Testprojekt")
    pruefe("starten ok", s is not None and fe is None, fe)
    sid = s.sid if s else ""
    pruefe("zustand laeuft", s and s.d["zustand"] == "laeuft", s and s.d["zustand"])
    pruefe("claude_session_id erfasst", warte_bis(lambda: mgr.hole(sid).d.get("claude_session_id")),
           mgr.hole(sid).d.get("claude_session_id"))
    csid = mgr.hole(sid).d["claude_session_id"]

    # 2) MAX=1 → zweite abgelehnt
    s2, fe2 = mgr.starten("testplug", "Zweitprojekt")
    pruefe("MAX=1: zweite abgelehnt", s2 is None and "Kontingent" in (fe2 or ""), fe2)

    # 3) senden + ausgabe
    r, fe = mgr.senden(sid, "Hallo Welt", warten_s=15)
    pruefe("senden fertig", r and r.get("status") == "fertig", (r, fe))
    pruefe("antwort enthält Auftrag", r and "Hallo Welt" in r.get("antwort", ""), r)
    a, _ = mgr.ausgabe(sid, "letzte")
    pruefe("ausgabe letzte", a and "Hallo Welt" in a.get("text", ""), a)

    # 4) Sicherungspunkte vor/nach Auftrag (Reihenfolge)
    arw = cs.arbeitsordner_fuer(sid)
    with open(os.path.join(arw, "prep.txt"), "w") as f:
        f.write("vorbereitet")
    r, fe = mgr.senden(sid, "Auftrag zwei", warten_s=15)
    pruefe("senden 2 fertig", r and r.get("status") == "fertig", (r, fe))
    log = [c["meldung"] for c in cs.git_commits(arw, 20)]
    pruefe("Sicherungspunkt 'vor' vorhanden", any("Sicherung vor Auftrag" in m for m in log), log)
    pruefe("Sicherungspunkt 'nach' vorhanden", any("Nach Auftrag" in m for m in log), log)
    iv = next((i for i, m in enumerate(log) if "Sicherung vor Auftrag" in m), None)
    in_ = next((i for i, m in enumerate(log) if "Nach Auftrag" in m), None)
    pruefe("'vor' älter als 'nach'", iv is not None and in_ is not None and in_ < iv, log)

    # 5) offene Frage → antworten → weiter
    r, fe = mgr.senden(sid, "Bitte FRAGE stellen", warten_s=4)
    pruefe("senden bei Frage: laeuft_noch", r and r.get("status") == "laeuft_noch", (r, fe))
    pruefe("offene Frage liegt vor", warte_bis(lambda: mgr.hole(sid).offene_frage),
           mgr.hole(sid).offene_frage)
    q, _ = mgr.frage(sid)
    pruefe("Frage hat Optionen", q and q.get("frage") and q["frage"].get("optionen"), q)
    mgr.antworten(sid, "Option 1")
    pruefe("Antwort → Ausgabe enthält Wahl",
           warte_bis(lambda: "Option 1" in (mgr.ausgabe(sid, "letzte")[0] or {}).get("text", "")),
           mgr.ausgabe(sid, "letzte")[0])

    # 6) Dateien 600
    jm = stat.S_IMODE(os.stat(cs.sitzung_pfad(sid)).st_mode)
    vm = stat.S_IMODE(os.stat(cs.verlauf_pfad(sid)).st_mode)
    pruefe("Sitzungs-JSON 600", jm == 0o600, oct(jm))
    pruefe("Verlauf-JSONL 600", vm == 0o600, oct(vm))

    # 7) keine Tokens in Ausgaben
    snap = json.dumps(mgr.hole(sid).oeffentlich(), ensure_ascii=False)
    aout = json.dumps(mgr.ausgabe(sid, "verlauf")[0], ensure_ascii=False)
    pruefe("keine Tokens in Snapshot/Ausgabe",
           "sk-ant" not in snap and "ANTHROPIC_API_KEY" not in snap
           and "sk-ant" not in aout and "ANTHROPIC_API_KEY" not in aout)

    # 8) Dateiablage
    med = os.environ["CLAU_SITZUNG_MEDIA_DIR"]
    with open(os.path.join(med, "blatt.pdf"), "w") as f:
        f.write("%PDF-attrappe")
    r, fe = mgr.datei_ablegen(sid, "blatt.pdf", "datenblaetter")
    pruefe("datei_ablegen ok", r and fe is None and r.get("zielpfad", "").startswith("datenblaetter"), (r, fe))
    r2, fe2 = mgr.datei_ablegen(sid, "blatt.pdf", "datenblaetter")
    pruefe("kein Überschreiben (-1)", r2 and "-1" in r2.get("zielpfad", ""), (r2, fe2))
    _, fe3 = mgr.datei_ablegen(sid, "nicht_da.pdf", "datenblaetter")
    pruefe("Quelle außerhalb/fehlend abgelehnt", fe3 is not None, fe3)
    _, fe4 = mgr.datei_ablegen(sid, "blatt.pdf", "../outside")
    pruefe("'..' im Unterordner abgelehnt", fe4 is not None, fe4)
    link = os.path.join(med, "link.pdf")
    os.symlink(os.path.join(med, "blatt.pdf"), link)
    _, fe5 = mgr.datei_ablegen(sid, "link.pdf", "bilder")
    pruefe("Symlink abgelehnt", fe5 is not None and "Symlink" in fe5, fe5)
    log2 = [c["meldung"] for c in cs.git_commits(arw, 20)]
    pruefe("Commit 'Eingang' entsteht", any("Eingang:" in m for m in log2), log2)

    # 9) pausieren + fortsetzen → --resume mit derselben id
    mgr.pausieren(sid)
    pruefe("pausiert", mgr.hole(sid).d["zustand"] == "pausiert", mgr.hole(sid).d["zustand"])
    vor = len(dummy_log())
    r, fe = mgr.fortsetzen(sid)
    pruefe("fortsetzen ok", r and fe is None, (r, fe))
    pruefe("neuer Prozess mit --resume", warte_bis(lambda: len(dummy_log()) > vor), dummy_log())
    last = dummy_log()[-1]
    pruefe("--resume nutzt dieselbe id", last.get("resume") == csid and last.get("session_id") == csid,
           (last, csid))

    # 10) Leerlauf-Pause
    os.environ["CLAU_SITZUNG_LEERLAUF"] = "1"
    mgr.hole(sid).d["letzte_aktivitaet"] = "2020-01-01T00:00:00Z"
    mgr._leerlauf_pruefen()
    pruefe("Leerlauf → pausiert", mgr.hole(sid).d["zustand"] == "pausiert", mgr.hole(sid).d["zustand"])
    os.environ.pop("CLAU_SITZUNG_LEERLAUF", None)

    # 11) neu_aufsetzen übergibt Zusammenfassung
    r, fe = mgr.fortsetzen(sid)
    pruefe("fortsetzen vor neu_aufsetzen", r and fe is None, (r, fe))
    vor = len(dummy_log())
    r, fe = mgr.neu_aufsetzen(sid)
    pruefe("neu_aufsetzen ok", r and fe is None, (r, fe))
    pruefe("frischer Prozess (kein resume)",
           warte_bis(lambda: len(dummy_log()) > vor and dummy_log()[-1].get("resume") is None),
           dummy_log())
    vz = mgr.ausgabe(sid, "verlauf")[0].get("verlauf", [])
    nutzer = [v for v in vz if v["rolle"] == "nutzer"]
    pruefe("Zusammenfassung als erste Nachricht",
           any(v["text"].startswith("Neues Thema") and "Zusammenfassung" in v["text"] for v in nutzer),
           [v["text"][:40] for v in nutzer])

    # 12) Zurücksetzen: neuer Commit, stellt Dateien her, rückgängig machbar
    arw = cs.arbeitsordner_fuer(sid)
    mgr.pausieren(sid)
    with open(os.path.join(arw, "a.txt"), "w") as f:
        f.write("1")
    h1 = cs.sicherungspunkt(arw, "Stand 1")
    with open(os.path.join(arw, "a.txt"), "w") as f:
        f.write("2")
    h2 = cs.sicherungspunkt(arw, "Stand 2")
    pruefe("Setup: zwei Stände", h1 and h2, (h1, h2))
    r, fe = mgr.zuruecksetzen(sid, h1, bestaetigt=True)
    pruefe("zuruecksetzen ok (neuer Commit)", r and r.get("ok") and r.get("neuer_commit"), (r, fe))
    with open(os.path.join(arw, "a.txt")) as f:
        pruefe("Datei wiederhergestellt (1)", f.read() == "1", f.read())
    n_commits = len(cs.git_commits(arw, 50))
    pruefe("History gewachsen (kein reset --hard)", n_commits >= 3, n_commits)
    r, fe = mgr.zuruecksetzen(sid, h2, bestaetigt=True)
    with open(os.path.join(arw, "a.txt")) as f:
        pruefe("Zurücksetzen rückgängig machbar (2)", f.read() == "2", f.read())

    # 13) beenden
    r, fe = mgr.beenden(sid)
    pruefe("beenden ok", r and fe is None and mgr.hole(sid).d["zustand"] == "beendet", (r, fe))
finally:
    srv.shutdown()
    shutil.rmtree(T, ignore_errors=True)

print("\n%d Fehler" % len(fehler) if fehler else "\nalle ok")
sys.exit(1 if fehler else 0)
