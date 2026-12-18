#!/usr/bin/env python3
"""sparsam_hook.py – Claude-Code-Hooks für Subagenten mit kleinem Kontext (siehe docs/SPARSAM.md).

  sparsam_hook.py pre        PreToolUse:  lehnt Read ohne limit auf große/breite Dateien und Bash-Lesebefehle
                             (cat, sed, grep, head, tail …) auf solche Dateien ohne Zeilenkürzung ab.
  sparsam_hook.py post       PostToolUse: schreibt die Zeit der letzten Werkzeugnutzung (Stillstands-Erkennung)
                             und meldet einmalig bei 60 % und 80 % Kontext (Hinweistext in die Sitzung).
  sparsam_hook.py settings   schreibt die Settings-Datei mit beiden Hooks und gibt ihren Pfad aus.

Die Hook-Eingabe (JSON auf stdin) kommt von Claude Code. Der Hook lehnt höchstens ab – er beendet nie die Sitzung:
jeder interne Fehler endet mit Exit-Code 0 und ohne Ausgabe.

Schwellen (sparsam.json, Pfad $CLAU_SPARSAM_CONF, sonst ~/.config/clau/sparsam.json; fehlende Werte = Standard):
  datei_kb 200 · zeile_max 1000 · still_min 30 · anfrage_still_min 20 · warnungen [60, 80] · fenster 97000 (auch $CLAU_SPARSAM_FENSTER)
"""
import json
import os
import re
import shlex
import sys
import time

STANDARD = {"datei_kb": 200, "zeile_max": 1000, "still_min": 30, "anfrage_still_min": 20, "warnungen": [60, 80], "fenster": 97000,
            "schleife_hinweis": 5, "schleife_sperre": 8}
SCAN_BYTES = 4 * 1024 * 1024
LESEBEFEHLE = {"cat", "sed", "grep", "egrep", "fgrep", "head", "tail", "less", "more", "awk", "nl", "tac", "rg", "sort", "uniq"}
KUERZER = re.compile(r"(?:^|[\s|;&])(?:cut\s+-[cb]|fold\b|head\s+-c|tail\s+-c|wc\b|awk\s+.*substr)")
ZAEHLEN = re.compile(r"(?:^|\s)-[a-zA-Z]*[lcq][a-zA-Z]*(?:\s|$)")     # grep -l/-c/-q: kurze Ausgabe


def cache_ordner():
    return os.path.join(os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache"), "clau", "sparsam")


def konfig():
    k = dict(STANDARD)
    pfad = os.environ.get("CLAU_SPARSAM_CONF") or os.path.join(
        os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"), "clau", "sparsam.json")
    try:
        with open(pfad, encoding="utf-8") as f:
            d = json.load(f)
        for n in STANDARD:
            if n in d and type(d[n]) is type(STANDARD[n]):
                k[n] = d[n]
    except (OSError, ValueError):
        pass
    try:
        k["fenster"] = int(os.environ.get("CLAU_SPARSAM_FENSTER") or k["fenster"])
    except ValueError:
        pass
    return k


def datei_befund(pfad, k):
    """(Größe in KB, längste Zeile) – oder None, wenn die Datei harmlos ist oder nicht existiert."""
    try:
        if not os.path.isfile(pfad):
            return None
        groesse = os.path.getsize(pfad)
        laengste = 0
        with open(pfad, "rb") as f:
            gelesen = 0
            while gelesen < SCAN_BYTES:
                zeile = f.readline(max(k["zeile_max"] * 4, 8192))
                if not zeile:
                    break
                gelesen += len(zeile)
                laengste = max(laengste, len(zeile.rstrip(b"\r\n")))
                if laengste > k["zeile_max"]:
                    break
    except OSError:
        return None
    if groesse > k["datei_kb"] * 1024 or laengste > k["zeile_max"]:
        return groesse // 1024, laengste
    return None


def meldung(pfad, befund):
    kb, zeile = befund
    return ("Datei hat sehr lange Zeilen / ist zu groß (%s: %d KB, längste Zeile ≥ %d Zeichen). Der Kontext ist knapp: "
            "nutze lese(datei, von, bis) (MCP-Server sparsam, Werkzeug mcp__sparsam__lese) und suche(muster, pfad); "
            "oder Bash mit Zeilenkürzung, z. B. `sed -n '1,40p' datei | cut -c1-200`."
            % (os.path.basename(pfad), kb, zeile))


def _woerter(befehl):
    try:
        return shlex.split(befehl, comments=False, posix=True)
    except ValueError:
        return befehl.split()


def bash_pruefen(befehl, cwd, k):
    """Liefert (Pfad, Befund) der ersten problematischen Datei in einem Lesebefehl ohne Kürzung, sonst None."""
    if KUERZER.search(befehl):
        return None
    for teil in re.split(r"\||;|&&|\|\||\n", befehl):
        w = _woerter(teil)
        if not w:
            continue
        # führende Zuweisungen (VAR=x) und sudo/env überspringen
        while w and (re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", w[0]) or w[0] in ("sudo", "env", "time", "nice")):
            w = w[1:]
        if not w or os.path.basename(w[0]) not in LESEBEFEHLE:
            continue
        if os.path.basename(w[0]) in ("grep", "egrep", "fgrep", "rg") and ZAEHLEN.search(" " + " ".join(w[1:]) + " "):
            continue
        for a in w[1:]:
            if a.startswith("-") or not a:
                continue
            p = a if os.path.isabs(a) else os.path.join(cwd or os.getcwd(), a)
            p = os.path.expanduser(p) if a.startswith("~") else p
            b = datei_befund(p, k)
            if b:
                return p, b
    return None


def schleife_grund(d, k):
    """Gesperrt, wenn derselbe Aufruf schon so oft in Folge mit gleichem Ergebnis lief (Stufe 2 der Schleifen-Eskalation)."""
    tr, ab = d.get("transcript_path") or "", k.get("schleife_sperre", 0)
    if not tr or ab <= 0:
        return None
    try:
        import schleife
        if schleife.sperre_noetig(tr, d.get("tool_name") or "", d.get("tool_input") or {}, ab):
            return ("Gesperrt: genau dieser Aufruf lief schon %d× hintereinander mit identischem Ergebnis – ein weiterer bringt nichts Neues. "
                    "Ändere das Vorgehen: prüfe, ob Name, Pfad oder Annahme stimmen (z. B. nur nach dem Präfix suchen, andere Datei, andere Schreibweise), "
                    "oder melde per a2a_antworten, dass du feststeckst." % ab)
    except Exception:
        return None
    return None


def pre(d, k):
    name = d.get("tool_name") or ""
    ti = d.get("tool_input") or {}
    grund = schleife_grund(d, k)
    if grund:
        return {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny", "permissionDecisionReason": grund}}
    if name == "Read":
        if not ti.get("limit"):
            p = ti.get("file_path") or ""
            b = datei_befund(p, k) if p else None
            if b:
                grund = meldung(p, b)
    elif name == "Bash":
        r = bash_pruefen(str(ti.get("command") or ""), d.get("cwd") or "", k)
        if r:
            grund = meldung(*r)
    if not grund:
        return None
    return {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                   "permissionDecisionReason": grund}}


# ── PostToolUse: Stillstand + Kontext ────────────────────────────────────────

def _stempel_pfad(sid):
    return os.path.join(cache_ordner(), re.sub(r"[^A-Za-z0-9_-]", "_", sid)[:80] + ".json")


def stempel_lesen(sid):
    try:
        with open(_stempel_pfad(sid), encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def stempel_schreiben(sid, d):
    os.makedirs(cache_ordner(), mode=0o700, exist_ok=True)
    pfad = _stempel_pfad(sid)
    tmp = pfad + ".%d.tmp" % os.getpid()
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(d, f)
    os.chmod(tmp, 0o600)
    os.replace(tmp, pfad)


def kontext_tokens(transcript):
    """Tokens der letzten Antwort aus dem Verlauf (input + cache), oder None."""
    try:
        groesse = os.path.getsize(transcript)
        with open(transcript, "rb") as f:
            f.seek(max(0, groesse - 1024 * 1024))
            teile = f.read().splitlines()
    except OSError:
        return None
    for roh in reversed(teile):
        if b'"usage"' not in roh:
            continue
        try:
            u = ((json.loads(roh).get("message") or {}).get("usage")) or {}
        except ValueError:
            continue
        n = sum(int(u.get(x) or 0) for x in ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens"))
        if n:
            return n
    return None


def post(d, k):
    sid = d.get("session_id") or ""
    if not sid:
        return None
    st = stempel_lesen(sid)
    st["t"] = int(time.time())
    ausgabe = None
    tr = d.get("transcript_path") or ""
    n = kontext_tokens(tr) if tr else None
    if n and k["fenster"] > 0:
        pct = n * 100 // k["fenster"]
        st["pct"] = pct
        schon = set(st.get("gewarnt") or [])
        faellig = [w for w in sorted(k["warnungen"]) if pct >= w and w not in schon]
        if faellig:
            hoechste = faellig[-1]
            st["gewarnt"] = sorted(schon | set(faellig))
            text = ("Kontext %d %%: jetzt committen, Zwischenstand per a2a_antworten melden, dann die nächste Stufe beginnen."
                    % hoechste)
            if hoechste >= 80:
                text += " Der Kontext ist fast voll – nichts Großes mehr lesen, nur lese/suche/test_kurz benutzen."
            ausgabe = {"hookSpecificOutput": {"hookEventName": "PostToolUse", "additionalContext": text}}
    # Schleifen-Erkennung (Stufe 1: Hinweis, einmal je Wiederholungsfolge und noch einmal bei 12)
    try:
        import schleife
        r = schleife.erkennen(tr) if tr else None
        if not r:
            st.pop("schleife_gewarnt", None)
        elif r["n"] >= k.get("schleife_hinweis", 5):
            gew = st.setdefault("schleife_gewarnt", {})
            key = "%s:%s" % (r["name"], r["h"])
            stufe = 2 if r["n"] >= 12 else 1
            if gew.get(key, 0) < stufe:
                gew[key] = stufe
                t = ("Du wiederholst denselben Aufruf (%s, %d× in Folge, gleiches Ergebnis). Das bringt nichts Neues – wähle einen anderen Ansatz: "
                     "prüfe deine Annahme (Name/Pfad/Datei), suche breiter oder anders, oder melde per a2a_antworten, dass du feststeckst." % (r["name"], r["n"]))
                if ausgabe:
                    t = ausgabe["hookSpecificOutput"]["additionalContext"] + " " + t
                ausgabe = {"hookSpecificOutput": {"hookEventName": "PostToolUse", "additionalContext": t}}
    except Exception:
        pass
    try:
        stempel_schreiben(sid, st)
    except OSError:
        pass
    return ausgabe


def settings_schreiben():
    skript = os.path.abspath(__file__)
    basis = "%s %s" % (shlex.quote(sys.executable), shlex.quote(skript))
    s = {"hooks": {
        "PreToolUse": [{"matcher": "*", "hooks": [{"type": "command", "command": basis + " pre", "timeout": 10}]}],
        "PostToolUse": [{"matcher": "*", "hooks": [{"type": "command", "command": basis + " post", "timeout": 10}]}],
    }}
    os.makedirs(cache_ordner(), mode=0o700, exist_ok=True)
    pfad = os.path.join(cache_ordner(), "settings.json")
    tmp = pfad + ".%d.tmp" % os.getpid()
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(s, f, indent=1)
    os.chmod(tmp, 0o600)
    os.replace(tmp, pfad)
    return pfad


def main(argv):
    if argv and argv[0] == "settings":
        print(settings_schreiben())
        return 0
    try:
        d = json.loads(sys.stdin.read() or "{}")
        k = konfig()
        aus = pre(d, k) if argv and argv[0] == "pre" else post(d, k) if argv and argv[0] == "post" else None
        if aus:
            sys.stdout.write(json.dumps(aus, ensure_ascii=False))
    except Exception:        # nie die Sitzung stören
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
