#!/usr/bin/env python3
"""Baustein 2 — Wiki-Compiler des Second Brain.

Liest neue Rohdateien (brain/raw/*.md ohne .done), fragt ein Modell über QuiteQue
ab und schreibt/aktualisiert Wiki-Seiten wiki/<thema>.md. Bestehende Seiten werden
ergänzt, nicht überschrieben; der Compiler zeigt den Diff.

  python3 -m brain.compile            alle offenen Rohdateien
  python3 -m brain.compile <rohpfad>  nur eine
"""
import datetime
import difflib
import json
import os
import re
import sys

import clau_conf
from brain import qq

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WIKI = os.path.join(REPO, "brain", "wiki")

SYSTEM = (
    "Du bist der Compiler eines privaten Second-Brain-Wikis. Aus einer Rohnotiz "
    "lieferst du EIN JSON-Objekt (kein Markdown-Fence, kein zusätzlicher Text) mit den Feldern: "
    '"thema" (kurzer kebab-case-Name der Wiki-Seite, z. B. "kiCad-layout"), '
    '"titel" (Menschentitel), "zusammenfassung" (2-5 Sätze Markdown, sachlich), '
    '"links" (Liste von kebab-case-Namen verwandter Seiten, darf leer sein). '
    "Antworte immer auf Deutsch. Nur das JSON."
)


class KompilierFehler(Exception):
    """Modellantwort unbrauchbar (leer, nur Denken, kein JSON) — wird nicht still verworfen."""


def _thema_pfad(thema):
    thema = re.sub(r"[^a-z0-9-]+", "-", thema.lower()).strip("-") or "allgemein"
    return os.path.join(WIKI, thema + ".md")


def parse_antwort(text):
    """Modellantwort in {thema, titel, zusammenfassung, links} aufteilen.

    Wirft KompilierFehler, wenn das Ergebnis leer oder nur 'Denken' ist.
    """
    if not text or not text.strip():
        raise KompilierFehler("Modellantwort ist leer.")
    roh = text.strip()
    # Markdown-Fence und vorangestelltes Denken entfernen, dann erstes JSON-Objekt suchen.
    roh = re.sub(r"^```[a-zA-Z]*\s*", "", roh)
    roh = re.sub(r"```\s*$", "", roh)
    start = roh.find("{")
    if start == -1:
        raise KompilierFehler(f"Kein JSON in der Modellantwort: {text[:160]!r}")
    try:
        obj, _ = json.JSONDecoder().raw_decode(roh[start:])
    except ValueError as e:
        raise KompilierFehler(f"JSON nicht lesbar ({e}): {text[:160]!r}")
    if not isinstance(obj, dict):
        raise KompilierFehler("Modellantwort ist kein Objekt.")
    thema = str(obj.get("thema") or "").strip()
    titel = str(obj.get("titel") or "").strip()
    zsam = str(obj.get("zusammenfassung") or "").strip()
    links = obj.get("links") or []
    if not isinstance(links, list):
        links = [str(links)]
    links = [re.sub(r"[^a-z0-9-]+", "-", str(x).lower()).strip("-") for x in links]
    links = [x for x in links if x]
    if not zsam or not thema:
        raise KompilierFehler(f"Antwort ohne Thema/Zusammenfassung (nur 'Denken'?): {text[:160]!r}")
    return {"thema": thema, "titel": titel or thema, "zusammenfassung": zsam, "links": links}


def _seite_lesen(pfad):
    if not os.path.exists(pfad):
        return None
    with open(pfad, encoding="utf-8") as f:
        return f.read()


def _seite_schreiben(pfad, inhalt):
    os.makedirs(os.path.dirname(pfad), exist_ok=True)
    tmp = pfad + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(inhalt)
    os.replace(tmp, pfad)


def _neu_seite(d, quelle):
    """Neue Seite: Titel, ein Ergänzungsblock, Links, Quellen (inkl. dieser Rohdatei)."""
    datum = datetime.date.today().isoformat()
    block = f"### {datum} ({quelle})\n\n{d['zusammenfassung']}\n"
    return f"# {d['titel']}\n\n{block}\n" + _links_blatt(d["links"]) + _quellen_blatt([quelle])


def _links_blatt(links):
    return "\n## Links\n\n" + "".join(f"- [[{x}]]\n" for x in links) if links else ""


def _quellen_blatt(quellen):
    return "\n## Quellen\n\n" + "".join(f"- {q}\n" for q in quellen) if quellen else ""


def _ergaenzen(alter_text, d, quelle):
    """Seite ergänzen: neuen Block vor die Sektionen setzen, Links/Quellen vereinigen — nie überschreiben."""
    datum = datetime.date.today().isoformat()
    block = f"### {datum} ({quelle})\n\n{d['zusammenfassung']}\n"
    # Inhalt = alles bis zur ersten Sektions-Überschrift (## Links / ## Quellen)
    m = re.search(r"\n## (Links|Quellen)", alter_text)
    inhalt = alter_text[:m.start()] if m else alter_text
    # Links und Quellen aus dem Bestand übernehmen und um die neuen vereinigen
    links = set(re.findall(r"\[\[([^\]]+)\]\]", alter_text)) | set(d["links"])
    quellen = re.findall(r"(?m)^- (.+?)\s*$", alter_text.split("## Quellen")[-1]) if "## Quellen" in alter_text else []
    if quelle and quelle not in quellen:
        quellen.append(quelle)
    text = inhalt.rstrip() + "\n\n" + block + "\n"
    text += _links_blatt(sorted(links))
    text += _quellen_blatt(quellen)
    return text


def kompilieren(rohpfad, chat=None, model=None):
    """Eine Rohdatei in die Wiki-Seite einarbeiten. Liefert (seitenpfad, diff, info)."""
    chat = chat or qq.chat
    with open(rohpfad, encoding="utf-8") as f:
        roh = f.read()
    quelle = os.path.relpath(rohpfad, REPO)
    antwort = chat(roh, system=SYSTEM, model=model, request_context="brain-compile")
    d = parse_antwort(antwort)
    pfad = _thema_pfad(d["thema"])
    alt = _seite_lesen(pfad)
    if alt is None:
        neu = _neu_seite(d, quelle)
    else:
        neu = _ergaenzen(alt, d, quelle)
    diff = "".join(difflib.unified_diff(alt.splitlines(True) if alt else [],
                                        neu.splitlines(True),
                                        fromfile="wiki (alt)", tofile="wiki (neu)"))
    _seite_schreiben(pfad, neu)
    open(rohpfad + ".done", "w").close()
    return pfad, diff, d


def alle(chat=None, model=None):
    """Alle offenen Rohdateien kompilieren. Liefert eine Liste von (rohpfad, seitenpfad, diff, info)."""
    from brain import ingang
    aus = []
    for rohpfad in ingang.neu():
        try:
            pfad, diff, d = kompilieren(rohpfad, chat=chat, model=model)
            aus.append((rohpfad, pfad, diff, d))
        except KompilierFehler as e:
            print(f"FEHLER {os.path.basename(rohpfad)}: {e}", file=sys.stderr)
    return aus


def main(argv):
    chat = None  # Standard: qq.chat
    if argv and os.path.isfile(argv[0]):
        pfad, diff, d = kompilieren(argv[0], chat=chat)
        print(f"→ {os.path.relpath(pfad, REPO)} ({d['thema']})")
        print(diff or "(neue Seite, kein Diff)")
    else:
        ergebnis = alle(chat=chat)
        for rohpfad, pfad, diff, d in ergebnis:
            print(f"→ {os.path.relpath(pfad, REPO)} aus {os.path.basename(rohpfad)}")
            print(diff or "(neue Seite, kein Diff)")
        if not ergebnis:
            print("Nichts zu kompilieren (keine offenen Rohdateien).")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
