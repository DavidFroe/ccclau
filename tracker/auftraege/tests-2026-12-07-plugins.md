# Auftrag an tests — Randfälle Plugins und spawn-MCP (2026-12-07)

Erst `subagenten/subagent_tests.md`, `plugins.py`, `plugins/*/plugin.json`, `clau_spawn_mcp.py`, `tests/test_plugins.py`, `tests/test_spawn_mcp.py` lesen.

## Fälle (neue Datei `tests/test_randfaelle.py`, ohne Netz, Wegwerf-Ordner)
1. plugins.py: kaputtes plugin.json (ungültiges JSON, fehlende Felder, `mcp` zeigt auf nicht vorhandene Datei, Name ≠ Ordnername, Pfad-Trick `../..` im Namen von `server`) → kein Absturz, leere Ausgabe oder klare Meldung, nie Ausführung außerhalb des Plugin-Ordners (Ausnahme: das dokumentierte `../../brain_mcp.py`).
2. plugins `server` mit Schalter aus/an, doppelt gesetzten Schlüsseln, Werten mit Leerzeichen/Anführungszeichen.
3. spawn-MCP `agenten_liste`: leere Ordner, Datei ohne Titel, Frontmatter kaputt, sehr große Datei, Nicht-UTF-8 → kein Absturz; `art`-Feld immer gesetzt.
4. spawn-MCP Starten (nur Argumentbau, nichts wirklich starten): Agentenname mit `;`, `$()`, Leerzeichen, `../` → abgelehnt oder sicher gequotet.

## Regeln
Nicht committen. Fehler im Quellcode NICHT beheben, mit Datei:Zeile in `tracker/berichte/randfaelle-2026-12-07.md` melden. Keine echten IPs/Tokens. Alle `tests/test_*.py` bleiben grün. Fortschritt mit `clau --fortschritt set` melden.
