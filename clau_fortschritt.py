#!/usr/bin/env python3
"""clau_fortschritt.py — Fortschritt einer Sitzung: Aufgabenliste (TodoWrite) oder Selbstmeldung des Modells.

  clau_fortschritt.py set <0-100> [text]   Selbstmeldung (Sitzung aus $CLAU_SPAWN_SID, sonst $CLAUDE_CODE_SESSION_ID)
  clau_fortschritt.py lesen <id8|sid>      eine Zeile: "▓▓▓░░░░░ 3/8 (Text)" oder "▓▓░░░░░░ 25% (Text)" oder "-"
  clau_fortschritt.py panel <id8>          "<Modell>|<Fortschritt>" (für clau --panel)
  clau_fortschritt.py kurz <id>...         "<id>\t<▓▓░░░ 40%>" je Sitzung mit Fortschritt (Sitzungsliste)
  clau_fortschritt.py json <id8|sid>       {"erledigt":3,"gesamt":8,"prozent":38,"text":"...","quelle":"todo|meldung"}
  clau_fortschritt.py still <id8|tmux>     Minuten seit der letzten Aktivität (Werkzeugstempel, Verlauf, sonst tmux) oder leer
  clau_fortschritt.py baum <tmux>…         Baumreihenfolge "<tmux>\t<Tiefe>" (Subagenten unter ihrer Master-Sitzung)
  clau_fortschritt.py titel <tmux>         in Claude Code vergebener Sitzungsname (customTitle), sonst leer
  clau_fortschritt.py spawnjson            stdin: "<tmux>\t<zustand>\t<name>" je Zeile → JSON-Liste mit fortschritt und still_min

Vorrang: Aufgabenliste (gezählt, nicht geschätzt); ohne Liste die Selbstmeldung. Die Prozentzahl der Selbstmeldung ist eine Schätzung des Modells.
"""
import glob
import re, json, os, sys, time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

CACHE = os.path.join(os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache"), "clau", "fortschritt")
PROJ = os.path.join(os.path.expanduser("~"), ".claude", "projects")
SANDBOX = os.path.join(os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache"), "clau", "sandbox")

def balken(p, breite=8):
    n = max(0, min(breite, round(p * breite / 100)))
    return "▓" * n + "░" * (breite - n)

def todos_aus_verlauf(pfad):
    """Letzte TodoWrite-Liste im Verlauf (jsonl) → (erledigt, gesamt, aktuell) oder None."""
    letzte = None
    try:
        with open(pfad, encoding="utf-8", errors="replace") as f:
            for zeile in f:
                if '"TodoWrite"' not in zeile:
                    continue
                try:
                    d = json.loads(zeile)
                except ValueError:
                    continue
                c = (d.get("message") or {}).get("content")
                for b in c if isinstance(c, list) else []:
                    if isinstance(b, dict) and b.get("type") == "tool_use" and b.get("name") == "TodoWrite":
                        t = (b.get("input") or {}).get("todos")
                        if isinstance(t, list) and t:
                            letzte = t
    except OSError:
        return None
    if not letzte:
        return None
    erl = sum(1 for t in letzte if isinstance(t, dict) and t.get("status") == "completed")
    akt = next((t.get("activeForm") or t.get("content") for t in letzte
                if isinstance(t, dict) and t.get("status") == "in_progress"), "")
    return erl, len(letzte), str(akt or "")

def meldung(sid):
    try:
        return json.load(open(os.path.join(CACHE, sid + ".json")))
    except (OSError, ValueError):
        return None

def finde(kennung):
    """id8 oder volle ID → (volle sid, Verlaufsdatei oder '')."""
    k = kennung.replace("clau-", "")
    for pfad in glob.glob(os.path.join(PROJ, "*", k + "*.jsonl")):
        return os.path.basename(pfad)[:-6], pfad
    for pfad in glob.glob(os.path.join(SANDBOX, k[:8] + "*", "home", ".claude", "projects", "*", k + "*.jsonl")):   # --sandbox: eigenes HOME
        return os.path.basename(pfad)[:-6], pfad
    for pfad in glob.glob(os.path.join(CACHE, k + "*.json")):
        return os.path.basename(pfad)[:-5], ""
    return k, ""

def titel(kennung, tail=262144):
    """Name, den du der Sitzung in Claude Code gegeben hast (/rename → customTitle im Verlauf), sonst ''.
    Liest nur das Ende der Verlaufsdatei; der Titel wird bei jedem Fortsetzen neu geschrieben, der letzte gilt."""
    pfad = finde(kennung)[1]
    if not pfad:
        return ""
    try:
        with open(pfad, "rb") as f:
            f.seek(0, 2)
            f.seek(max(0, f.tell() - tail))
            roh = f.read().decode("utf-8", "replace")
    except OSError:
        return ""
    t = re.findall(r'"customTitle"\s*:\s*"((?:[^"\\]|\\.)*)"', roh)
    if not t:
        return ""
    try:
        return json.loads('"%s"' % t[-1])[:60]
    except ValueError:
        return ""

TMUXDIR = os.path.join(os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache"), "clau", "tmux")

def eltern(tn):
    """tmux-Name der Master-Sitzung, die diese gestartet hat (Datei <tn>.eltern, von clau --spawn geschrieben), sonst ''."""
    try:
        with open(os.path.join(TMUXDIR, tn + ".eltern"), encoding="utf-8") as f:
            e = f.readline().strip()
        return e if re.fullmatch(r"clau-[A-Za-z0-9_-]+", e) and e != tn else ""
    except OSError:
        return ""

def _eltern_zeit(tn):
    try:
        return os.stat(os.path.join(TMUXDIR, tn + ".eltern")).st_mtime
    except OSError:
        return 0


TERMINAL_MASTER = re.compile(r"clau-pid([0-9]+)")


def terminal_master_pid(tn):
    """PID, wenn tn ein Master im normalen Terminal (ohne tmux) ist und noch lebt, sonst None.
    Solche Master tragen sich beim Spawn als "clau-pid<PID>" in <sub>.eltern ein."""
    m = TERMINAL_MASTER.fullmatch(tn or "")
    if not m:
        return None
    try:
        with open("/proc/%s/cmdline" % m.group(1), "rb") as f:
            return int(m.group(1)) if b"claude" in f.read() else None
    except OSError:
        return None


def baum2(namen):
    """[{"tn","tiefe","letzt","kinder"}] in Baumreihenfolge. Kinder je Master nach Startzeit (A, B, C …);
    letzt = letztes Kind seines Masters (für ├ / └), kinder = Anzahl direkter Subagenten.
    Master ohne tmux (Terminal) erscheinen als "clau-pid<PID>", solange ihr Prozess läuft."""
    namen = list(namen)
    for n in list(namen):
        e = eltern(n)
        if e and e not in namen and terminal_master_pid(e):
            namen.append(e)
    reihe = baum(namen)
    kinder = {}
    for n, t in reihe:
        e = eltern(n)
        if t and e:
            kinder.setdefault(e, []).append(n)
    for e in kinder:
        kinder[e].sort(key=_eltern_zeit)
    aus, fertig = [], set()

    def setze(n, t):
        if n in fertig:
            return
        fertig.add(n)
        e = eltern(n) if t else ""
        k = kinder.get(e, [])
        aus.append({"tn": n, "tiefe": t, "letzt": bool(k) and k[-1] == n, "kinder": len(kinder.get(n, []))})
        for c in kinder.get(n, []):
            setze(c, t + 1)
    for n, t in reihe:
        if t == 0:
            setze(n, 0)
    for n, t in reihe:                              # Schleifenreste nicht verlieren
        setze(n, t)
    return aus


def baum(namen):
    """[(tmux-Name, Tiefe)] – Master zuerst, darunter ihre Subagenten (rekursiv, gegen Schleifen gesichert).
    Sitzungen ohne (sichtbare) Master bleiben oben auf Tiefe 0, ihre bisherige Reihenfolge bleibt erhalten."""
    vorhanden = set(namen)
    kinder, wurzeln = {}, []
    for n in namen:
        e = eltern(n)
        if e and e in vorhanden:
            kinder.setdefault(e, []).append(n)
        else:
            wurzeln.append(n)
    aus, gesehen = [], set()
    def tief(n, t):
        if n in gesehen:
            return
        gesehen.add(n)
        aus.append((n, t))
        for k in kinder.get(n, []):
            tief(k, t + 1)
    for w in wurzeln:
        tief(w, 0)
    for n in namen:                       # Reste einer Schleife (A→B→A) nicht verlieren
        tief(n, 0)
    return aus

def schleife_stopp(tn):
    """Markierung des Spawn-Wächters: {"n","aktion",…}, wenn die Sitzung wegen einer Schleife angehalten wurde."""
    try:
        import spawn_waechter
        return spawn_waechter.marke_lesen(tn)
    except Exception:
        return None


def schleife_info(tn):
    """{"n","name","beispiel"} wenn die Sitzung gerade in einer Schleife steckt (ab Panel-Schwelle), sonst None."""
    try:
        import schleife
        pfad = finde(tn)[1]
        r = schleife.erkennen(pfad) if pfad else None
        return r if r and r["n"] >= schleife.SCHWELLEN["panel"] else None
    except Exception:
        return None


def stufen_hinweis(tn):
    """Stufenarbeit (stufen.py): 'Stufe B/3 (auto)', 'wartet auf Freigabe 3:12' … oder ''. Fehler → ''."""
    try:
        import stufen
        return stufen.hinweis(tn)
    except Exception:
        return ""

def ermitteln(kennung):
    sid, pfad = finde(kennung)
    t = todos_aus_verlauf(pfad) if pfad else None
    if t:
        erl, ges, akt = t
        return {"erledigt": erl, "gesamt": ges, "prozent": round(100 * erl / ges), "text": akt, "quelle": "todo"}
    m = meldung(sid)
    if m:
        return {"prozent": int(m.get("prozent", 0)), "text": str(m.get("text", "")), "quelle": "meldung", "t": m.get("t", 0)}
    return None

def modell(kennung):
    """Gemerktes Modell der Sitzung aus .clau-session-meta.json (alle Projektordner)."""
    k = kennung.replace("clau-", "")
    for pfad in glob.glob(os.path.join(PROJ, "*", ".clau-session-meta.json")):
        try:
            d = json.load(open(pfad))
        except (OSError, ValueError):
            continue
        for sid, e in d.items():
            if sid.startswith(k) and isinstance(e, dict) and e.get("model"):
                return str(e["model"])
    return "?"

def _still_schwelle(anfrage=False):
    try:
        import sparsam_hook
        return int(sparsam_hook.konfig()["anfrage_still_min" if anfrage else "still_min"])
    except Exception:
        return 20 if anfrage else 30

_IN_ARBEIT = ("queue", "modell", "rechnet", "denkt", "streamt", "prefill")

def anfrage_still(kennung):
    """Läuft gerade eine Modellanfrage (Proxy-Status der Sitzung), ohne dass seit Minuten ein Token kam? → Minuten, sonst None.
    Eine einzelne Anfrage kann Stunden dauern, ohne dass der Verlauf oder ein Werkzeugstempel sich ändert."""
    k = kennung.replace("clau-", "")
    try:
        import clau_phase
        for sid, st in clau_phase.alle_status().items():
            if sid.startswith(k) and st.get("zustand") in _IN_ARBEIT:
                t = max(float(st.get("token") or 0), float(st.get("seit") or 0))
                return max(0, int((time.time() - t) // 60)) if t else None
    except Exception:
        return None
    return None

def anfrage_kalt(kennung):
    """Läuft eine Modellanfrage, zu der noch KEIN Token kam (Kaltstart: Modell wird geladen)? → True/False."""
    k = kennung.replace("clau-", "")
    try:
        import clau_phase
        for sid, st in clau_phase.alle_status().items():
            if sid.startswith(k) and st.get("zustand") in _IN_ARBEIT:
                return float(st.get("token") or 0) <= float(st.get("seit") or 0) and not int(st.get("tokens") or 0)
    except Exception:
        return False
    return False

def still_min(kennung):
    """Minuten seit der letzten Aktivität einer Sitzung: jüngster von Werkzeugstempel (PostToolUse-Hook, sparsam)
    und Verlauf; Sitzungen ohne beides (pi in tmux) über die tmux-Aktivität. None = unbekannt."""
    k = kennung.replace("clau-", "")
    laufend = anfrage_still(k)
    if laufend is not None:                # laufende Anfrage: zählt die Zeit seit dem letzten Token, nicht seit der letzten Werkzeugnutzung
        return laufend
    zeiten = []
    sid, pfad = finde(k)
    if pfad:
        try:
            zeiten.append(os.path.getmtime(pfad))
        except OSError:
            pass
    try:
        import sparsam_hook
        for f in glob.glob(os.path.join(sparsam_hook.cache_ordner(), k + "*.json")):
            if os.path.basename(f) != "settings.json":
                zeiten.append(float(json.load(open(f)).get("t") or 0))
    except Exception:
        pass
    if not zeiten:
        try:
            import subprocess
            r = subprocess.run(["tmux", "list-sessions", "-F", "#{session_name} #{session_activity}"],
                               capture_output=True, text=True, timeout=5)
            for z in r.stdout.splitlines():
                n, _, t = z.partition(" ")
                if n == "clau-" + k or n == kennung:
                    zeiten.append(float(t))
        except Exception:
            pass
    if not zeiten:
        return None
    return max(0, int((time.time() - max(zeiten)) // 60))

def still_satz(kennung):
    m = still_min(kennung)
    if m is None:
        return ""
    if anfrage_still(kennung) is not None:
        return " ⏸ steht seit %d min (Anfrage ohne Token)" % m if m >= _still_schwelle(True) else ""
    return " ⏸ steht seit %d min" % m if m >= _still_schwelle() else ""

def zeile(r):
    if not r:
        return "-"
    zahl = "%d/%d" % (r["erledigt"], r["gesamt"]) if r["quelle"] == "todo" else "%d%%" % r["prozent"]
    return "%s %s%s" % (balken(r["prozent"]), zahl, (" (%s)" % r["text"][:40]) if r["text"] else "")

def kurz(r):
    """Kompakt für Tabellen: "▓▓░░░ 40%" oder "▓▓░░░ 3/8"."""
    zahl = "%d/%d" % (r["erledigt"], r["gesamt"]) if r["quelle"] == "todo" else "%d%%" % r["prozent"]
    return "%s %s" % (balken(r["prozent"], 5), zahl)

def main(a):
    if len(a) >= 2 and a[0] == "baum":                # "<tmux-Name>\t<Tiefe>" je Sitzung in Baumreihenfolge
        for x in baum2(a[1:]):
            print("%s\t%d\t%d\t%d" % (x["tn"], x["tiefe"], int(x["letzt"]), x["kinder"]))
        return 0
    if len(a) == 2 and a[0] == "schleife":
        r = schleife_info(a[1])
        print("↻ Schleife %d× (%s)" % (r["n"], r["name"]) if r else "")
        return 0
    if len(a) == 2 and a[0] == "titel":
        print(titel(a[1]))
        return 0
    if len(a) >= 2 and a[0] == "panels":          # "<id>\t<modell>|<fortschritt>" je Sitzung, ein Prozess für alle (Panel)
        ph, txt, tempo, st = {}, (lambda *_: "-"), (lambda *_: ""), {}
        try:
            import clau_phase
            st = clau_phase.alle_status()
            ph = clau_phase.phasen(st, clau_phase.queue_info())
            txt = clau_phase.text
            tempo = lambda d: clau_phase.tempo_text(*clau_phase.tempo(d))   # noqa: E731
        except Exception:
            pass
        for k in a[1:]:
            sid, _ = finde(k)
            if sid not in ph:                  # Sitzung ohne Verlaufsdatei: volle ID über den Proxy-Status suchen
                sid = next((x for x in ph if x.startswith(k.replace("clau-", ""))), sid)
            p = (txt(*ph[sid]) + tempo(st.get(sid, {}))) if sid in ph else "-"
            sl = schleife_info(k)
            if sl:
                p = "↻ Schleife %d×" % sl["n"]
            print("%s\t%s|%s|%s%s" % (k, modell(k), p, zeile(ermitteln(k)), still_satz(k)))
        return 0
    if len(a) >= 2 and a[0] == "kurz":           # "<id>\t<kurz>" je Sitzung mit Fortschritt (für die Sitzungsliste)
        for k in a[1:]:
            r = ermitteln(k)
            if r:
                print("%s\t%s" % (k, kurz(r)))
        return 0
    if len(a) == 2 and a[0] == "panel":          # "<modell>|<fortschritt>" für das Panel
        print("%s|%s" % (modell(a[1]), zeile(ermitteln(a[1]))))
        return 0
    if len(a) >= 2 and a[0] == "set":
        # CLAU_SPAWN_SID setzt nur --spawn; nach dem Fortsetzen fehlt sie, Claude Code nennt die Sitzung dann selbst
        sid = os.environ.get("CLAU_SPAWN_SID") or os.environ.get("CLAUDE_CODE_SESSION_ID") or ""
        if not re.fullmatch(r"[A-Za-z0-9_-]+", sid):
            print("clau --fortschritt set: keine Sitzung erkannt (CLAU_SPAWN_SID und CLAUDE_CODE_SESSION_ID fehlen)", file=sys.stderr)
            return 1
        try:
            p = max(0, min(100, int(float(a[1]))))
        except ValueError:
            print("Prozent 0-100 erwartet", file=sys.stderr)
            return 1
        os.makedirs(CACHE, exist_ok=True)
        tmp = os.path.join(CACHE, sid + ".json.tmp")
        json.dump({"prozent": p, "text": " ".join(a[2:])[:200], "t": int(time.time())}, open(tmp, "w"), ensure_ascii=False)
        os.replace(tmp, os.path.join(CACHE, sid + ".json"))
        print("ok %d%%" % p)
        return 0
    if len(a) == 2 and a[0] in ("lesen", "json"):
        r = ermitteln(a[1])
        if a[0] == "json":
            print(json.dumps(r, ensure_ascii=False) if r else "null")
        else:
            print(zeile(r) + still_satz(a[1]))
        return 0
    if len(a) == 2 and a[0] == "still":
        m = still_min(a[1])
        print("" if m is None else m)
        return 0
    if a and a[0] == "spawnjson":
        aus = []
        for z in sys.stdin.read().splitlines():
            t = z.split("\t")
            if not t[0]:
                continue
            r = ermitteln(t[0])
            aus.append({"tmux": t[0], "zustand": t[1] if len(t) > 1 else "", "name": t[2] if len(t) > 2 else "",
                        "fortschritt": r, "still_min": still_min(t[0]),
                        "still_grund": "anfrage" if anfrage_still(t[0]) is not None else "werkzeug",
                        "schleife": (schleife_info(t[0]) or {}).get("n"), "eltern": eltern(t[0]) or None, "subagent": bool(eltern(t[0])), "stufe": stufen_hinweis(t[0]) or None})
        print(json.dumps(aus, ensure_ascii=False))
        return 0
    print(__doc__)
    return 2

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
