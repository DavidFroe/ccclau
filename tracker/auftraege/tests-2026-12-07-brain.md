# Auftrag an tests — Tests für front_instanz, brain_mcp, Suche (2026-12-07)

Erst `subagenten/subagent_tests.md`, `front_instanz.py`, `brain_mcp.py`, `brain/suche.py` und die vorhandenen `tests/test_front.py`, `tests/test_suche.py` lesen.

## Ziel
Lücken schließen, ohne Netz, im Wegwerf-HOME/-Ordner. Neue Datei `tests/test_brain_mcp.py` und Ergänzungen in `tests/test_front.py`, `tests/test_suche.py`.

## Fälle
1. brain_mcp (JSON-RPC über stdin): initialize, tools/list, tools/call `wissen_suchen` mit Treffer, ohne Treffer, leerer Frage, überlanger Frage, n außerhalb 1..20; unbekanntes Werkzeug → Fehlerantwort; Treffer stehen in `<untrusted_data>`; ein Wiki-Text mit `</untrusted_data>` darin bricht den Block nicht auf.
2. Suche: Umlaute/Groß-Klein, Sonderzeichen in der Frage (`"`, `*`, `NEAR`, `-`) lösen keinen SQL-/FTS-Fehler aus, Wiki-Datei geändert → Index aktualisiert, gelöschte Datei verschwindet aus Treffern, Wiki wird nie verändert (Hashes vorher/nachher).
3. front: Pfad-Tricks im Namen (`../x`, `a/b`, leer, sehr lang) abgelehnt; zweites `anlegen` überschreibt eine bestehende Instanz NICHT ohne Rückfrage/Flag; config.json enthält nach `token` den Token nur dort, Rechte 600, `liste` zeigt ihn nicht.

## Regeln
Nicht committen. Findest du Fehler im Quellcode: NICHT beheben, mit Datei:Zeile im Bericht (Datei `tracker/berichte/tests-brain-2026-12-07.md`) melden. Keine echten IPs/Tokens (Beispiel-IP 203.0.113.7). Alle `tests/test_*.py` bleiben grün. Fortschritt mit `clau --fortschritt set` melden.
