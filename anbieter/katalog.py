"""Katalog der Modell-Anbieter (aus OpenClaw extrahiert, anbieter/katalog.json).

Nur Fakten: id, name, api_stil, base_url, auth[], faehigkeiten. Keine Schlüssel.
Nur Anbieter mit api_stil 'openai' sind jetzt (Phase 3) sofort nutzbar — sie
laufen über OpenAIKompatibel. 'anthropic'/'google'/'eigen' folgen später.
"""
import json
import os

_PFAD = os.path.join(os.path.dirname(os.path.abspath(__file__)), "katalog.json")


def laden(pfad=None):
    """Alle Katalog-Einträge als Liste von dicts."""
    with open(pfad or _PFAD, encoding="utf-8") as f:
        roh = json.load(f)
    return roh.get("anbieter", [])


def eintrag(id, pfad=None):
    """Der Katalog-Eintrag mit der gegebenen id (dict) oder None."""
    for e in laden(pfad):
        if e.get("id") == id:
            return e
    return None


def api_key_faehig(id, pfad=None):
    """True, wenn per API-Key nutzbar: api_stil 'openai' UND api_key-Auth vorhanden."""
    e = eintrag(id, pfad)
    if not e or e.get("api_stil") != "openai":
        return False
    return any(a.get("art") == "api_key" for a in (e.get("auth") or []))


def nutzbar(id, pfad=None):
    """(nutzbar, grund): nur api_stil 'openai' ist jetzt sofort nutzbar."""
    e = eintrag(id, pfad)
    if not e:
        return False, "nicht im Katalog"
    stil = e.get("api_stil")
    if stil == "openai":
        return True, ""
    return False, f"API-Stil {stil} noch nicht unterstützt"
