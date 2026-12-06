# Subagent: witheRAG (ClawRAG an QuiteQue anpassen)

## Ziel
Privates Repo `git@github.com:DavidFroe/witheRAG.git` (Paperless → ClawRAG → Qdrant) läuft gegen QuiteQue und ohne feste Benutzerpfade.
Lesen zuerst: `README.md`, `docs/ARCHITECTURE.md`, `clawrag/main.py` (`embed_texts`, `chat_complete`, `/ingest`, `/query`), `clawrag/config.py`.

## Befunde, die zu beheben sind
1. `_ai_headers()` in `main.py` sendet nur `X-OwlTrail-User`. QuiteQue verlangt für Chat vier Header:
   `X-OwlTrail-User`, `X-User`, `X-Agent-Tool`, `X-Request-Context` und `X-Project` (alle Pflicht, sonst 400). Embeddings gehen auch mit einem.
   Pro Aufruf passenden `X-Request-Context` setzen (`rewrite`, `classify`, `answer`, `embed`).
2. Feste Pfade `/home/<benutzer>/...`: `config.py` (`RAG_CONF_PATH`, `paperless_consume_dir`), `reconcile_rag.py:19`, `backfill_missing.py:19`,
   `docs/INSTALL.md`. Ersetzen durch Umgebungsvariable `CLAWRAG_CONF` bzw. Ordner der Datei selbst (`Path(__file__).parent`).
3. `docs/INSTALL.md`: Beispiel mit `admin:admin` durch Hinweis „eigenes Passwort setzen“ ersetzen.
4. Modell `bge-m3`, Dimension 1024: gegen QuiteQue `POST $CLAWRAG_AI_BASE_URL/embeddings` prüfen (`curl` mit den fünf Headern).

## Aufgaben
- Fix 1-3, je mit kleinem Test (Attrappen-Backend, das fehlende Header mit 400 ablehnt).
- Neuer Abschnitt `docs/QUITEQUE.md`: nötige Header, Modelle, Beispiel-`curl`.
- Prüfen, ob `POST /ingest` mit einer Markdown-Datei und `project=brain` Punkte in `paperless_brain` anlegt (Qdrant, Test-Collection, danach löschen).

## Regeln
- Repo ist privat; trotzdem keine echten Zugangsdaten, nur `*.example`.
- Arbeitskopie in `$TMPDIR`/Scratchpad, nicht in `/root/ccclau`. Nicht committen, nicht pushen.
- Laufende Dienste des Betreibers nicht anfassen; nur eigene Test-Collections.

## Abgabe
Patch (`git diff`) je Fix, Testausgabe, Ergebnis des `/ingest`-Versuchs. Auftrag: `tracker/auftraege/witherag-2026-12-06.md`.
