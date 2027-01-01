# Plugins

Jedes Plugin ist ein Ordner `plugins/<name>/` und **in sich geschlossen**, damit es später als eigenes Repository
(Git-Submodul unter `plugins/<name>/`, wie `vendor/nanobot`) ausgelagert werden kann.

## Vertrag
- `plugin.json` mit `name`, `titel`, `schalter` (`CLAU_<NAME>`, Standard `0`), `mcp` (Skript **im Plugin-Ordner**, kein `../`), `konfig` (Liste der Einstellungen), `dienst` (oder `null`).
- `persona` (optional): Datei **im Plugin-Ordner** (Pfadprüfung wie `mcp`, kein `../`, ≤ 1500 Zeichen). Sie beschreibt, was der Bot mit dem Plugin kann, und wird von `front_instanz.py` in den Fähigkeiten-Block der nanobot-Frontend-Persona übernommen (siehe `docs/FRONTEND.md`). Aufbau: `### <Titel>`, „Wofür", „Was ich damit kann" (Werkzeugnamen nennen), 1–2 Beispiel-Fragen, Grenzen.
- Das MCP-Skript muss **jede Anfrage beantworten**: `initialize`, `tools/list`, `tools/call`, `ping` und auch `resources/list`, `prompts/list` (leere Listen genügen). Unbekannte Methoden → JSON-RPC-Fehler `-32601`, nie schweigen. nanobot (Telegram-Bot) fragt beim Start alles davon ab und wartet sonst ewig. Der Vertrag prüft das beim Installieren und Aktualisieren.
- Das MCP-Skript (stdio, JSON-RPC) nutzt nur die Standardbibliothek. Gemeinsamer Repo-Code (z. B. Paket `brain/`) kommt über `PYTHONPATH` (setzt `plugins.py` auf die Repo-Wurzel).
- Eigene Tests liegen in `tests/test_<name>*.py`, eigene Doku in `docs/` oder im Plugin-Ordner.
- Ausgaben, die fremden Text enthalten, stehen in `<untrusted_data>…</untrusted_data>`; Plugins schreiben nichts ohne ausdrückliche Freigabe.
- `plugins.py` lässt nur Skripte im Plugin-Ordner (oder direkt in der Repo-Wurzel) zu.

## Vorhanden (eingebaut)

| Plugin | Titel | Schalter |
|---|---|---|
| `admin` | Admin (Diagnose + Wissensbasis, nur lesen/beraten) | `CLAU_ADMIN` |
| `brain` | Second Brain (Wiki-Stichwortsuche) | `CLAU_BRAIN` |
| `paperless` | Paperless (Dokumente suchen/lesen) | `CLAU_PAPERLESS` |
| `picogk` | PicoGK Voxel-CAD (Docker, nur owl-Modelle) | `CLAU_PICOGK` |
| `solidcraft` | SolidCraft-CAD (Brücke :8311, nur owl-Modelle) | `CLAU_SOLIDCRAFT` |

Zusätzlich `gitea` (`gitea_mcp.py`) ohne `plugin.json` — wird über `CLAU_GITEA` geschaltet, siehe README.

## Einrichtung & Fach-Agent (optional)
Zwei optionale Felder in `plugin.json` machen ein Plugin einrichtbar und geben ihm einen eigenen Fach-Agenten.

**`einrichtung`** — Liste von Fragen, die beim Aktivieren (oder über `clau --plugin-setup <name>`) gestellt werden:
```
"einrichtung": [
  { "key": "CLAU_KICAD_DIR",  "frage": "KiCad-Projektordner", "art": "ordner", "standard": "~/kicad" },
  { "key": "CLAU_KICAD_LIB",  "frage": "Eigene Bibliothek",   "art": "ordner", "standard": "~/kicad/bibliothek", "anlegen": true },
  { "key": "CLAU_KICAD_STDLIB", "frage": "Standardbibliotheken (nur lesen)", "art": "ordner", "standard": "/usr/share/kicad/symbols" }
]
```
- `key`: muss mit `CLAU_` beginnen **und** in `konfig` stehen (wird von `vertrag_pruefen` erzwungen).
- `art`: `ordner` (Pfad, `~` wird expandiert; muss existieren oder bei `anlegen: true` nach Rückfrage angelegt werden), `datei`, `text`, `janein` (`0`/`1`), `geheim`.
- `geheim`: wird **nur** in einer eigenen Datei mit Rechten 600 unter `~/.config/clau/plugins/<name>.<key>` gespeichert — nie in der Plugin-conf, nie in der Umgebung, nie in Ausgaben.
- Alle übrigen Werte landen in `~/.config/clau/plugins/<name>.conf` (KEY=WERT, 600). Diese Datei wird von `plugins.py server` zusätzlich gelesen (Rangfolge: Umgebung > `.clau.conf` > Plugin-conf), daher muss `save_config` keine Plugin-Variable kennen.
- Interaktiv: Standardwerte in `[ ]`, Enter übernimmt. Nicht-interaktiv: `clau --plugin-setup <name> --setze KEY=WERT …`.

**`agent`** — Fach-Agent, der gezielt Projekte/Bibliotheken des Plugin-Bereichs bearbeitet:
```
"agent": { "harness": "claude", "modell": "", "arbeitsordner": "CLAU_KICAD_DIR", "auftrag": "agent.md" }
```
- `harness`: vorerst nur `claude` (andere → „noch nicht unterstützt“).
- `arbeitsordner`: Name eines Konfig-Schlüssels, dessen Wert der Arbeitsordner ist (z. B. `CLAU_KICAD_DIR`).
- `auftrag`: Datei im Plugin-Ordner (z. B. `agent.md`) = System-Prompt-Zusatz, wird per `--append-system-prompt-file` angehängt.
- Start: `clau --plugin-agent <name> [-m MODELL] [--harness claude]` bzw. Menü-Taste `a) Fach-Agent starten`.
  Die Sitzung läuft im Arbeitsordner mit **nur diesem Plugin** als MCP-Server.
- Modell-Priorität: `-m` > Plugin-conf `CLAU_<NAME>_AGENT_MODELL` > `agent.modell` > aktuelles clau-Modell.
  `owl:<id>` läuft über den bestehenden owl_proxy-Weg (wie `clau -m owl:<id>`).
- Bei der Einrichtung wird zusätzlich nach **Modell** und **Effort** (`low`/`medium`/`high`, Standard `medium`) für den Fach-Agenten gefragt.

**Ein/Aus ist dauerhaft und global** (Menü oder `clau --plugin-on <name>` / `clau --plugin-off <name>`): Der Zustand liegt in `~/.config/clau/plugins/<name>.conf` (`AKTIV=1`) und bleibt über Neustarts erhalten. Plugins mit `dienst` bekommen beim Einschalten eine systemd-Benutzerunit (`systemctl --user enable --now`), beim Ausschalten disable/stop. `.clau.conf` im Verzeichnis darf weiterhin übersteuern. Deinstallieren bleibt `clau --plugin-remove` (stoppt vorher den Dienst).


## Zusätzliche MCP-Server für Sitzungen (`sitzung_mcp`, optional)

Werkzeuge, die nur die Claude-Code-Sitzung des Plugins braucht (nicht der Telegram-Bot), z. B. ein
Schaltplan-Zeichner. Jeder Eintrag startet per `bash <skript>` mit den Einstellungen des Plugins in der Umgebung;
`anleitung` (Markdown) wird an den Sitzungsauftrag angehängt – ohne die 1500-Zeichen-Grenze der Persona.

```json
"sitzung_mcp": [{"name": "kicad-copilot", "skript": "werkzeuge/kicad_copilot.sh", "anleitung": "docs/SITZUNG_ZEICHNEN.md"}]
```

Pfade liegen im Plugin-Ordner; Namen `[a-z0-9_-]`, nicht `clau_sitzung`, `pi_sub`, `clau_spawn` oder der Plugin-Name.

## Plugin als eigenes Repo
Ein Plugin kann in einem eigenen Git-Repo leben und wird dann **pro Benutzer** installiert — ohne das
Hauptrepo anzufassen. Eingebaute Plugins in `plugins/` bleiben unberührt; ein Benutzer-Plugin liegt in
`${CLAU_PLUGINS_USER:-$HOME/.local/share/clau/plugins}/<name>/`.

**Aufbau des Plugin-Repos** (Repo-Wurzel = Plugin-Ordner):
- `plugin.json` — wie oben (`name`, `titel`, `schalter` `CLAU_*`, `mcp`, `konfig`, `dienst`, optional `persona`).
- `<mcp>` — das MCP-Skript, **im Repo-Wurzel-Ordner**, kein `../`.
- `LICENSE` (oder `LICENSE.md`/`COPYING`) — wird bei der Installation angezeigt.
- `README.md` — Kurzdoku; `tests/` — eigene Tests (werden bei der Installation **nicht** ausgeführt).

**Installation** (klont `--depth 1` in einen Wegwerf-Ordner, prüft den Vertrag, zeigt Lizenz + Commit,
fragt j/N — ohne Terminal nur mit `--yes`; es wird **nichts** aus dem Plugin ausgeführt):
```
clau --plugin-add <git-url oder Pfad> [name] [--yes]
```
Vertrag: `plugin.json` gültig, `name` = `[a-z0-9_-]{1,40}`, `mcp` liegt im Plugin-Ordner (kein `../`),
Schalter beginnt mit `CLAU_`; liegt `persona` vor, muss die Datei im Plugin-Ordner liegen (kein `../`)
und ≤ 1500 Zeichen sein. Verletzt → nichts wird installiert.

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
| `claude` | clay-plugin-claude (privat) | `clau --plugin-add claude`; Schalter in `claude_schalter.py`, Feld `statuszeile` = Statuszeile in Claude-Sitzungen |
| `kicad` | [clau-plugin-kicad](https://github.com/DavidFroe/clau-plugin-kicad) | auf GitHub; `clau --plugin-add kicad` |
| `rechner` | [clau-plugin-admin](https://github.com/DavidFroe/clau-plugin-admin) | auf GitHub; `clau --plugin-add rechner`. Verwaltet Rechner mit vollen Rechten; ersetzt das eingebaute `admin` (nur lesen) nicht |

## Fremde MCP-Server aus GitHub (ohne plugin.json)
Ein fremdes MCP-Server-Repo (z. B. `haris-musa/excel-mcp-server`) lässt sich ohne Umbau einbinden:
```
clau --plugin-add excel                      # Kurzname aus dem Katalog (KATALOG/KATALOG_BEFEHL in plugins.py)
clau --mcp-add https://github.com/<o>/<repo> [name] [--befehl "uvx --from {ordner} <programm> stdio"] [--yes]
```
- Das Repo wird flach geklont, **nichts wird ausgeführt**. Ohne `--befehl` wird bei Python-Repos der Startbefehl aus
  `pyproject.toml` (`[project.scripts]`, ggf. `stdio` laut README) erkannt; sonst `--befehl` angeben.
- `plugin.json` wird erzeugt: `start` = `{command, args}` statt `mcp`; `command` nur `uvx`, `uv`, `npx`, `node`, `python3`;
  `{ordner}` = geklonter Repo-Ordner (Commit damit festgenagelt). Schalter `CLAU_<NAME>`, Standard `0`.
- Anzeige von Lizenz, Commit und Startbefehl, dann j/N (ohne Terminal nur `--yes`).
- `clau --plugin-update <name>` holt den neuen Stand, zeigt ihn und übernimmt ihn nur nach Bestätigung (`--yes`).
- Ein-/Ausschalten wie gehabt: `clau --plugin-on|--plugin-off <name>`; Overlord: `plugin_installieren` (Katalog) und `plugin_schalten`.
- Neuen Katalogeintrag: Zeile in `KATALOG` (URL) und `KATALOG_BEFEHL` (Startbefehl) in `plugins.py`.

## Projekt als Arbeitsordner (`sitzung_starten projekt=<Name>`)

Hat das Plugin `agent.arbeitsordner` (Konfig-Schlüssel mit der Projektwurzel), kann eine Sitzung mit `projekt=<Name>`
gestartet werden: `<Wurzel>/<Name>` (muss existieren, keine Pfade, keine Symlinks hinaus) ist dann ihr Arbeitsordner.
Liegt dort eine `PROJEKT.md`, kommt sie (bis 6000 Zeichen) in den Sitzungsauftrag; eine `TAGEBUCH.md` wird nur
erwähnt, nicht mitgeschickt. Das Plugin pflegt beide Dateien (z. B. kicad: `kicad_projekt_info`, `kicad_projekt_notiz`,
`kicad_tagebuch`). Die Sicherungscommits des Dienstes laufen weiter im eigenen Sitzungsordner, nicht im Projekt.

## Fachrollen für Unteragenten (`rollen`, optional)

Ein Plugin kann seiner Claude-Code-Sitzung ein Team aus Fachrollen mitgeben (z. B. kicad: Entwickler, Simulant, Prüfer):

```json
"rollen": [{"name": "pruefer", "titel": "Schaltungsprüfer", "beschreibung": "Reviewt, ändert nichts.",
            "prompt": "rollen/pruefer.md", "nur_lesen": true}]
```

- `prompt`: Datei im Plugin-Ordner (max. 4000 Zeichen), die Rollenbeschreibung. `harness` (`claude`|`pi`) und `modell`
  sind optionale Vorgaben des Plugins.
- Je Rolle erzeugt ccclau drei Einstellungsfelder (kein Eintrag in `konfig` nötig):
  `CLAU_<PLUGIN>_ROLLE_<NAME>_HARNESS`, `…_MODELL`, `…_PROMPT` (eigene Prompt-Datei). Einstellbar mit
  `clau --plugin-setup`.
- Auflösung je Rolle: Einstellung des Admins > Vorgabe im Plugin > **automatisch**: Claude Code mit Abo-Modell
  (`sonnet`), wenn Claude Code angemeldet ist; sonst pi mit dem Standardmodell (Rolle „subagent“, `clau --rollen`);
  ist beides nicht da, entfällt die Rolle.
- In der Sitzung: pi-Rollen mit `pi_agent_starten(preset="<rolle>", …)`, Claude-Code-Rollen mit `clau_spawn`
  `starten(preset="<rolle>", …)`. Der Rollen-Prompt wird mitgegeben; `nur_lesen`-Rollen bekommen bei pi nur
  Optional `taetigkeit` (z. B. "konstruiert", "testet"): so nennt der Sitzungsdienst die Rolle in seinen Meldungen an den
  Nutzer („Schaltungsentwickler konstruiert: …“).
  Lese-Werkzeuge. Die Rollenliste steht im Sitzungsauftrag.
