# Auftrag an secondbrain — Einordnung robuster machen (2026-12-07)

Erst `subagenten/subagent_secondbrain.md`, `brain/compile.py` (SYSTEM_RAG, `einordnen()`, Aufruf des Chat-Modells in `brain/qq.py`) und `tests/test_secondbrain.py` lesen.

## Befund aus dem Live-Lauf
- Das kleine lokale Chat-Modell hält sich nicht an die feste Bereichsliste und erfindet Bereiche („Finanzen“, „Gesundheit“, „persoenlich“). Der Code leitet das zwar korrekt nach `eingang` um, aber dadurch landet fast alles in der Durchsicht.
- Beim kalten Start eines Ein-Sitzungs-Modells dauert die erste Antwort länger als 180 s → `TimeoutError`.
- Schwellen (`CLAU_BRAIN_SCHWELLE` 0.55, `CLAU_BRAIN_DUBLETTE` 0.82) sind gut, nicht ändern.

## Erwartet
1. Unbekannter Bereich wird nicht gleich verworfen: erst auf den ähnlichsten bekannten Bereich abbilden (Normalisierung: klein, Umlaute, ohne Sonderzeichen; dann Teilstring/Alias-Tabelle aus `struktur.beispiel.md`-Bereichen; sonst bekannte Synonyme wie Finanzen→Geld/Vertraege je nach vorhandener Struktur). Gelingt das nicht: ein einziger Korrekturversuch beim Modell („Wähle aus genau dieser Liste: …“), dann erst `eingang`.
2. Aufruf-Timeout für das Chat-Modell über `CLAU_BRAIN_TIMEOUT` (Standard 300 s) und genau ein Wiederholungsversuch bei Zeitüberschreitung/5xx; danach klarer Fehler statt Absturz.
3. SYSTEM_RAG: Bereichsliste als geschlossene Auswahl mit zwei Beispielen formulieren (kurz, kleine Modelle), „keine anderen Werte“ ausdrücklich.
4. Tests in `tests/test_secondbrain.py` mit Attrappen (kein Netz): Alias-Abbildung, Korrekturversuch, Timeout+Wiederholung, bleibt unbekannt → `eingang`. Alle `tests/test_*.py` bleiben grün.

## Regeln
Nicht committen. Kein Netz im Test. Keine echten URLs/Tokens. Fortschritt mit `clau --fortschritt set` melden.
