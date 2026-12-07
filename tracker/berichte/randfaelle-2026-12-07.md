# Randfälle Plugins und spawn-MCP (2026-12-07)

Geprüft in `tests/test_randfaelle.py` (ohne Netz, Wegwerf-Ordner). Alle 17 Tests grün;
die übrigen 22 `tests/test_*.py` bleiben ebenfalls grün (23/23).

## Ergebnis

| Punkt | Ergebnis | Beleg (kurz) |
|---|---|---|
| 1a. plugin.json ungültiges JSON | ok | `plugins.py list` → leer, rc 0 (`test_ungueltiges_json_wird_ignoriert`) |
| 1b. plugin.json kein dict / fehlende Felder | ok | `[1,2,3]` bzw. ohne `name`/`mcp` → ignoriert, rc 0 |
| 1c. `mcp` auf nicht vorhandene Datei | ok | `list` zeigt Plugin an, `server` (aktiv) → leer, rc 0 |
| 1d. Name ≠ Ordnername | ok (Verhalten) | `list` zeigt `name`-Feld; `server` adressiert über `name`-Feld, Ordnername → leer |
| 1e. Pfad-Trick `../..` im `mcp` | **Fehler (Befund)** | `mcp=../../evil.py` wird ausgegeben und entweicht dem Plugin-Ordner (s.u.) |
| 2. Schalter an/aus, doppelte Schlüssel, Sonderzeichen | ok | an/aus korrekt; letzter Schlüssel gewinnt; Leerzeichen/Anführungszeichen korrekt JSON-serialisiert |
| 3. agenten_liste: leer/ohne Titel/kaputtes FM/groß/nicht-UTF-8 | ok | kein Absturz, `art` immer gesetzt, Nicht-UTF-8 wird ersetzt |
| 4. spawn starten: bösartige Agentennamen | ok | Argumente als Liste (keine Shell), Namen bleiben intakt; `clau.sh` validiert zusätzlich |

## Fehlerbeschreibung

### plugins.py: keine Containment-Prüfung für den `mcp`-Pfad (Sicherheitsbefund)

`plugins.py` setzt den auszuführenden Skriptpfad blind aus Ordner + `mcp`-Feld zusammen
und prüft nicht, ob das Ergebnis im Plugin-Ordner bleibt:

- `plugins.py:42` — `d["skript"] = os.path.join(d["ordner"], d["mcp"])`
- `plugins.py:83` — `"args": [p["skript"]]` wird in das MCP-Server-JSON übernommen

Ein `plugin.json` mit `"mcp": "../../evil.py"` (oder beliebigem `../..`-Pfad) führt dazu,
dass `plugins.py server …` einen Pfad **außerhalb des Plugin-Ordners** ausgibt, den der
MCP-Client dann ausführt. Beleg:

```
$ CLAU_PLUGINS_DIR=… python3 plugins.py server trick CLAU_TR=1
{"type":"stdio","command":"python3","args":["/…/plg/ordner/../../evil.py"],…}
```

Die einzige dokumentierte Ausnahme ist `plugins/brain/plugin.json` mit
`"mcp": "../../brain_mcp.py"` (zeigt auf `brain_mcp.py` in der Repo-Wurzel). Es gibt aber
keine generische Prüfung, die genau diesen Fall zulässt und alle anderen `..`-Pfade
verwirft — jeder beliebige nach oben führende Pfad wird durchgelassen.

**Empfehlung (nicht umgesetzt, da Quelländerung hier untersagt):** den aufgelösten
Skriptpfad gegen den Plugin-Ordner prüfen und nur die dokumentierte
`../../brain_mcp.py`-Referenz explizit erlauben, z. B. via `os.path.realpath` und
Präfixvergleich, plus einer Whitelist für die brain-Ausnahme.

### Hinweis (kein Fehler)

`agenten_liste` liest Dateien mit `open(f, encoding="utf-8", errors="replace")`
(`clau_spawn_mcp.py:97,111,119`) — Nicht-UTF-8 wird ersetzt statt abgebrochen, was
gewünscht ist. Die zugehörigen `ResourceWarning: unclosed file` stammen aus dem
Quellcode (dort `open(...).read()` ohne `with`) und sind harmlos; nicht geändert.
