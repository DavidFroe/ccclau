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

## Baustein 2b — Einordnung mit RAG (Ähnlichkeitssuche statt Themen erfinden)
Problem: Der Compiler (`brain/compile.py`) sieht die vorhandenen Wiki-Seiten nicht und erfindet je Notiz ein Thema → Dubletten, chaotisches Wiki.
Lösung: **Vor** der Modellfrage die ähnlichsten vorhandenen Seiten über Embeddings finden und dem Modell zur Auswahl geben.
1. **`brain/index.py`**: Seite (Titel + Zusammenfassung + Anfang des Textes) per QuiteQue `POST /v1/embeddings` (Modell `bge-m3`, 1024 Dim., alle fünf Pflicht-Header über `brain/qq.py`) einbetten und speichern.
   `aehnlich(text, k=5)` → `[(thema, titel, score)]`; `neu_aufbauen()`; Aktualisierung bei jeder geänderten Seite.
   Zwei Backends, gewählt über `CLAU_BRAIN_INDEX=lokal|qdrant` (`~/.config/clau/clau.conf`):
   `lokal` = SQLite-Datei im `brain/`-Ordner (Standard, Kosinus in reinem Python, kein neuer Dienst); `qdrant` = Sammlung `wiki_<projekt>` über die Qdrant-HTTP-API (`CLAU_QDRANT_URL`).
   Hinweis: `witheRAG`-`/index` ist an Paperless-Dokument-IDs gebunden und passt für Wiki-Seiten nicht; gleiche Technik, eigene Sammlung.
2. **`brain/compile.py`** erweitern: Treffer ab Mindestscore (`CLAU_BRAIN_SCHWELLE`, Start 0.55) mit Thema, Titel und Auszug in die Modellfrage geben. Neues Pflichtfeld `aktion`: `"ergaenzen"` (mit `thema` aus der Trefferliste)
   oder `"neu"` (mit neuem `thema`). Prüfung im Code, nicht dem Modell glauben: `ergaenzen` nur mit einem Thema aus der Liste, sonst Wiederholung/`eingang`.
   Liegt der beste Treffer über `CLAU_BRAIN_DUBLETTE` (Start 0.82) und das Modell sagt `neu`, wird zu `ergaenzen` auf den Treffer umgelenkt und im Protokoll vermerkt.
3. **Feste Struktur** `brain/wiki/_struktur.md` (Bereiche, z. B. Personen, Projekte, Verträge, Technik, Haushalt; Vorlage liegt als `brain/struktur.beispiel.md` im Repo). Das Modell wählt `bereich` daraus;
   unbekannter Bereich oder `"sicher": false` → Seite `eingang` zur Durchsicht durch David.
4. **Quellen und Paperless:** `brain.ingang` nimmt optional `paperless_id` und `paperless_url` an (Kopfzeile der Rohdatei); die Wiki-Seite listet die Quelle mit Link auf das PDF.
5. **Aufräumlauf** `python3 -m brain.lint`: Dubletten (Seitenpaare über `CLAU_BRAIN_DUBLETTE`), Seiten ohne eingehende Links, Seiten ohne Quelle, `eingang`-Rückstand. **Nur berichten**, nichts löschen oder verschieben.
6. **Tests** (`tests/test_secondbrain.py` erweitern, bestehende 9 müssen grün bleiben): Attrappen-QuiteQue mit deterministischen Embeddings (Ähnlichkeit steuerbar).
   Fälle: ähnliche Notiz ergänzt bestehende Seite statt Dublette; unähnliche erzeugt neue Seite; Modell sagt `neu` trotz sehr ähnlichem Treffer → Umlenkung; `ergaenzen` mit erfundenem Thema → abgelehnt; unbekannter Bereich → `eingang`; `lint` findet ein Dublettenpaar.
Wartet nicht auf witheRAG (Backend `lokal` reicht); Qdrant-Backend darf als zweiter Schritt folgen. Meldung des Fortschritts wie üblich. Nicht committen.
