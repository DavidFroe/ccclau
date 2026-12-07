# Plugins

Jedes Plugin ist ein Ordner `plugins/<name>/` und **in sich geschlossen**, damit es später als eigenes Repository
(Git-Submodul unter `plugins/<name>/`, wie `vendor/nanobot`) ausgelagert werden kann.

## Vertrag
- `plugin.json` mit `name`, `titel`, `schalter` (`CLAU_<NAME>`, Standard `0`), `mcp` (Skript **im Plugin-Ordner**, kein `../`), `konfig` (Liste der Einstellungen), `dienst` (oder `null`).
- Das MCP-Skript (stdio, JSON-RPC) nutzt nur die Standardbibliothek. Gemeinsamer Repo-Code (z. B. Paket `brain/`) kommt über `PYTHONPATH` (setzt `plugins.py` auf die Repo-Wurzel).
- Eigene Tests liegen in `tests/test_<name>*.py`, eigene Doku in `docs/` oder im Plugin-Ordner.
- Ausgaben, die fremden Text enthalten, stehen in `<untrusted_data>…</untrusted_data>`; Plugins schreiben nichts ohne ausdrückliche Freigabe.
- `plugins.py` lässt nur Skripte im Plugin-Ordner (oder direkt in der Repo-Wurzel) zu.

## Vorhanden
`brain` (Wiki-Suche), `kicad` (nur lesen), `paperless`, `matlab`, `picogk`, `solidcraft` (+ `gitea_mcp.py` ohne `plugin.json`).

## Auslagern (Plan)
Ein Plugin in ein eigenes Repo verschieben, im Hauptrepo als Submodul einhängen, Lizenz im Plugin-Repo führen, `LIZENZEN.md` ergänzen.
Voraussetzung: das Plugin braucht keine Dateien außerhalb seines Ordners (außer dem per `PYTHONPATH` bereitgestellten Repo-Code).
