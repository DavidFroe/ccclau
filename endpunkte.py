#!/usr/bin/env python3
"""
endpunkte.py — Übersicht aller Endpunkte (QuiteQue, Anthropic, weitere Anbieter) für das Menü "k".

Aufruf:
  endpunkte.py liste <quiteque-url>   Zeilen: id <TAB> name <TAB> symbol <TAB> detail
Ids: qq | anthropic | <anbieter-id aus providers.ANBIETER>
Symbol: ok (läuft/eingerichtet) | aus (nicht eingerichtet) | down (nicht erreichbar)
"""
import os
import sys
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import providers  # noqa: E402


def qq_status(url):
    if not url or "<" in url:
        return "aus", "keine Adresse hinterlegt"
    try:
        with urllib.request.urlopen(url.rstrip("/") + "/v1/models", timeout=3) as r:
            r.read(1)
        return "ok", url
    except Exception:
        return "down", url + "  (antwortet nicht)"


def zeilen(qq_url):
    cfg = providers.load_config()
    s, d = qq_status(qq_url)
    out = [("qq", "QuiteQue", s, d)]
    a = cfg.get("anthropic") or {}
    if a.get("modus") == "key":
        out.append(("anthropic", "Anthropic", "ok", "API-Key (Abrechnung pro Token)"))
    else:
        out.append(("anthropic", "Anthropic", "ok", "Claude-Abo (Anmeldung durch Claude Code)"))
    gesetzt = cfg.get("anbieter") or {}
    for pid, a in providers.ANBIETER.items():
        p = gesetzt.get(pid) or {}
        if p.get("key"):
            n = len(p.get("models") or [])
            out.append((pid, a["name"], "ok", f"Key {providers.maske(p['key'])}  ({n} Modelle)"))
        else:
            out.append((pid, a["name"], "aus", "nicht eingerichtet"))
    return out


def main(argv):
    if len(argv) >= 2 and argv[1] == "liste":
        for z in zeilen(argv[2] if len(argv) > 2 else ""):
            print("\t".join(z))
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
