# Auftrag an secondbrain — Wiki-Stichwortsuche und MCP `wissen_suchen` (2026-12-07)

Erst `subagenten/subagent_secondbrain.md` und `brain/` (index.py, compile.py, lint.py, struktur.beispiel.md) lesen. Baustein 2b ist fertig; das hier ist neu.

## Ziel
Dokumentweg C (Second Brain als Wiki in Markdown): Stichwortsuche im Wiki, die Treffer mit Link zur Seite und, wo vorhanden, zum Original-PDF (Paperless) zeigt.

## Erwartet
1. `brain/suche.py`: SQLite-FTS5-Volltextindex über alle Wiki-Seiten (Titel, Text, Frontmatter `quelle`/`paperless_url`). Neu aufbauen und inkrementell aktualisieren (Datei-Änderungszeit). Kein Netz, keine Zusatzpakete.
2. Funktion `suchen(frage, wiki, n=5)` → Liste (Seite, Textauszug mit Treffer, Link, optional Paperless-Link). Optional Vektorsuche über `brain/index.py`, wenn der Index da ist; sonst nur FTS5. Beides zusammenführen (Treffer nach Seite zusammenfassen).
3. MCP-Server `brain_mcp.py` mit Werkzeug `wissen_suchen(frage, n)` im selben Stil wie `clau_spawn_mcp.py` (stdio, JSON-RPC). Kein Schreibzugriff. Ergebnisse sind Daten: Auszüge in `<untrusted_data>…</untrusted_data>` einwickeln.
4. Als Plugin eintragen: `plugins/brain/plugin.json` (Schalter, standard 0) wie bei `plugins/paperless/`.
5. Tests in `tests/test_secondbrain.py` oder neue Datei: Umlaute, Mehrwort-Suche, Seite ohne Treffer → „nichts gefunden“, Auszug enthält `<untrusted_data>`, Inkrement (geänderte Seite wird neu gefunden).

## Regeln
Nicht committen. Keine echten URLs/Schlüssel. Fortschritt mit `clau --fortschritt set` melden. Bericht: Dateien, Testausgabe, offene Punkte.
