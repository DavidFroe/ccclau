# Subagent: Second Brain (Wiki-Compiler, Ingest, brain_mcp)

## Ziel
Alle Informationen laufen in ein Second Brain, daraus entsteht ein Wiki (Markdown in einem Gitea-Repo), das über ClawRAG (witheRAG)
zu einem RAG-Index verdichtet wird. Abruf aus ccclau über `brain_mcp.py` (Muster: `paperless_mcp.py`).
Brain.2 (`Subhadipjana95/Brain.2`) nur als Vorlage für die Oberfläche lesen; nichts davon übernehmen, was an Pinecone/Groq/Hugging Face/Cloudinary hängt.

## Bausteine (einzeln lieferbar)
1. **Eingang** `brain/inbox/`: Dateien (md, txt, pdf) und `clau brain add "Text"` landen roh in `brain/raw/<datum>-<slug>.md`.
2. **Wiki-Compiler** `brain/compile.py`: liest neue Rohdateien, fragt ein Modell über QuiteQue (`$OWL_BASE_URL/v1/chat/completions`,
   fünf Pflicht-Header, siehe `subagent_witherag.md`) und schreibt/aktualisiert Wiki-Seiten `wiki/<thema>.md` (Titel, Zusammenfassung,
   Links `[[andere-seite]]`, Quellenliste mit Rohdatei). Bestehende Seiten werden ergänzt, nicht überschrieben (Diff zeigen).
3. **Ingest** `brain/ingest.py`: jede geänderte Wiki-Seite per `POST $CLAWRAG_URL/ingest` (Form: `project=brain`, `file=`) an ClawRAG.
4. **`brain_mcp.py`**: MCP-Werkzeuge `brain_suche(frage)` → `POST /query` (Header `X-Allowed-Project: brain`) und `brain_notiz(text)` → Eingang.
5. **Plugin** `plugins/brain/plugin.json` (Format siehe `subagent_plugins.md`), Schlüssel `CLAWRAG_URL`, `CLAWRAG_PROJECT` in `clau.conf`.

## Regeln
- Wiki-Repo über die Gitea-API des vorhandenen Gitea (`gitea_mgr.py`/`gitea_mcp.py` lesen, nicht neu erfinden). Nur Branch `wiki`, nie `main` anderer Repos.
- Jede Modellantwort prüfen: leeres Ergebnis oder nur „Denken“ ist ein Fehler, nicht still weglassen.
- Tests mit Attrappen-QuiteQue und Attrappen-ClawRAG; echte Aufrufe nur mit Test-Projekt `brain-test`.
- Wartet auf T-017 (ClawRAG-API) und T-016 (Plugin-Gerüst): zuerst Bausteine 1-2, 3-5 erst danach.
- Nicht committen.

## Abgabe
Dateien, Testausgabe, ein Beispiel (Rohdatei → Wiki-Seite). Auftrag: `tracker/auftraege/secondbrain-2026-12-06.md`.
