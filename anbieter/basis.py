"""Grundvertrag für alle Anbieter.

Ein Anbieter ist eine Quelle für Modell-Antworten (Text, später Medien).
Das Gateway (clau_gateway.py) spricht nur mit diesem Vertrag, nicht mit
konkreten APIs — dadurch passen Phase 2 (Medien) und 3–4 (weitere Anbieter)
ohne Umbau drauf.

Methoden:
    modelle()            -> list[dict]  (id, name, ctx)
    chat(payload, stream) -> dict  (stream=False)
                            Iterator von Bytes = SSE-Zeilen (stream=True, unverändert)
    gesundheit()         -> dict      (status, detail, ...)
    medien(endpunkt, body, content_type) -> NotImplemented (Phase 2)
"""

# Mögliche Werte für art
ARTEN = ("api_key", "abo_oauth", "abo_cli", "lokal", "quiteque")

# Mögliche Fähigkeiten (Menge pro Anbieter)
FAEHIGKEITEN = ("text", "stream", "tools", "bild", "tts", "stt", "video", "embeddings", "rerank")


class Anbieter:
    """Abstrakte Basis. Konkrete Anbieter setzen id/name/art/faehigkeiten und
    implementieren modelle(), chat() und gesundheit()."""

    def __init__(self, id, name, art="api_key", faehigkeiten=("text", "stream")):
        if art not in ARTEN:
            raise ValueError(f"unbekannte art: {art!r} (erlaubt: {', '.join(ARTEN)})")
        self.id = str(id)
        self.name = name
        self.art = art
        # nur bekannte Fähigkeiten behalten, als Menge
        self.faehigkeiten = {f for f in faehigkeiten if f in FAEHIGKEITEN}

    # ── zu implementieren ────────────────────────────────────────────────
    def modelle(self):
        """Liste von {id, name, ctx}."""
        raise NotImplementedError

    def chat(self, payload, stream=False):
        """payload: OpenAI-Format (model, messages, ...).

        stream=False -> dict (OpenAI-Antwort)
        stream=True  -> Iterator von Bytes, je SSE-Zeile (inkl. \n), unverändert
        """
        raise NotImplementedError

    def gesundheit(self):
        """dict mit mindestens {status, detail}; status: ok | fehler | offline."""
        raise NotImplementedError

    # ── Phase 2 ──────────────────────────────────────────────────────────
    def medien(self, endpunkt, body, content_type):
        """Medien-Aufruf (Bild/Audio/Video/Embeddings). Kommt in Phase 2."""
        raise NotImplementedError

    def __repr__(self):
        return f"<Anbieter {self.id} {self.name} [{self.art}]>"
