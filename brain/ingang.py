#!/usr/bin/env python3
"""Baustein 1 — Eingang des Second Brain.

Dateien (md, txt, pdf) und freier Text landen roh unter brain/raw/<datum>-<slug>.md.
Der Compiler (compile.py) verarbeitet genau diese Rohdateien.

  python3 -m brain.ingang text "Notiztext …"
  python3 -m brain.ingang datei /pfad/zur/datei.md
  python3 -m brain.ingang pfad /ordner/     (alle md/txt/pdf darin)
"""
import datetime
import os
import re
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
from brain import ordner as _brain_ordner  # noqa: E402  (CLAU_BRAIN_DIR)
RAW = _brain_ordner("raw")
QUELLEN = ("md", "txt", "pdf")


def slug(text, laenge=40):
    """Dateinamen-freundlicher Kurztitel aus Text (Umlaute bleiben lesbar)."""
    text = re.sub(r"[^\w\s-]", "", text, flags=re.UNICODE)
    text = re.sub(r"\s+", "-", text.strip()).strip("-")
    return (text[:laenge].strip("-") or "notiz")


def _text_aus_datei(pfad):
    ext = os.path.splitext(pfad)[1].lower()
    if ext in (".md", ".txt"):
        with open(pfad, encoding="utf-8", errors="replace") as f:
            return f.read()
    if ext == ".pdf":
        return _pdf_text(pfad)
    raise ValueError(f"Dateityp nicht erlaubt: {ext} (erlaubt: {', '.join(QUELLEN)})")


def _pdf_text(pfad):
    for mod in ("pypdf", "PyPDF2"):
        try:
            m = __import__(mod)
        except ImportError:
            continue
        try:
            r = m.PdfReader(pfad)
            return "\n\n".join((p.extract_text() or "") for p in r.pages)
        except Exception as e:  # noqa: BLE001
            raise RuntimeError(f"PDF-Text konnte nicht gelesen werden ({e})")
    raise RuntimeError("Keine PDF-Bibliothek (pypdf) installiert — PDF-Text wird nicht extrahiert. "
                       "Datei wurde aber unter raw/ gespeichert.")


def _kopf(titel, quelle, datum, paperless_id=None, paperless_url=None):
    zeilen = [f"quelle: {quelle}", f"datum: {datum}"]
    if paperless_id:
        zeilen.append(f"paperless_id: {paperless_id}")
    if paperless_url:
        zeilen.append(f"paperless_url: {paperless_url}")
    return "---\n" + "\n".join(zeilen) + "\n---\n\n" + f"# {titel}\n\n"


def kopf_lesen(pfad):
    """Kopfzeilen (quelle, datum, paperless_id, paperless_url) einer Rohdatei als dict."""
    aus = {}
    try:
        with open(pfad, encoding="utf-8") as f:
            inhalt = f.read()
    except OSError:
        return aus
    if not inhalt.startswith("---"):
        return aus
    ende = inhalt.find("\n---", 3)
    for zeile in inhalt[3:ende].splitlines():
        if ":" in zeile:
            k, v = zeile.split(":", 1)
            aus[k.strip()] = v.strip()
    return aus


def add_text(text, quelle="eingabe", paperless_id=None, paperless_url=None):
    """Freien Text als Rohdatei ablegen. Liefert den Pfad."""
    text = text.strip()
    if not text:
        raise ValueError("Kein Text übergeben.")
    datum = datetime.date.today().isoformat()
    os.makedirs(RAW, exist_ok=True)               # neues Brain (CLAU_BRAIN_DIR): Eingang anlegen
    pfad = os.path.join(RAW, f"{datum}-{slug(text)}.md")
    n = 2
    while os.path.exists(pfad):
        pfad = os.path.join(RAW, f"{datum}-{slug(text)}-{n}.md")
        n += 1
    with open(pfad, "w", encoding="utf-8") as f:
        f.write(_kopf(slug(text), quelle, datum, paperless_id, paperless_url) + text + "\n")
    return pfad


def add_datei(pfad, quelle=None, paperless_id=None, paperless_url=None):
    """Eine Datei (md/txt/pdf) als Rohdatei ablegen. Liefert den Pfad."""
    if not os.path.isfile(pfad):
        raise FileNotFoundError(pfad)
    text = _text_aus_datei(pfad)
    if not text.strip():
        raise ValueError(f"Kein Text in {os.path.basename(pfad)}.")
    quelle = quelle or os.path.basename(pfad)
    datum = datetime.date.today().isoformat()
    os.makedirs(RAW, exist_ok=True)
    ziel = os.path.join(RAW, f"{datum}-{slug(os.path.splitext(os.path.basename(pfad))[0])}.md")
    n = 2
    while os.path.exists(ziel):
        ziel = os.path.join(RAW, f"{datum}-{slug(os.path.splitext(os.path.basename(pfad))[0])}-{n}.md")
        n += 1
    with open(ziel, "w", encoding="utf-8") as f:
        f.write(_kopf(os.path.splitext(os.path.basename(pfad))[0], quelle, datum,
                      paperless_id, paperless_url) + text + "\n")
    return ziel


def add_ordner(ordner):
    """Alle md/txt/pdf in einem Ordner ablegen. Liefert eine Liste von Pfaden."""
    if not os.path.isdir(ordner):
        raise NotADirectoryError(ordner)
    aus = []
    for name in sorted(os.listdir(ordner)):
        if os.path.splitext(name)[1].lower() in QUELLEN:
            aus.append(add_datei(os.path.join(ordner, name)))
    return aus


def neu():
    """Rohdateien, die noch nicht kompiliert sind (kein .done daneben)."""
    if not os.path.isdir(RAW):
        return []
    aus = []
    for name in sorted(os.listdir(RAW)):
        if name.endswith(".md") and not os.path.exists(os.path.join(RAW, name + ".done")):
            aus.append(os.path.join(RAW, name))
    return aus


def _paperless_flagge(argv):
    """--paperless-id / --paperless-url aus den Argumenten herauslösen."""
    pid, purl, rest = None, None, []
    i = 0
    while i < len(argv):
        if argv[i] == "--paperless-id" and i + 1 < len(argv):
            pid = argv[i + 1]; i += 2; continue
        if argv[i] == "--paperless-url" and i + 1 < len(argv):
            purl = argv[i + 1]; i += 2; continue
        rest.append(argv[i]); i += 1
    return pid, purl, rest


def main(argv):
    pid, purl, argv = _paperless_flagge(argv)
    if len(argv) >= 3 and argv[0] in ("text", "datei", "pfad"):
        if argv[0] == "text":
            print(add_text(" ".join(argv[2:]), paperless_id=pid, paperless_url=purl))
        elif argv[0] == "datei":
            print(add_datei(argv[2], paperless_id=pid, paperless_url=purl))
        else:
            for p in add_ordner(argv[2]):
                print(p)
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
