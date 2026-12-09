# Sitzungsdienst (Plugin-Sitzungen für den nanobot)

`clau_sitzungen.py` ist ein lokaler Dienst (nur `127.0.0.1`), der im Hintergrund
Claude-Code-Sitzungen in Plugin-Ordnern führt und sie für den nanobot (Telegram)
steuerbar macht: Aufträge geben, Ausgabe lesen, Rückfragen weiterreichen,
pausieren/fortsetzen/beenden, Kontext neu aufsetzen. Der nanobot spricht den Dienst
über die HTTP-API an; die Werkzeuge dazu liefert `sitzungen_mcp.py` (im Frontend
immer aktiv). Rückfragen an den Nutzer laufen über `sitzung_erlaubnis_mcp.py`, das
Claude Code als `--permission-prompt-tool` eingebunden ist.

## Ablauf-Bild

```
Nutzer (Telegram)
   │  Auftrag / Datei / Antwort
   ▼
nanobot (Frontend, Persona) ── MCP-Werkzeuge ──► HTTP-API 127.0.0.1:17777
                                                    │
                                                    ▼
                                       clau_sitzungen.py (Dienst)
                                       ┌──────────────────────────────┐
                                       │  je Sitzung:                 │
                                       │  • Claude-Code-Prozess       │
                                       │    (stream-json, owl-Proxy)  │
                                       │  • Arbeitsordner + Git-Repo  │
                                       │  • Gitea-Repo (best-effort)  │
                                       │  • Zustand-JSON (600)        │
                                       └──────────────────────────────┘
```

- **Ein Plugin pro Sitzung.** Der Bot entscheidet, wann eine neue Sitzung sinnvoll
  ist (neues Thema oder anderes Plugin) und pausiert vorher die alte, informiert
  den Nutzer kurz.
- **Parallelität** über `CLAU_SITZUNGEN_MAX` (Standard **1**). Bei vollem Kontingent
  Fehler „erst Sitzung X pausieren/beenden“ — der Bot entscheidet und fragt ggf. den
  Nutzer.
- **Pausieren** beendet den Prozess, behält aber die `claude_session_id`;
  **Fortsetzen** startet mit `--resume` dieselbe Sitzung.
- **Kontext-Rücksetzung:** (a) neues Thema → neue Sitzung (Bot entscheidet);
  (b) `kontext_tokens` über `CLAU_SITZUNG_KONTEXT_MAX` (Standard 70 % des
  Modell-Kontexts) → Hinweis „Kontext fast voll: zusammenfassen und neu starten?“;
  `sitzung_neu_aufsetzen` startet frische Claude-Sitzung mit kurzer Zusammenfassung
  der alten als erste Nachricht; (c) Leerlauf > `CLAU_SITZUNG_LEERLAUF`
  (Standard 2 h) → automatisch pausieren (Speicher sparen).

## Werkzeuge (nanobot, `sitzungen_mcp.py`)

- `sitzungen_liste` — alle Sitzungen (id, Plugin, Titel, Zustand, Modell, Kontext).
- `sitzung_starten {plugin, titel, modell?, effort?}` — neue Sitzung; bei vollem
  Kontingent Fehler.
- `sitzung_senden {id, text, warten_s=120}` — Auftrag senden; wartet bis Antwort
  fertig, Frage offen oder Zeitlimit (dann „läuft noch“).
- `sitzung_ausgabe {id, art: letzte|nutzer|zusammenfassung|verlauf, n}` — Ausgabe lesen.
- `sitzung_frage {id}` — offene Rückfrage mit Optionen; `sitzung_antworten {id, antwort}`.
- `sitzung_pausieren` / `sitzung_fortsetzen` / `sitzung_beenden`.
- `sitzung_einstellen {id, modell?, effort?}` — wirkt beim nächsten Zug (Neustart mit `--resume`).
- `sitzung_neu_aufsetzen {id}` — frische Claude-Sitzung mit Zusammenfassung.
- `sitzung_repo {id}` — Gitea-Repo (URL, letzte Commits, PLAN.md, offene Tickets).
- `sitzung_repo_datei {id, pfad}` — Datei im Arbeitsordner lesen (nur im Ordner,
  max. 64 KB, als `<untrusted_data>` markiert).
- `sitzung_repo_loeschen {id, bestaetigt}` — löscht **nur** das Gitea-Repo (+ Fork),
  **niemals** den lokalen Arbeitsordner; ohne `bestaetigt` nur Vorschau.
- `sitzung_verlauf {id, n}` / `sitzung_unterschied {id, punkt}` /
  `sitzung_zuruecksetzen {id, punkt, bestaetigt}` — Sicherungspunkte; Zurücksetzen
  per **neuem Commit** (rückgängig machbar, nie `reset --hard`).
- `sitzung_datei_ablegen {id, quelle, unterordner, name?}` — Datei nur aus dem
  Bot-media-Ordner in den Arbeitsordner (kein `..`, keine Symlinks, nie
  überschreiben, Commit „Eingang: <name>“).
- `sitzung_ordner {id}` — Ordnerstruktur + Dateien des Arbeitsordners.
- `repos_liste {thema?}` / `repos_suchen {text}` / `repo_datei` / `repo_baum` /
  `repo_klonen` — Lesezugriff auf alle lokalen Gitea-Repos; `repo_klonen` legt
  schreibgeschützt unter `<arbeitsordner>/referenz/<repo>` ab.

## Einstellungen

| Schlüssel | Standard | Bedeutung |
|---|---|---|
| `CLAU_SITZUNGEN_PORT` | `17777` | HTTP-Port (nur 127.0.0.1) |
| `CLAU_SITZUNGEN_API` | `http://127.0.0.1:<port>` | Adresse für MCP/Tests |
| `CLAU_SITZUNGEN_DIR` | `~/.local/share/clau/sitzungen` | Zustände, Verläufe, Arbeitsordner |
| `CLAU_SITZUNGEN_MAX` | `1` | max. parallele Sitzungen (sonst Einstellung Subagenten → parallel, `clau` → Rollen; der Bot zählt nicht mit) |
| `CLAU_SITZUNG_DEBUG` | `3` | Meldestufe (sonst Subagenten → debug) |
| `CLAU_SITZUNG_STATUS_MIN` | `20` | Statusmeldung alle N Minuten (sonst Bot → statusmeldung; 0 = aus) |
| `CLAU_SITZUNG_LEERLAUF` | `7200` | Sekunden bis Auto-Pause (2 h) |
| `CLAU_SITZUNG_KONTEXT_MAX` | 70 % Modell-Kontext | Schwelle für „Kontext fast voll“ |
| `CLAU_SITZUNG_MEDIA_DIR` | `~/.local/share/clau/nanobot/media` | einzige Quelle für `datei_ablegen` |
| `CLAU_SITZUNG_DATEI_MAX_MB` | `50` | max. Größe einer abgelegten Datei |
| `CLAU_<NAME>_RECHTE` | `weit` | `weit` (acceptEdits + Tools) oder `manuell` |

## Dienst persistent

`clau --sitzungen-dienst install|status|stop` legt eine systemd-**Benutzerdienst**
Unit `clau-sitzungen.service` an (WorkingDirectory = Repo, Start =
`python3 clau_sitzungen.py dienst`, `Restart=on-failure`). `clau --sitzungen` listet
die Plugin-Sitzungen separat; sie erscheinen auch in der allgemeinen Sitzungsliste
mit Kennzeichen `[<plugin>]`.

## Sicherheit

- **Wer den Telegram-Bot bedient, bedient den Rechner.** Die Sitzungen führen
  Claude Code mit Schreibrechten in Plugin-Ordnern. Deshalb muss im Frontend
  `channels.telegram.allowFrom` **zwingend** auf die erlaubten Telegram-IDs gesetzt
  sein (Standard ist leer = niemand). Ohne `allowFrom` nicht betreiben.
- **Lokal nur:** Die API bindet ausschließlich an `127.0.0.1`.
- **Dateien 600:** Zustands-JSON und Verlauf-JSONL werden atomar mit Modus 600
  geschrieben; keine Tokens/Secrets in Ausgaben ( owl-Proxy-Key ist ein Dummy).
- **Git-Hoheit beim Dienst:** Claude Code committet seine Arbeit; der Dienst legt vor
  und nach jedem Auftrag einen Sicherungspunkt an und führt Zurücksetzen per neuem
  Commit aus — nie `reset --hard`, nie History-Umschreiben, nichts geht verloren.
- **Kein externes Push:** Weder Bot noch Agent pushen automatisch nach außen; nur
  lokales Gitea. Externes Spiegeln nur auf ausdrücklichen Nutzerbefehl.
- **Dateiablage:** nur aus dem Bot-media-Ordner (realpath-Prüfung, keine Symlinks,
  kein `..`, max. Größe), nie überschreiben.

## Kontextfenster der Modelle

Das Fenster kommt wie in `clau.sh` aus `backends.py ctx <id>` bzw. der Modellliste (`~/.cache/clau/owl_models.json`).
Ist es größer als 200k (z. B. Qwen4 Max, 1 M), bekommt Claude Code das Platzhalter-Modell mit `[1m]` und die
Compact-Grenze `CLAUDE_CODE_AUTO_COMPACT_WINDOW` (80 % des Fensters, `CLAU_AUTO_COMPACT_PCT`, + 33k Reserve; Untergrenze
100k). Ohne bekanntes Fenster gilt Claude Codes Standard (200k). Eine bereits laufende Sitzung behält ihre alte Grenze
bis zum nächsten Start.

## Meldungen an den Nutzer (proaktiv)

Der Sitzungsdienst liest die Ausgabe des Harness (stream-json) und schickt sie selbst per Telegram an die erlaubten
Chats der Bots (`sitzung_melder.py`, im Namen des Bots, ohne Umweg über dessen Modell). Meldungen werden ein paar Sekunden
gesammelt und als eine Nachricht gesendet. Vor jeder Meldung steht die Fachrolle, z. B. „Schaltungsentwickler konstruiert:“
(Rolle = zuletzt gestartetes Preset, Wortlaut aus `rollen[].titel` und `rollen[].taetigkeit` im plugin.json; ohne Rolle „arbeitet“).

Meldestufe (`clau` → Rollen → Subagenten: debug; jede Stufe enthält die höheren):

| Stufe | Inhalt |
|---|---|
| 0 | alles aus dem Harness: Denken, Text, Werkzeugaufrufe, Ergebnisse |
| 1 | jede Zwischenmeldung (Text) bei jedem Denkschritt |
| 2 | jeder erledigte Punkt (abgehakt in `PLAN.md` des Projekts) |
| 3 | nur der Endbericht (Standard) |

Immer, unabhängig von der Stufe: Rückfragen (❓), unerwartetes Anhalten (⚠️) und die **Statusmeldung** („ich bin seit … an …,
bin noch dran“) – solange eine Sitzung arbeitet und seit N Minuten (Bot → statusmeldung, Standard 20, 0 = aus) nichts gemeldet wurde.
Gleichzeitige Sitzungen: Subagenten → parallel (Standard 1; der Bot zählt nicht mit; wirkt nach Neustart des Dienstes).

