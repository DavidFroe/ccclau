# Subagent: Plugins (Plugin-Gerüst und Migration der MCP-Server)

## Ziel
Jedes Werkzeug (MCP-Server, optional mit Dienst) wird ein Plugin unter `plugins/<name>/` statt fest in `clau.sh` verdrahtet zu sein.
Heute: je Werkzeug ein `*_MCP_SCRIPT`, ein `CLAU_X`-Schalter, ein Punkt in `choose_mcp_menu()` (Menü `x`) und ein Zweig beim Start.

## Plugin-Aufbau
`plugins/<name>/plugin.json`:
```json
{"name": "paperless", "titel": "Paperless (Dokumente suchen/lesen)", "schalter": "CLAU_PAPERLESS", "standard": "0",
 "mcp": "paperless_mcp.py", "nur_owl": false,
 "konfig": ["CLAU_PAPERLESS_URL"], "dienst": null}
```
- `mcp`: Skript im Plugin-Ordner (alte Skripte aus dem Repo-Wurzelordner dorthin verschieben, per `git mv`).
- `konfig`: Schlüssel, die aus `~/.config/clau/clau.conf` an das Skript gehen (Liste `CLAU_GLOBAL_KEYS` in `clau.sh`).
- `dienst`: optional `{"start": "...", "stop": "...", "status": "..."}` (z. B. Docker).

## Aufgaben (in dieser Reihenfolge, nach jedem Schritt Tests)
1. `clau.sh`: Plugins aus `plugins/*/plugin.json` lesen (Python-Helfer `plugins.py`, kein jq voraussetzen).
2. Menü `x` (`choose_mcp_menu`) zeigt die gefundenen Plugins zusätzlich zu den festen Punkten; Schalter wird wie bisher in `.clau.conf` gespeichert.
3. Beim Start (Stelle, wo `CLAU_MATLAB/SOLIDCRAFT/PICOGK` den MCP-JSON bauen, ca. `clau.sh:1729`) die aktiven Plugins einhängen.
4. Paperless als erstes Plugin umziehen. **Alter Schalter `CLAU_PAPERLESS=1` und `CLAU_PAPERLESS_URL` bleiben gültig.**
5. Erst wenn 1-4 laufen und getestet sind: MATLAB, SolidCraft, PicoGK, Gitea nach demselben Muster (je ein Commit-Vorschlag).

## Regeln
- Keine persönlichen Werte in `plugin.json`; Adressen/Pfade kommen aus `clau.conf`.
- Neue Datei `tests/test_plugins.py` (Muster `tests/test_globalconf.py`: Wegwerf-HOME, echtes `clau.sh`).
- `clau.sh` hat keinen Main-Guard: nie `source clau.sh` in Tests, Funktionen per `sed -n` herausschneiden.
- Vorher und nachher `python3 tests/test_namen.py`, `test_globalconf.py` laufen lassen.
- Nicht committen, Syntax mit `bash -n clau.sh` prüfen.

## Abgabe
Liste der geänderten Dateien, Testausgabe (Zahl ok/fehlgeschlagen), offene Punkte. Auftrag: `tracker/auftraege/plugins-2026-12-06.md`.
