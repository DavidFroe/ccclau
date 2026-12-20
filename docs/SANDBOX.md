# Sandbox, Auswertung, Presets und Live-Abfragen (`clau --spawn`)

## Sandbox: `clau --spawn --sandbox`
Der Subagent läuft in einer systemd-Transient-Unit (`systemd-run`), als eigener unprivilegierter Benutzer `clau-sbx`
(wird beim ersten Start angelegt; root nötig, `CLAU_SANDBOX_USER` / `--sandbox-user` wählt einen anderen).

| Was | Wie |
|---|---|
| Dateisystem | alles nur lesbar; beschreibbar nur der `-f`-Ordner und das eigene HOME (`~/.cache/clau/sandbox/<id8>/home`). `/root`, `/home`, `~/.ssh`, `~/.claude`, `~/.config/clau` sind leer (tmpfs); `/etc/ssh`, `shadow`, `sudoers` unsichtbar |
| Arbeitsordner | idmapped Bind-Mount: der Sandbox-Benutzer sieht die Dateien des Ordnerbesitzers als eigene, geschrieben wird als echter Besitzer. Rechte/Besitzer im Ordner ändern sich nicht. Dateien anderer Besitzer bleiben nur lesbar |
| Rechte | keine Capabilities, no-new-privileges, Systemaufruf-Filter, keine fremden Prozesse sichtbar, kein Gerätezugriff |
| Netz | nur loopback + Adresse der QuiteQue-Middleware + `--sandbox-erlaubt host,ip/CIDR,…` (Namen werden beim Start aufgelöst). Grenze: systemd filtert nach Adresse, nicht Port – lokale Dienste auf loopback bleiben erreichbar |
| Grenzen | `--sandbox-mem 2G`, `--sandbox-cpu 100%`, `--sandbox-zeit 3600`, `--max-turns N` (Wächter zählt Modell-Anfragen im Protokoll und beendet die Unit) |
| Modelle | `--sandbox -m owl:<ID>` geht mit jedem laufenden owl-Modell ohne Preset; geprüft wird live (gibt es es, Status OK). Ohne Sandbox gilt weiter die Preset-Whitelist |

Kein stiller Rückfall: geht `systemd-run` nicht (kein root, kein systemd), bricht der Start ab. bwrap/firejail sind nicht installiert,
Docker ist nicht eingebaut (braucht ein Abbild, kann die Adress-Allowlist nicht). Ins HOME der Sandbox kommen nur Farbschema und
die Freigabe des Platzhalter-Schlüssels, nie Konto oder Schlüssel; Umgebungsvariablen mit KEY/TOKEN/SECRET/PASS/CREDENTIAL im Namen gehen nicht mit.
Bleibt ein Lauf hart abgebrochen, löst der nächste Sandbox-Start liegen gebliebene Einhängepunkte.

## Preset-Assistent
`clau --rollen preset-assistent name=… modell=… [harness=claude] [effort=…] [tools=Read,Glob,Grep] [sandbox=ja] [beschreibung=…]`
mit `--aktion=anlegen|aendern|loeschen|liste` und `--erzwingen`. Prüft das Modell live (da? Status OK? Kontext, Einzel-Session),
schreibt das Preset und antwortet mit JSON. Als MCP-Werkzeug `preset_assistent` (clau_spawn_mcp). `clau --spawn --preset NAME` nimmt Modell, Effort, Werkzeuge und Sandbox aus dem Preset.

## Live-Abfragen
`clau --modelle [--json] [--filter lokal|gratis|online|text|vision|tools] [--anbieter N] [--auch-offline] [--id ID]`, `clau --anbieter-status [--json]`;
MCP: `modelle`, `anbieter_status`. Immer live, der Cache (`owl_models.json`) gilt nur als Rückfall und wird gekennzeichnet. Felder, die QuiteQue (noch) nicht meldet
(Fähigkeiten, Slots, `engine`, Hit-Prüfung, Denk-Tokens-Meldung) bleiben leer (`-`/`null`), nie geraten. `--filter vision|tools` trifft nur Modelle, die das melden.
Triage-Zähler (`total_triage_hits`, `total_passthrough`) kommen aus QuiteQue `/status`; `CLAU_TRIAGE_AUS=1` schickt beim Start den Triage-Aus-Header
(Annahme `X-Triage: off`, änderbar mit `OWL_TRIAGE_AUS_HEADER="Name: Wert"`, bis QuiteQue den Schalter festlegt).

## Auswertung
`clau --spawn-result <id8|Name> [--json] [--wait [Sek]]`, MCP `ergebnis` (mit `warten`): Status, Tokens (input/Cache/Reasoning/output; je `message.id` die letzte Zeile),
Toolaufrufe je Werkzeug, Fehler, Dauer, Harness + Version, verfügbare Werkzeuge, Skills, Kosten (QuiteQue-Preis aus der Liste, sonst `cost-state`), Ergebnisdateien,
angefordertes und tatsächlich antwortendes Modell (`X-Served-Model`), Triage ja/nein (`X-Triage`), `engine`. Der Proxy schreibt dafür je Antwort eine Zeile nach
`~/.local/share/clau/usage/<sid>.served.jsonl`. `--wait` Ausgang: 0 fertig, 1 abgebrochen, 3 Zeitlimit. Der Proxy reicht Denk-Tokens als
`usage.output_tokens_details.thinking_tokens` weiter, sobald QuiteQue sie liefert; bis dahin steht 0 mit Hinweis.

## Presets per Overlord-MCP, Spawn-Wächter
Overlord-Werkzeuge `preset_anlegen`, `preset_aendern`, `preset_loeschen` (Ändern/Löschen nur mit `bestaetigt=true`, auch über die Kaskade), `spawn_ergebnis`;
`starten` reicht `preset`, `sandbox`, `effort`, `werkzeuge`, `max_turns`, `sandbox_mem/cpu/zeit` durch. `effort=xhigh` gilt als `max`.
Mit `--tools` ohne Bash/TodoWrite oder in der Sandbox bekommt der Subagent keinen Fortschrittsauftrag. `spawn_waechter.py` pausiert eine Sitzung nach
`CLAU_SCHLEIFE_STOPP` (Standard 15, 0 = aus) gleichen Aufrufen in Folge (`CLAU_SCHLEIFE_AKTION=beenden` beendet sie); das Panel zeigt „Schleife N× – angehalten“.
