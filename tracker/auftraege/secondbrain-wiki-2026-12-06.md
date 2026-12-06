# Auftrag an secondbrain — Einordnung mit RAG (2026-12-06)

Erst `subagenten/subagent_secondbrain.md` lesen (Abschnitt „Baustein 2b“), dann diesen Auftrag. Plan: `DEVPLAN.md`. Die Bausteine 1 und 2 liegen schon auf `main` (`brain/`, 9 Tests).

## T-027 (Wunsch): Wiki nicht chaotisch machen — vorhandene Seiten über Embeddings finden
David: Der Compiler soll das RAG (Embeddings) verwenden, um ähnliche Wiki-Seiten zu finden, bevor er einordnet, damit das Wiki nicht chaotisch wird.
Ziel-Ablauf: neue Notiz → ähnlichste Seiten (Embeddings, `bge-m3` über QuiteQue) → Modell wählt `ergaenzen` (bestehende Seite) oder `neu` → Code prüft die Wahl → Seite schreiben, Quelle + Paperless-Link eintragen.

### Erwartet
1. `brain/index.py` mit Backend `lokal` (SQLite) und `qdrant`, `aehnlich()`, `neu_aufbauen()`.
2. `brain/compile.py`: Treffer in die Modellfrage, Pflichtfeld `aktion`, Prüfung und Umlenkung bei Dubletten, feste Struktur mit `eingang`.
3. `brain.ingang`: `paperless_id`/`paperless_url`; Quellenliste mit Link.
4. `brain.lint` (nur berichten).
5. Tests nach Liste in der Anweisung; vorhandene Tests grün.
