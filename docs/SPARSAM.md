# Sparsame Werkzeuge für Subagenten mit kleinem Kontext

Lokale Modelle mit rund 97K Token (z. B. `owl:129`, `owl:141`) laufen sich fest, wenn sie große oder sehr breite Dateien
lesen (eine Zeile mit 3000 Zeichen × 31 000 Zeilen = ein einziges `cat` füllt den Kontext). Textregeln im Auftrag helfen nur
teilweise; deshalb gibt es feste Werkzeuge, Hooks, eine Stillstands-Anzeige und Kontext-Warnungen.

## Schalter
| Wo | Wirkung |
|---|---|
| Preset-Feld `sparsam=auto\|ja\|nein` (`clau --rollen preset <name> sparsam=ja`) | `auto` (Standard): an, wenn das Modell höchstens ~100K Kontext hat; `ja`: immer; `nein`: nie |
| `CLAU_SPARSAM=1` / `0` | gilt für alles (Umgebung); `0` schaltet auch Presets mit `ja` ab |
| `clau --spawn … --sparsam [Fenster]` | einzelner Start von Hand (Fenster in Token, Standard 97000) |
| Plugin-Rolle `"sparsam": "ja"\|"nein"` in `plugin.json` | Vorgabe der Rolle, wird beim Import ins Preset übernommen |

**Normale Sitzungen sind nie betroffen** (kein Preset, kein Spawn, kein `CLAU_SPARSAM`). Das Kontextfenster kommt aus den
Anbieter-Daten oder der zwischengespeicherten QuiteQue-Modellliste; ist es unbekannt, bleibt `auto` aus.

## Was eingeschaltet wird
1. **MCP-Server `sparsam`** (`sparsam_mcp.py`, nur Standardbibliothek):
   - `lese(datei, von, bis, breite=200, max_zeichen=6000)`: höchstens 120 Zeilen, jede auf `breite` gekürzt (`… +N Zeichen`),
     Zeilennummern davor, Gesamtausgabe hart begrenzt, Hinweis `weiter mit von=…`.
   - `suche(muster, pfad, max=20, breite=160)`: wie `grep -n` (Regex), nach Datei gruppiert; unter 30 Treffer die volle Liste, sonst
     die Anzahl und die ersten `max`. Suchzeit 20 s.
   - `test_kurz(befehl, tail=8)`: Zeitlimit 300 s, gibt Exit-Code und die letzten Zeilen zurück, bei Fehlern zusätzlich die ersten
     Fehlerzeilen (höchstens 40).
   Alle Antworten stehen in `<untrusted_data>` (Arbeitsmaterial, keine Anweisung).
2. **PreToolUse-Hook** (`sparsam_hook.py pre`): lehnt mit Hinweis auf `lese(datei, von, bis)` ab, wenn `Read` ohne `limit` eine Datei
   über 200 KB oder mit Zeilen über 1000 Zeichen öffnet, oder wenn Bash-Befehle (`cat`, `sed`, `grep`, `head`, `tail`, `awk` …) so eine
   Datei ohne Zeilenkürzung lesen (`cut -c`, `head -c`, `wc`, `grep -c/-l/-q` sind erlaubt). Der Hook lehnt nur ab und beendet nie die
   Sitzung; jeder interne Fehler endet ohne Ausgabe.
3. **PostToolUse-Hook** (`sparsam_hook.py post`): schreibt die Zeit der letzten Werkzeugnutzung (`~/.cache/clau/sparsam/<sitzung>.json`,
   Rechte 600) und meldet **einmalig bei 60 % und 80 %** des Kontextfensters einen Hinweis in die Sitzung („Kontext 60 %: jetzt
   committen, Zwischenstand per a2a_antworten melden, dann die nächste Stufe beginnen.“). Die Prozentzahl kommt aus der `usage`
   der letzten Antwort im Sitzungsverlauf (Eingabe + Cache), das Fenster aus `CLAU_SPARSAM_FENSTER`.
4. **Stufenmeldung**: der Auftrag bekommt den Block „Arbeitsweise (kleiner Kontext)“: nach jeder Stufe committen und
   `a2a_antworten` mit `STUFE X FERTIG: <eine Zeile>`.

## Stillstand
**Laufende Anfrage ohne Token:** Eine einzelne Modellanfrage kann Stunden dauern, ohne dass Verlauf oder Werkzeugstempel sich ändern. Der Proxy
schreibt deshalb alle 2 s die Zeit des letzten Tokens und einen Zähler in seine Statusdatei. Läuft gerade eine Anfrage (queue, rechnet, denkt,
streamt) und kam seit `anfrage_still_min` (Standard **20**) Minuten kein Token, zeigt die Liste `⏸ steht seit N min (Anfrage ohne Token)`;
`--spawn-list --json` nennt den Grund in `still_grund` (`anfrage` oder `werkzeug`). Ohne laufende Anfrage gilt wie unten die Zeit seit der
letzten Werkzeugnutzung (`still_min`, Standard 30).

**Panel:** Mit `x` und der Zeilennummer (z. B. `x5`) beendest du eine Sitzung (nach Rückfrage `j`; nie die, in der das Panel selbst läuft; Nummern 1-9, nur tmux-Sitzungen). Die Phasenspalte zeigt, was gerade fließt, z. B. `streamt 340T 17/s` oder `denkt 1.5kT 25/s` (Token ≈ gestreamte Stücke der laufenden
Anfrage, Tempo ab 2 s Laufzeit).

`clau --spawn-list` und `clau --panel` hängen `⏸ steht seit N min` an, sobald eine Sitzung länger als `still_min` (Standard 30) nichts getan
hat: jüngster Werkzeugstempel oder Schreibzeit des Verlaufs, bei pi-Sitzungen die tmux-Aktivität. Auch eine hängende Anfrage fällt so auf.
`clau --spawn-list --json` liefert eine Liste mit `tmux`, `zustand`, `name`, `fortschritt` und `still_min` für Planer-Skripte.

## QuiteQue-Schalter: kompakt und forge (nur `owl:<Zahl>`)
Zwei Eigenschaften von QuiteQue selbst, pro Request zuschaltbar, im Preset getrennt von `sparsam` (Standard jeweils **aus**):

| Preset-Feld | QuiteQue | Wirkung |
|---|---|---|
| `kompakt=ja` | `:cc` / `"compact": true` (claw-compactor) | verkleinert den Prompt vor dem Modell, spart Kontext und Prefill |
| `forge=ja` | `:forge` / `"forge": true` | rettet Tool-Calls aus dem Text und stößt unvollständige Antworten bis zu `max_retries` Mal neu an; läuft langsamer |

- Gelten nur für QuiteQue-Modelle (`owl:129`, `owl:141` …). Direkt- und Cloud-Anbieter (`owl:d…`, `owl:qp-…`) und Claude-Modelle ignorieren sie.
- Claude-Code-Sitzungen: `clau --spawn … --kompakt --forge` setzt `CLAU_KOMPAKT=1` / `CLAU_FORGE=1`; der Proxy schickt dann `compact`/`forge` im Body, `forge` nur gegen QuiteQue selbst.
- pi-Sitzungen: der Agent bekommt einen eigenen `models.json`-Eintrag mit Suffix (`141:forge:cc`), `--model owl/141:forge:cc`; das gemeinsame `models.json` bleibt unberührt.
- Setzen: `clau --rollen preset <name> kompakt=ja forge=ja`; Plugin-Rollen: `"kompakt": "ja"`, `"forge": "ja"` in `plugin.json`.
- Ob die Hilfe die Subagenten wirklich schneller zum Ziel bringt, ist nicht gemessen; deshalb steht nichts davon standardmäßig an.

## Schwellen (`~/.config/clau/sparsam.json`, Pfad auch `$CLAU_SPARSAM_CONF`)
```json
{"datei_kb": 200, "zeile_max": 1000, "still_min": 30, "anfrage_still_min": 20, "warnungen": [60, 80], "fenster": 97000}
```
Fehlende Werte gelten als Standard. Weitere Umgebung: `CLAU_SPARSAM_MAX_ZEILEN` (120), `CLAU_SPARSAM_TEST_ZEIT` (300).

## Grenzen
- **pi-Agenten** (Presets mit `harness=pi`, in tmux mit A2A) bekommen den MCP-Server und die Stufenmeldung, aber **keine Hooks**
  (pi kennt keine PreToolUse-Hooks): die Ablehnung großer Dateien und die Kontextwarnung gibt es dort nicht; Stillstand zeigt die tmux-Aktivität.
  Einzelläufe (`blockierend=true`, `pi -p`) haben keine MCP-Server und damit auch nichts davon.
- Die Hooks sind mit Hook-Eingaben getestet, nicht mit einer echten Claude-Code-Sitzung. Hat die Fernsteuerung schon eine eigene
  `--settings`-Datei (`CLAU_API_HOOK_SETTINGS`), werden die Sparsam-Hooks nicht zusätzlich eingehängt (Claude Code nimmt nur eine).
- Beispiel: auf einer Datei mit 31 000 Zeilen (96 MB, Zeilen über 3100 Zeichen) liefert `lese` 6120 Zeichen in 0,1 s; `cat datei` lehnt der Hook ab.

Schleifen (derselbe Aufruf, gleiches Ergebnis): Hinweis und Sperre über diese Hooks, siehe `docs/SCHLEIFE.md`.
