# Plugins

Jedes Plugin ist ein Ordner `plugins/<name>/` und **in sich geschlossen**, damit es später als eigenes Repository
(Git-Submodul unter `plugins/<name>/`, wie `vendor/nanobot`) ausgelagert werden kann.

## Vertrag
- `plugin.json` mit `name`, `titel`, `schalter` (`CLAU_<NAME>`, Standard `0`), `mcp` (Skript **im Plugin-Ordner**, kein `../`), `konfig` (Liste der Einstellungen), `dienst` (oder `null`).
- Das MCP-Skript (stdio, JSON-RPC) nutzt nur die Standardbibliothek. Gemeinsamer Repo-Code (z. B. Paket `brain/`) kommt über `PYTHONPATH` (setzt `plugins.py` auf die Repo-Wurzel).
- Eigene Tests liegen in `tests/test_<name>*.py`, eigene Doku in `docs/` oder im Plugin-Ordner.
- Ausgaben, die fremden Text enthalten, stehen in `<untrusted_data>…</untrusted_data>`; Plugins schreiben nichts ohne ausdrückliche Freigabe.
- `plugins.py` lässt nur Skripte im Plugin-Ordner (oder direkt in der Repo-Wurzel) zu.

## Vorhanden (eingebaut)

| Plugin | Titel | Schalter |
|---|---|---|
| `admin` | Admin (Diagnose + Wissensbasis, nur lesen/beraten) | `CLAU_ADMIN` |
| `brain` | Second Brain (Wiki-Stichwortsuche) | `CLAU_BRAIN` |
| `kicad` | KiCad (nur lesen: Projekte, ERC/DRC, Stückliste, Export) | `CLAU_KICAD` |
| `matlab` | MATLAB (Windows-VM, nur owl-Modelle) | `CLAU_MATLAB` |
| `paperless` | Paperless (Dokumente suchen/lesen) | `CLAU_PAPERLESS` |
| `picogk` | PicoGK Voxel-CAD (Docker, nur owl-Modelle) | `CLAU_PICOGK` |
| `solidcraft` | SolidCraft-CAD (Brücke :8311, nur owl-Modelle) | `CLAU_SOLIDCRAFT` |

Zusätzlich `gitea` (`gitea_mcp.py`) ohne `plugin.json` — wird über `CLAU_GITEA` geschaltet, siehe README.

## Plugin als eigenes Repo
Ein Plugin kann in einem eigenen Git-Repo leben und wird dann **pro Benutzer** installiert — ohne das
Hauptrepo anzufassen. Eingebaute Plugins in `plugins/` bleiben unberührt; ein Benutzer-Plugin liegt in
`${CLAU_PLUGINS_USER:-$HOME/.local/share/clau/plugins}/<name>/`.

**Aufbau des Plugin-Repos** (Repo-Wurzel = Plugin-Ordner):
- `plugin.json` — wie oben (`name`, `titel`, `schalter` `CLAU_*`, `mcp`, `konfig`, `dienst`).
- `<mcp>` — das MCP-Skript, **im Repo-Wurzel-Ordner**, kein `../`.
- `LICENSE` (oder `LICENSE.md`/`COPYING`) — wird bei der Installation angezeigt.
- `README.md` — Kurzdoku; `tests/` — eigene Tests (werden bei der Installation **nicht** ausgeführt).

**Installation** (klont `--depth 1` in einen Wegwerf-Ordner, prüft den Vertrag, zeigt Lizenz + Commit,
fragt j/N — ohne Terminal nur mit `--yes`; es wird **nichts** aus dem Plugin ausgeführt):
```
clau --plugin-add <git-url oder Pfad> [name] [--yes]
```
Vertrag: `plugin.json` gültig, `name` = `[a-z0-9_-]{1,40}`, `mcp` liegt im Plugin-Ordner (kein `../`),
Schalter beginnt mit `CLAU_`. Verletzt → nichts wird installiert.

**Verwalten:**
```
clau --plugin-list              alle Plugins: Ort (eingebaut/benutzer), Schalter, an/aus, Herkunft+Commit
clau --plugin-update [name]     git pull --ff-only (alle oder eines); Vertrag danach erneut geprüft
clau --plugin-remove <name>     nur Benutzer-Plugins, mit Bestätigung
```
Bei Namensgleichheit gewinnt das **eingebaute** Plugin (Warnung auf stderr). Schalter/Konfig werden wie
bei eingebauten Plugins über `plugin.json` gelesen und erscheinen im Bot-Einstellungsmenü.

## Ausgelagerte Plugins
Einige Plugins leben in eigenen Repos und werden pro Benutzer installiert (siehe oben). Das eingebaute
Gegenstück in `plugins/` bleibt bis zur Umstellung erhalten (bei gleichem Namen gewinnt das eingebaute).

| Plugin | Repo | Status |
|---|---|---|
| `kicad` | [clau-plugin-kicad](https://github.com/DavidFroe/clau-plugin-kicad) | auf GitHub; `clau --plugin-add git@github.com:DavidFroe/clau-plugin-kicad.git` |
