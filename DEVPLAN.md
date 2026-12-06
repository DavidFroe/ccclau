# Entwicklungsplan (DEVPLAN)

Stand 2026-12-06. Aufträge schreibt die Hauptsitzung (Claude), die Fleißarbeit machen lokale Modelle über Subagenten
(`subagenten/subagent_*.md`, Aufträge in `tracker/auftraege/`). Subagenten committen nicht, die Hauptsitzung prüft und committet.
Status je Paket steht in `tracker/TRACKER.md`.

## Ziel

ccclau bekommt ein Plugin-System für Werkzeuge (MCP-Server und Dienste) und darauf aufbauend ein **Second Brain**:
alle Informationen → Wiki (Markdown in Gitea) → mit witheRAG zu einem RAG-Index verdichtet (Embeddings über QuiteQue) →
abrufbar aus ccclau und Open WebUI. Dazu ein Portal (nginx) mit Gitea, Second Brain und Open WebUI.

```
Eingang (Notizen, Dateien, Chats)         Paperless (Scans)
        |                                        |
        v                                        v
  Second Brain: roh -> Wiki (Markdown, Gitea)  --/ingest-->  ClawRAG (FastAPI) --> Qdrant
                                                                 ^
        ccclau (brain_mcp.py) · Open WebUI (Tool)  ----/query----+
                       Portal (nginx): Gitea · Second Brain · Open WebUI
```

Embeddings: `bge-m3` (1024 Dim.) über QuiteQue `/v1/embeddings` (getestet, steht nicht in `/v1/models`).

## Bereits erledigt (Welle 0)

- Globale Konfiguration `~/.config/clau/clau.conf` neben `.clau.conf` je Ordner, Migration, Abfrage der QuiteQue-Adresse
- Modell 141 (Sabi) im Menü, 5/6/7/a aus der Schnellwahl
- Proxy: „rechnet“ bleibt nach Abbruch durch den Client nicht mehr stehen
- Windows: `install.cmd`, README-Einzeiler (noch nicht auf echtem Rechner bestätigt)
- Historie von `ccclau` bereinigt (nur noch Gmail-/noreply-Adresse, keine internen IPs)

## Pakete

| ID | Paket | Agent | Wellen | hängt ab von |
|---|---|---|---|---|
| T-016 | Plugin-Gerüst + Migration der MCP-Server (Paperless zuerst) | `plugins` | 1 | – |
| T-023 | Repo-Hygiene: Geheimnisse/IPs/Adressen in allen eigenen Repos | `datenschutz` | 1 | – |
| T-024 | `clau --spawn` + MCP: Subagenten in tmux angemeldet starten | `spawn` | 1 | – |
| T-025 | `clau --overlord`: mehrere Rechner per SSH verwalten | `overlord` | 2 | T-024 |
| T-026 | nanobot als Frontend-Kern prüfen (Gedächtnis + Telegram, QuiteQue) | `nanobot` | 1 | Telegram-Token von David |
| T-027 | Second Brain: Einordnung mit Embeddings (Dubletten vermeiden), Struktur, Lint | `secondbrain` | 2 | – (Backend `lokal`) |
| T-022 | Windows-Installation prüfen und nachziehen | `windows` | 1 | Zugang zu einem Windows-Rechner |
| T-017 | witheRAG/ClawRAG an QuiteQue anpassen und betreiben | `witherag` | 2 | Entscheidung 1 |
| T-018 | Second Brain: Wiki-Compiler, Ingest, `brain_mcp.py` | `secondbrain` | 2 | T-017 (API), T-016 (Plugin) |
| T-019 | KiCad-Plugin | `kicad` | 2 | T-016, Entscheidung 2 |
| T-020 | Open WebUI wie auf dem Propeller | `webui` | 3 | Konfiguration vom Propeller |
| T-021 | Portal: nginx-Eintrag, Startseite, Anmeldung | `portal` | 3 | T-020, Entscheidung 3 |

Welle 1 und die ersten Schritte von Welle 2 laufen parallel. Danach die Plugins der Reihe nach nachziehen
(MATLAB, SolidCraft, PicoGK, Gitea), je ein eigener Auftrag, sobald das Gerüst steht.

## Offene Entscheidungen (David)

1. **Wo laufen Paperless, ClawRAG, Qdrant heute?** Vorgabe: vorhandene Instanzen weiterverwenden, nichts neu installieren.
2. **KiCad:** Schaltpläne/Platinen lesen und ändern über `kicad-cli` + Python? Auf welchem Rechner läuft KiCad?
3. **Portal:** nur intern/VPN oder öffentlich? Vorgabe bis zur Antwort: nur intern/VPN, kein öffentlicher Zugang.
4. **Brain.2** (Subhadipjana95/Brain.2): Vorgabe: nur als Vorlage für die Oberfläche, Second Brain wird ein schlankes eigenes Modul
   (Brain.2 hängt an Pinecone, Groq, Hugging Face, Cloudinary, MongoDB; ein Wiki gibt es dort nicht).

5. **Frontend-Bots** (Admin- und User-Frontend, Personas): Kern ist `HKUDS/nanobot` (MIT) als Original-Submodul `vendor/nanobot`, kein Fork.
   Der Bot chattet mit eigenem Gedächtnis (`SOUL.md`/`USER.md`/`MEMORY.md`) und ohne eigene Werkzeuge; Aufgaben gibt er über ein einziges Werkzeug an eine
   Claude-Code-Sitzung (`clau --spawn`) mit festgelegten MCPs (`role.md`). Erst Machbarkeit (T-026), dann `clau --front new|chat`.

## Regeln für alle Pakete

- Persönliche Daten (Adressen, Pfade, Zugänge) stehen nie im Repo, nur in `~/.config/clau/clau.conf` bzw. `.example`-Dateien.
- Alte Schalter (`CLAU_MATLAB=1` usw.) müssen weiter funktionieren, bestehende `.clau.conf` dürfen nicht brechen.
- Jede Änderung mit Test (Muster: `tests/test_*.py`, Wegwerf-HOME). Vor der Abgabe alle Tests laufen lassen.
- Lokale Worker bekommen kleine, einzeln prüfbare Schritte; Unklares wird gemeldet, nicht geraten.
