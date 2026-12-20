"""QuiteQue als Anbieter.

QuiteQue ist OpenAI-kompatibel unter …/v1 und wird wie jeder andere
Anbieter behandelt — nur mit den üblichen clau-Headern (X-OwlTrail-User,
X-User, X-Agent-Tool, …) und den unveränderten, numerischen Modell-IDs
(z. B. 141, 222), damit alles Bestehende weiter passt.
"""
import json
import os
import time
import urllib.request

import clau_conf
import clau_header

from .openai_kompatibel import MODELL_PFAD, OpenAIKompatibel


class QuiteQue(OpenAIKompatibel):
    """QuiteQue-Instanz als ein Anbieter unter vielen."""

    def __init__(self, id="qq", name="QuiteQue", base_url=None, key="",
                 modelle=None, timeout=300, ctx=128000):
        if base_url is None:
            base_url = clau_conf.qq_url()
        # OWL_BASE_URL kommt in beiden Schreibweisen vor (mit und ohne /v1)
        base_url = base_url.rstrip("/")
        if not base_url.endswith("/v1"):
            base_url += "/v1"
        super().__init__(id, name, base_url, key=key, modelle=modelle,
                         timeout=timeout, ctx=ctx, art="quiteque",
                         faehigkeiten=("text", "stream", "tools",
                                       "bild", "tts", "stt", "embeddings", "video"))
        self._cache = None

    def _header(self):
        h = super()._header()
        # wie owl_proxy: Benutzer aus Umgebung/clau.conf, Standard "ccclau" (QuiteQue verlangt ihn)
        user = os.environ.get("OWL_PROXY_USER") or clau_conf.get("CLAU_QQ_USER", "", "CLAU_QQ_USER") or "ccclau"
        h["X-OwlTrail-User"] = clau_header.header_wert(user)
        h.update(clau_header.aktivitaets_header())
        return h

    def modelle(self):
        """Konfigurierte Einträge, sonst die Live-Liste (60 s zwischengespeichert).
        Numerische IDs (141, 222 …) funktionieren auch ohne Liste über den Fallback."""
        konf = super().modelle()
        if konf:
            return konf
        jetzt = time.time()
        if self._cache is None or jetzt - self._cache[0] > 60:
            self._cache = (jetzt, self.modelle_live())
        return self._cache[1]

    def modelle_roh(self, timeout=10):
        """Live-Liste mit allen Feldern von QuiteQue (Preis, Status, Kontext …); [] ohne Verbindung."""
        try:
            req = urllib.request.Request(self.base_url + MODELL_PFAD,
                                         headers=self._header(), method="GET")
            with urllib.request.urlopen(req, timeout=timeout) as r:
                data = json.loads(r.read().decode("utf-8"))
            return [m for m in (data.get("data") or []) if isinstance(m, dict) and m.get("id")]
        except Exception:
            return []

    def modelle_live(self):
        """Live-Liste von QuiteQue (für CLI/Diagnose, tolerant)."""
        return [{"id": str(m.get("id")), "name": m.get("name") or str(m.get("id")),
                 "ctx": int(m.get("context_window") or self.ctx)}
                for m in self.modelle_roh()]
