#!/usr/bin/env python3
"""Baustein — Stichwortsuche im Second-Brain-Wiki (Dokumentweg C).

SQLite-FTS5-Volltextindex über alle Wiki-Seiten (Titel, Text, Frontmatter
quelle/paperless_url). Neu aufbauen und inkrementell aktualisieren (Datei-Änderungszeit).
Kein Netz, keine Zusatzpakete — nur die Standardbibliothek.

  suchen(frage, wiki, n=5) → Liste von Treffern (Seite, Auszug mit Treffer, Link,
  optional Paperless-Link). Optional wird die Vektorsuche (brain/index.py) mit
  einbezogen, wenn ein Index übergeben wird und Daten enthält; die Treffer werden
  nach Seite zusammengefasst.

  python3 -m brain.suche <Stichwort …>
"""
import os
import re
import sqlite3
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
from brain import ordner as _brain_ordner  # noqa: E402  (CLAU_BRAIN_DIR)
WIKI = _brain_ordner("wiki")
# Seiten, die nicht gesucht werden (Strukturdefinition)
_AUSSCHLUSS_PREFIX = "_"


def _db_pfad(wiki):
    return os.path.join(os.path.dirname(wiki), "suche.sqlite")


def _titel_und_text(roh):
    """Titel (erste Überschrift, sonst Dateiname) — Titel wird separat zurückgegeben."""
    titel = ""
    for zeile in roh.splitlines():
        if zeile.startswith("# "):
            titel = zeile[2:].strip()
            break
    return titel


def _paperless_url(roh):
    """Paperless-PDF-Link aus Frontmatter oder aus dem Quellen-Block ([PDF](…))."""
    m = re.search(r"(?m)^paperless_url:\s*(\S+)", roh)
    if m:
        return m.group(1).strip()
    m = re.search(r"\[PDF\]\(([^)\s]+)\)", roh)
    if m:
        return m.group(1).strip()
    return ""


def _quelle(roh):
    m = re.search(r"(?m)^quelle:\s*(\S.*)$", roh)
    return m.group(1).strip() if m else ""


class Volltext:
    """FTS5-Index über die Wiki-Seiten; inkrementell über die Datei-Änderungszeit."""

    def __init__(self, wiki=None, pfad=None):
        self.wiki = wiki or WIKI
        self.db = sqlite3.connect(pfad or _db_pfad(self.wiki))
        self.db.execute("CREATE TABLE IF NOT EXISTS seite "
                        "(thema TEXT PRIMARY KEY, pfad TEXT, mtime REAL, titel TEXT, "
                        "quelle TEXT, paperless_url TEXT, text TEXT)")
        self.db.execute("CREATE VIRTUAL TABLE IF NOT EXISTS seite_fts "
                        "USING fts5(thema UNINDEXED, titel, text)")
        self.db.commit()

    # ── Indexpflege ────────────────────────────────────────────────────────
    def _dateien(self):
        """{thema: (pfad, mtime)} der indexierbaren Wiki-Seiten."""
        aus = {}
        if not os.path.isdir(self.wiki):
            return aus
        for name in sorted(os.listdir(self.wiki)):
            if not name.endswith(".md") or name.startswith(_AUSSCHLUSS_PREFIX):
                continue
            pfad = os.path.join(self.wiki, name)
            aus[name[:-3]] = (pfad, os.path.getmtime(pfad))
        return aus

    def _eintrag(self, db, thema, pfad, mtime, roh):
        db.execute("DELETE FROM seite_fts WHERE thema=?", (thema,))
        db.execute("DELETE FROM seite WHERE thema=?", (thema,))
        db.execute("INSERT INTO seite VALUES (?,?,?,?,?,?,?)",
                   (thema, pfad, mtime, _titel_und_text(roh) or thema,
                    _quelle(roh), _paperless_url(roh), roh))
        db.execute("INSERT INTO seite_fts (thema, titel, text) VALUES (?,?,?)",
                   (thema, _titel_und_text(roh) or thema, roh))

    def aktualisieren(self):
        """Inkrementell: neue/geänderte Seiten indexieren, gelöschte entfernen. Liefert (neu, entfernt)."""
        dateien = self._dateien()
        alt = {r[0]: r[1] for r in self.db.execute("SELECT thema, mtime FROM seite")}
        geaendert = 0
        for thema, (pfad, mtime) in dateien.items():
            if alt.get(thema) == mtime:
                continue
            with open(pfad, encoding="utf-8", errors="replace") as f:
                roh = f.read()
            self._eintrag(self.db, thema, pfad, mtime, roh)
            geaendert += 1
        entfernt = 0
        for thema in set(alt) - set(dateien):
            self.db.execute("DELETE FROM seite_fts WHERE thema=?", (thema,))
            self.db.execute("DELETE FROM seite WHERE thema=?", (thema,))
            entfernt += 1
        self.db.commit()
        return geaendert, entfernt

    def neu_aufbauen(self):
        """Index komplett neu aufbauen. Liefert die Anzahl indexierter Seiten."""
        self.db.execute("DELETE FROM seite_fts")
        self.db.execute("DELETE FROM seite")
        self.db.commit()
        return self.aktualisieren()[0]

    def anzahl(self):
        return self.db.execute("SELECT COUNT(*) FROM seite").fetchone()[0]

    def schliessen(self):
        self.db.close()

    # ── Suche ──────────────────────────────────────────────────────────────
    def fts(self, frage, n=5):
        """FTS5-Treffer: Liste von (thema, titel, auszug, bm25) absteigend nach Relevanz."""
        match = _match(frage)
        if match is None:
            return []
        sql = ("SELECT s.thema, s.titel, "
               "snippet(seite_fts, 2, '⟪', '⟫', ' … ', 14) AS auszug, "
               "bm25(seite_fts) AS rang "
               "FROM seite_fts JOIN seite s ON s.thema = seite_fts.thema "
               "WHERE seite_fts MATCH ? ORDER BY rang LIMIT ?")
        aus = []
        for thema, titel, auszug, rang in self.db.execute(sql, (match, n)):
            if not auszug:
                auszug = " ".join(titel.split())[:140]
            aus.append((thema, titel, auszug, rang))
        return aus


def _match(frage):
    """Sicheren FTS5-MATCH-Ausdruck aus einer freien Frage (Wörter als Phrasen, ODER-verknüpft)."""
    tokens = re.findall(r"[\w']+", frage or "", flags=re.UNICODE)
    gesehene, aus = set(), []
    for t in tokens:
        if t.lower() in gesehene:
            continue
        gesehene.add(t.lower())
        aus.append(t)
    if not aus:
        return None
    return " OR ".join('"' + t.replace('"', "") + '"' for t in aus)


def suchen(frage, wiki=None, n=5, index=None):
    """Stichwortsuche im Wiki. Liefert eine Liste von Treffern (dicts), absteigend.

    Jeder Treffer: {seite, titel, auszug, link, paperless, quelle, quelle_methode}.
    FTS5 ist die Basis; liegt ein Vektor-Index (brain/index.py) mit Daten vor, werden
    dessen Treffer nach Seite zusammengefasst (zusätzlich, falls nicht schon dabei).
    """
    wiki = wiki or WIKI
    v = Volltext(wiki=wiki)
    v.aktualisieren()
    try:
        ergebnis = {}
        for thema, titel, auszug, _rang in v.fts(frage, n=n):
            meta = _meta(v, thema)
            ergebnis[thema] = {"seite": thema, "titel": titel, "auszug": auszug,
                               "link": meta["link"], "paperless": meta["paperless"],
                               "quelle": meta["quelle"], "methode": "text"}
        if index is not None:
            try:
                daten = index.alle()
            except Exception:  # noqa: BLE001 — Index unbrauchbar → nur FTS
                daten = []
            if daten:
                for thema, _titel, score in index.aehnlich(frage, k=n):
                    if score < 0.30 or thema in ergebnis:
                        continue
                    meta = _meta(v, thema)
                    ergebnis[thema] = {"seite": thema, "titel": _titel,
                                       "auszug": index.auszug(thema),
                                       "link": meta["link"], "paperless": meta["paperless"],
                                       "quelle": meta["quelle"], "methode": "vektor"}
        treffer = list(ergebnis.values())
        treffer.sort(key=lambda t: (t["methode"] != "text", t["seite"]))
        return treffer[:n]
    finally:
        v.schliessen()


def _meta(v, thema):
    """Link (relativ zum Repo) plus Paperless-/Quellen-Angaben einer Seite."""
    row = v.db.execute("SELECT pfad, paperless_url, quelle FROM seite WHERE thema=?",
                       (thema,)).fetchone()
    if not row:
        return {"link": "", "paperless": "", "quelle": ""}
    pfad, paperless, quelle = row
    try:
        link = os.path.relpath(pfad, REPO)
    except ValueError:
        link = pfad
    return {"link": link, "paperless": paperless or "", "quelle": quelle or ""}


def main(argv):
    if not argv:
        print(__doc__)
        return 2
    frage = " ".join(argv)
    treffer = suchen(frage)
    if not treffer:
        print("nichts gefunden")
        return 0
    for t in treffer:
        print(f"{t['seite']}  ({t['methode']})  {t['link']}")
        print(f"  {t['auszug']}")
        if t["paperless"]:
            print(f"  PDF: {t['paperless']}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
