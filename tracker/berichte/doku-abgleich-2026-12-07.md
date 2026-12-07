# Doku-Abgleich 2026-12-07

## Geändert

- `README.md` — Abschnitt „Second Brain (Überblick)" neu eingefügt (Modultabelle ingang/compile/index/suche/lint, Plugin-Schalter, `wissen_suchen`, `<untrusted_data>`-Hüllung, `CLAU_BRAIN_TIMEOUT`).
- `README.md` — MCP-Server-Tabelle: brain-Plugin ergänzt (`CLAU_BRAIN`, `brain_mcp.py`, `wissen_suchen`).
- `README.md` — Personas-Abschnitt: `front_instanz.py`-Befehle (anlegen/liste/starten/stoppen/token) dokumentiert; Name-Regel `[a-z0-9_-]` 1–40 Zeichen ergänzt; Hinweis, dass die QuiteQue-Adresse aus `OWL_BASE_URL`/`clau.conf` kommt, nie hartkodiert.
- `README.md` — spawn-Katalog `agenten_liste`: alle drei `art`-Werte (subagent, persona, vorlage) korrekt aufgeführt.

Netto: 37 Zeilen eingefügt, 4 gelöscht.

## Nicht geändert (schon korrekt)

- „Installation auf älteren CPUs (ohne SSE4.2)" existierte bereits (README ca. Zeile 148). Kein neuer Abschnitt nötig.
- `QUITEQUE_HINT.md`, `personas/README.md`, `LIZENZEN.md`: keine Abweichungen gefunden.

## Unerledigt / unklar

- `mcp_bruecke.py` wird im README erwähnt, existiert aber nicht im Repo. Vermutlich historischer Verweis; im Bericht nur als Fund notiert, im README nicht entfernt (Auftrag: nur Markdown ergänzen, keine Spekulation).
- `test_spawn.py` und `test_spawn_mcp.py` rufen `sys.exit()` auf Modulebene; `unittest discover` meldet daher Import-Fehler, die Tests selbst sind grün. Vorbestehend, kein Markdown-Problem.

## Sicherheitsprüfung

- Keine privaten IPs, Tokens oder festen Pfade in den Änderungen. Beispiel-IP 203.0.113.7 und `$HOME`-Notation eingehalten.
