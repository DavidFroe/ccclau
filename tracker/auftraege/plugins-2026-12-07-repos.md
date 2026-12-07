# Auftrag an plugins — Plugins aus eigenen Git-Repos installieren (2026-12-07)

Erst `plugins/README.md` (Vertrag), `plugins.py`, die Stellen in `clau.sh`, die `plugins.py` aufrufen (`grep -n plugins.py clau.sh`), `tests/test_plugins.py`, `tests/test_randfaelle.py` lesen.

## Ziel
Plugins wie KiCad, MATLAB, SolidCraft, FreeCAD sollen in eigenen Repos leben und in clau einheitlich installiert werden. Eingebaute Plugins in `plugins/` bleiben wie sie sind.

## Erwartet
1. Zweiter Plugin-Ort pro Benutzer: `${CLAU_PLUGINS_USER:-$HOME/.local/share/clau/plugins}/<name>/`. `plugins.py` liest beide Orte (eingebaut zuerst; gleicher Name im Benutzerordner → Warnung auf stderr, eingebautes gewinnt). Pfadprüfung `_skript_erlaubt` gilt für beide.
2. Neue Befehle (in `plugins.py` umgesetzt, in `clau.sh` nur durchgereicht, kurze Hilfe in `--help`):
   - `clau --plugin-add <git-url oder Pfad> [name]`: `git clone --depth 1` in einen Wegwerf-Ordner, Vertrag prüfen (plugin.json gültig, `name` = `[a-z0-9_-]{1,40}`, `mcp` liegt im Plugin-Ordner, kein `../`, Schalter beginnt mit `CLAU_`), Lizenzdatei anzeigen falls vorhanden, Commit anzeigen, dann **nur nach Bestätigung j/N** (ohne Terminal nur mit `--yes`) in den Benutzerordner verschieben. Nichts aus dem Plugin wird bei der Installation ausgeführt.
   - `clau --plugin-list`: alle Plugins mit Ort (eingebaut/benutzer), Schalter, an/aus, bei Repo-Plugins Herkunft + Commit.
   - `clau --plugin-update [name]`: `git pull --ff-only` (alle oder eines), zeigt alten → neuen Commit, Vertrag danach erneut prüfen (sonst zurück auf alten Commit).
   - `clau --plugin-remove <name>`: nur Benutzer-Plugins, mit Bestätigung.
3. Schalter/Konfig wie bisher über `plugin.json` (`schalter`, `konfig`), das Bot-Einstellungsmenü zeigt Benutzer-Plugins genauso wie eingebaute.
4. `plugins/README.md` ergänzen: Abschnitt „Plugin als eigenes Repo“ (Aufbau: plugin.json, MCP-Skript, LICENSE, README, tests/; Installation mit `clau --plugin-add`).
5. Tests `tests/test_plugin_repos.py` (ohne Netz, Wegwerf-HOME, `CLAU_PLUGINS_USER` im Wegwerf-Ordner): lokales Git-Repo im Test aus einer Kopie von `plugins/kicad` bauen und per Pfad/`file://` installieren; list zeigt es mit Commit; `server kicad` liefert den Pfad im Benutzerordner; Update mit neuem Commit; kaputter Vertrag (`../`-mcp, falscher Name, kein plugin.json) wird abgelehnt und nichts installiert; ohne `--yes` und ohne Terminal keine Installation; remove entfernt nur Benutzer-Plugins; eingebautes Plugin gewinnt bei Namensgleichheit.

## Regeln
Nicht committen. Kein Netz im Test, keine Änderung außerhalb von Wegwerf-Ordnern (auf KEINEN Fall durch Symlinks in echte Dateien schreiben). Alle `tests/test_*.py` bleiben grün. Fortschritt mit `clau --fortschritt set` melden.
