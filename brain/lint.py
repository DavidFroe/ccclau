#!/usr/bin/env python3
"""Baustein 2b — Aufräumlauf des Second Brain. NUR berichten, nichts löschen oder verschieben.

Prüft:
  - Dubletten: Seitenpaare mit Kosinus über CLAU_BRAIN_DUBLETTE (Embeddings)
  - Seiten ohne eingehende Links (von keiner anderen Seite verlinkt)
  - Seiten ohne Quelle
  - Eingang-Rückstand (offene Blöcke in wiki/eingang.md)

  python3 -m brain.lint
"""
import os
import re
import sys

import clau_conf
from brain import index as index_mod

from brain import ordner as _brain_ordner  # noqa: E402  (CLAU_BRAIN_DIR)
WIKI = _brain_ordner("wiki")


def _seiten(wiki):
    """{thema: (titel, text)} für alle Wiki-Seiten (ohne Struktur-Dateien)."""
    aus = {}
    if not os.path.isdir(wiki):
        return aus
    for name in sorted(os.listdir(wiki)):
        if not name.endswith(".md") or name.startswith("_"):
            continue
        with open(os.path.join(wiki, name), encoding="utf-8") as f:
            roh = f.read()
        titel = name[:-3]
        for zeile in roh.splitlines():
            if zeile.startswith("# "):
                titel = zeile[2:].strip()
                break
        aus[name[:-3]] = (titel, roh)
    return aus


def _hat_quelle(text):
    if "## Quellen" not in text:
        return False
    block = text.split("## Quellen")[-1]
    return bool(re.search(r"(?m)^- \S", block))


def lint(wiki=None, embed=None, dublette=None):
    """Prüft das Wiki und liefert ein Berichts-Objekt (dict). Löscht nichts."""
    wiki = wiki or WIKI
    dublette = float(dublette if dublette is not None else
                     clau_conf.get("CLAU_BRAIN_DUBLETTE", "0.82", "BRAIN_DUBLETTE"))
    seiten = _seiten(wiki)
    themen = sorted(seiten)

    # Dubletten über Embeddings
    doppel = []
    if embed and len(themen) >= 2:
        vekt = {}
        for t in themen:
            titel, roh = seiten[t]
            vekt[t] = embed([index_mod._einbett_text(titel, roh)])[0]
        for i in range(len(themen)):
            for j in range(i + 1, len(themen)):
                s = index_mod.kosinus(vekt[themen[i]], vekt[themen[j]])
                if s > dublette:
                    doppel.append((themen[i], themen[j], round(s, 4)))

    # eingehende Links (von einer anderen Seite)
    eingehend = set()
    for t in themen:
        for ziel in re.findall(r"\[\[([^\]]+)\]\]", seiten[t][1]):
            if ziel != t:
                eingehend.add(ziel)
    ohne_link = [t for t in themen if t not in eingehend]

    ohne_quelle = [t for t in themen if not _hat_quelle(seiten[t][1])]

    # Eingang-Rückstand
    eingang = 0
    if "eingang" in seiten:
        eingang = len(re.findall(r"(?m)^### ", seiten["eingang"][1]))

    return {"dubletten": doppel, "ohne_link": ohne_link, "ohne_quelle": ohne_quelle,
            "eingang": eingang, "seiten": len(themen)}


def bericht(r):
    """Menschenlesbarer Bericht aus dem dict."""
    zeilen = [f"Second-Brain-Lint: {r['seiten']} Seiten"]
    zeilen.append(f"  Dubletten ({len(r['dubletten'])}):")
    for a, b, s in r["dubletten"]:
        zeilen.append(f"    - {a} ↔ {b} ({s:.3f})")
    zeilen.append(f"  Ohne eingehenden Link ({len(r['ohne_link'])}): {', '.join(r['ohne_link']) or '–'}")
    zeilen.append(f"  Ohne Quelle ({len(r['ohne_quelle'])}): {', '.join(r['ohne_quelle']) or '–'}")
    zeilen.append(f"  Eingang-Rückstand: {r['eingang']} Block(e)")
    return "\n".join(zeilen)


def main(argv):
    from brain import qq
    print(bericht(lint(embed=qq.embeddings)))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
