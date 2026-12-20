#!/usr/bin/env python3
"""budget.py – Verbrauchsgrenze (Tokens und/oder Dollar) für eine Subagenten-Sitzung, im owl_proxy überwacht.

Der Proxy sieht jede Antwort samt Verbrauch und zählt mit (Eingabe + Ausgabe jeder Anfrage, wie es das Sitzungsprotokoll
auch summiert). Bei 80 % bekommt das Modell einmal den Hinweis, abzuschließen; ist das Budget erreicht, lehnt der Proxy jede
weitere Anfrage mit klarer Meldung ab. Der Stand liegt in einer Datei (überlebt ein Fortsetzen der Sitzung) und wird vom
Spawn-Wächter, vom Panel und von `clau --spawn-result` gelesen.
Dollar nur bei bezahlten Modellen (Preis je Mio Tokens aus der QuiteQue-Modellliste); gratis Modelle zählen 0 $ – dort gilt die Token-Grenze.
Nur owl-Modelle laufen über den Proxy; für Claude-Abo-Modelle gibt es diese Grenze nicht."""
import json
import os

WARN = 0.8


class Budget:
    def __init__(self, tokens=0, usd=0.0, preis_ein=0.0, preis_aus=0.0, datei=""):
        self.limit_tokens = int(tokens or 0)
        self.limit_usd = float(usd or 0.0)
        self.preis_ein, self.preis_aus = float(preis_ein or 0), float(preis_aus or 0)
        self.datei = datei
        self.tokens, self.usd, self.gewarnt = 0, 0.0, False
        self._laden()

    @classmethod
    def aus_umgebung(cls, env=None):
        e = os.environ if env is None else env
        try:
            t, u = int(float(e.get("OWL_BUDGET_TOKENS") or 0)), float(e.get("OWL_BUDGET_USD") or 0)
        except ValueError:
            return None
        if t <= 0 and u <= 0:
            return None
        return cls(t, u, e.get("OWL_PRICE_IN") or 0, e.get("OWL_PRICE_OUT") or 0, e.get("OWL_BUDGET_FILE") or "")

    def _laden(self):
        try:
            with open(self.datei, encoding="utf-8") as f:
                d = json.load(f)
            self.tokens, self.usd, self.gewarnt = int(d.get("tokens", 0)), float(d.get("usd", 0)), bool(d.get("gewarnt"))
        except (OSError, ValueError, TypeError):
            pass

    def _speichern(self):
        if not self.datei:
            return
        try:
            os.makedirs(os.path.dirname(self.datei), exist_ok=True)
            tmp = self.datei + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(self.stand_dict(), f)
            os.replace(tmp, self.datei)
        except OSError:
            pass

    def zaehlen(self, eingabe, ausgabe):
        eingabe, ausgabe = int(eingabe or 0), int(ausgabe or 0)
        self.tokens += eingabe + ausgabe
        self.usd += eingabe * self.preis_ein / 1e6 + ausgabe * self.preis_aus / 1e6
        self._speichern()

    def anteil(self):
        a = []
        if self.limit_tokens > 0:
            a.append(self.tokens / self.limit_tokens)
        if self.limit_usd > 0:
            a.append(self.usd / self.limit_usd)
        return max(a) if a else 0.0

    def zustand(self):
        a = self.anteil()
        return "erschoepft" if a >= 1 else ("warnung" if a >= WARN else "ok")

    def warnung_faellig(self):
        """True genau einmal, sobald 80 % erreicht sind (und noch nichts erschöpft ist)."""
        if self.zustand() == "warnung" and not self.gewarnt:
            self.gewarnt = True
            self._speichern()
            return True
        return False

    def stand_dict(self):
        return {"tokens": self.tokens, "usd": round(self.usd, 6), "limit_tokens": self.limit_tokens, "limit_usd": self.limit_usd,
                "anteil": round(self.anteil(), 4), "zustand": self.zustand(), "gewarnt": self.gewarnt}

    def text(self):
        t = []
        if self.limit_tokens > 0:
            t.append("%d von %d Tokens" % (self.tokens, self.limit_tokens))
        if self.limit_usd > 0:
            t.append("%.4f von %.4f $" % (self.usd, self.limit_usd))
        return ", ".join(t)
