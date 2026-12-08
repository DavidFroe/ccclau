#!/usr/bin/env python3
"""Baustein 2b — Embedding-Index der Wiki-Seiten (Ähnlichkeitssuche statt Themen erfinden).

Vor der Modellfrage findet der Index die ähnlichsten vorhandenen Seiten und gibt sie dem
Compiler zur Auswahl (ergaenzen vs. neu). Embeddings: bge-m3 (1024 Dim.) über QuiteQue
/v1/embeddings (brain/qq.py, alle fünf Pflicht-Header).

Zwei Backends, gewählt über CLAU_BRAIN_INDEX=lokal|qdrant:
  lokal  = SQLite-Datei neben dem Wiki (Standard, Kosinus in reinem Python, kein neuer Dienst)
  qdrant = Sammlung wiki_<projekt> über die Qdrant-HTTP-API (CLAU_QDRANT_URL)

Hinweis: witheRAGs /index ist an Paperless-Dokument-IDs gebunden und passt für Wiki-Seiten
nicht — gleiche Technik, eigene Sammlung.

  python3 -m brain.index aufbauen     Index neu aus dem Wiki aufbauen
  python3 -m brain.index suche <text> die k ähnlichsten Seiten zeigen
"""
import hashlib
import json
import math
import os
import sqlite3
import sys
import urllib.error
import urllib.request

import clau_conf
from brain import qq

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
from brain import ordner as _brain_ordner  # noqa: E402  (CLAU_BRAIN_DIR)
WIKI = _brain_ordner("wiki")
# Dateien, die nicht Teil der Ähnlichkeitssuche sind (Struktur, Durchsicht)
_AUSSCHLUSS = ("_struktur.md", "eingang.md")


def kosinus(a, b):
    """Kosinus-Ähnlichkeit zweier Vektoren (reines Python), 0.0 bei leerem/null-Vektor."""
    if not a or not b:
        return 0.0
    n = min(len(a), len(b))
    dot = sum(x * y for x, y in zip(a[:n], b[:n]))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na == 0.0 or nb == 0.0:
        return 0.0
    return dot / (na * nb)


def _seitentext_seiten(wiki):
    """(thema, titel, text) für jede indexierbare Wiki-Seite im Ordner."""
    aus = []
    if not os.path.isdir(wiki):
        return aus
    for name in sorted(os.listdir(wiki)):
        if not name.endswith(".md") or name in _AUSSCHLUSS or name.startswith("_"):
            continue
        with open(os.path.join(wiki, name), encoding="utf-8") as f:
            roh = f.read()
        titel = name[:-3]
        for zeile in roh.splitlines():
            if zeile.startswith("# "):
                titel = zeile[2:].strip()
                break
        aus.append((name[:-3], titel, _einbett_text(titel, roh)))
    return aus


def _einbett_text(titel, roh):
    """Titel + Zusammenfassung/Anfang des Textes — das wird eingebettet."""
    return (titel + "\n" + roh).strip()[:800]


class _Lokal:
    """SQLite-Backend: eine Zeile pro Seite, Vektor als JSON, Kosinus in Python."""

    def __init__(self, pfad):
        os.makedirs(os.path.dirname(pfad), exist_ok=True)
        self.db = sqlite3.connect(pfad)
        self.db.execute("CREATE TABLE IF NOT EXISTS seite "
                        "(thema TEXT PRIMARY KEY, titel TEXT, text TEXT, vektor TEXT)")
        self.db.commit()

    def speichern(self, thema, titel, text, vektor):
        self.db.execute("INSERT OR REPLACE INTO seite VALUES (?,?,?,?)",
                        (thema, titel, text, json.dumps(vektor)))
        self.db.commit()

    def loeschen(self, thema):
        self.db.execute("DELETE FROM seite WHERE thema=?", (thema,))
        self.db.commit()

    def alle(self):
        return [(r[0], r[1], r[2], json.loads(r[3]))
                for r in self.db.execute("SELECT thema,titel,text,vektor FROM seite")]

    def leeren(self):
        self.db.execute("DELETE FROM seite")
        self.db.commit()

    def schliessen(self):
        self.db.close()


class _Qdrant:
    """Qdrant-Backend: Sammlung wiki_<projekt>, Punkte über die HTTP-API."""

    def __init__(self, url, sammlung):
        self.url = url.rstrip("/")
        self.sammlung = sammlung
        self._stellen()

    def _req(self, meth, pfad, payload=None):
        data = json.dumps(payload).encode("utf-8") if payload is not None else None
        req = urllib.request.Request(self.url + pfad, data=data,
                                     headers={"Content-Type": "application/json"}, method=meth)
        with urllib.request.urlopen(req) as r:
            return json.load(r)

    def _stellen(self):
        try:
            self._req("GET", f"/collections/{self.sammlung}")
        except urllib.error.HTTPError:
            self._req("PUT", f"/collections/{self.sammlung}",
                      {"vectors": {"size": 1024, "distance": "Cosine"}})

    @staticmethod
    def _id(thema):
        return int(hashlib.md5(thema.encode("utf-8")).hexdigest()[:15], 16)

    def speichern(self, thema, titel, text, vektor):
        self._req("PUT", f"/collections/{self.sammlung}/points",
                  {"points": [{"id": self._id(thema), "vector": vektor,
                               "payload": {"thema": thema, "titel": titel, "text": text}}]})

    def loeschen(self, thema):
        self._req("POST", f"/collections/{self.sammlung}/points/delete",
                  {"points": [self._id(thema)]})

    def alle(self):
        aus, offset = [], None
        while True:
            payload = {"limit": 256, "with_payload": True, "with_vector": True}
            if offset:
                payload["offset"] = offset
            r = self._req("POST", f"/collections/{self.sammlung}/points/scroll", payload)
            for p in r["result"]["points"]:
                pl = p["payload"]
                aus.append((pl["thema"], pl["titel"], pl["text"], p["vector"]))
            if not r["result"].get("next_offset"):
                break
            offset = r["result"]["next_offset"]
        return aus

    def leeren(self):
        try:
            self._req("DELETE", f"/collections/{self.sammlung}")
        except urllib.error.HTTPError:
            pass
        self._stellen()

    def schliessen(self):
        pass


class Index:
    """Fassade über das gewählte Backend: einbetten, speichern, ähnlich, neu_aufbauen."""

    def __init__(self, wiki=None, projekt="brain", backend=None, pfad=None, embed=None):
        self.wiki = wiki or WIKI
        self.projekt = projekt
        self.embed = embed or qq.embeddings
        cfg_backend = clau_conf.get("CLAU_BRAIN_INDEX", "lokal", "BRAIN_INDEX").strip().lower()
        b = (backend or cfg_backend).lower()
        if b == "qdrant":
            url = clau_conf.get("CLAU_QDRANT_URL", "", "QDRANT_URL")
            if not url:
                raise ValueError("CLAU_QDRANT_URL fehlt für das qdrant-Backend.")
            self._b = _Qdrant(url, f"wiki_{projekt}")
        else:
            self._b = _Lokal(pfad or os.path.join(os.path.dirname(self.wiki), "index.sqlite"))

    def einbetten(self, text):
        return self.embed([text])[0]

    def speichern(self, thema, titel, text):
        """Seite einbetten und (neu) speichern."""
        self._b.speichern(thema, titel, text, self.einbetten(text))

    def aktualisieren(self, thema, titel, text):
        """Geänderte Seite neu einbetten (Upsert)."""
        self.speichern(thema, titel, text)

    def loeschen(self, thema):
        self._b.loeschen(thema)

    def alle(self):
        return [(thema, titel) for thema, titel, _t, _v in self._b.alle()]

    def auszug(self, thema, laenge=240):
        for t, _titel, text, _v in self._b.alle():
            if t == thema:
                return " ".join(text.split())[:laenge]
        return ""

    def aehnlich(self, text, k=5):
        """Die k ähnlichsten Seiten: [(thema, titel, score)] absteigend."""
        v = self.einbetten(text)
        ergebnis = [(kosinus(v, sv), t, ti) for t, ti, _x, sv in self._b.alle()]
        ergebnis.sort(key=lambda x: x[0], reverse=True)
        return [(t, ti, round(s, 4)) for s, t, ti in ergebnis[:k]]

    def neu_aufbauen(self):
        """Index komplett aus dem Wiki-Ordner neu aufbauen. Liefert die Anzahl Seiten."""
        self._b.leeren()
        seiten = _seitentext_seiten(self.wiki)
        if seiten:
            texte = [s[2] for s in seiten]
            vektoren = self.embed(texte)
            for (thema, titel, text), v in zip(seiten, vektoren):
                self._b.speichern(thema, titel, text, v)
        return len(seiten)

    def schliessen(self):
        self._b.schliessen()


def main(argv):
    if argv and argv[0] == "aufbauen":
        idx = Index()
        print(f"Index aufgebaut: {idx.neu_aufbauen()} Seiten.")
        idx.schliessen()
        return 0
    if argv and argv[0] == "suche" and len(argv) >= 2:
        idx = Index()
        for thema, titel, score in idx.aehnlich(" ".join(argv[1:])):
            print(f"{score:.3f}  {thema}  ({titel})")
        idx.schliessen()
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
