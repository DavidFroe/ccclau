# Auftrag an uebersetzung — 2026-12-06

Erst `subagenten/subagent_uebersetzung.md` lesen.

`locales/de.json` und `en.json` haben 117 Schlüssel, alle anderen Sprachen (ar, es, fr, hi, it, ja, ko, nl, pl, pt, ru, tr, uk, zh) nur 115.
Finde die 2 fehlenden Schlüssel, übersetze sie in alle 14 Sprachen (Platzhalter wie %s und Formatierung unverändert lassen), führe die vorhandenen
Locale-Tests aus (`python3 tests/test_*.py`, soweit sie Locales prüfen) und melde Datei/Schlüssel. Nicht committen.
