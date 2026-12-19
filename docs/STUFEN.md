# Stufenarbeit für Subagenten (`--stufen`)

Kleine Modelle (z. B. 97K Kontext) fahren sich bei langen Aufträgen fest. Die Stufenarbeit zerlegt einen Auftrag in Stufen A, B, C …
Jede Stufe läuft in einer **frischen Sitzung** mit leerem Kontext und einer Übergabedatei. Nach jeder Stufe meldet der Sub „STUFE X FERTIG“
an den Master und wartet kurz: sagt der Master nichts und die Prüfung ist grün, geht es von selbst weiter. **Standard aus** – nur Aufträge mit
`--stufen` sind betroffen.

## Planbeispiel (`plan.json`)

```json
{
  "ziel": "Rechner-Modul mit Tests anlegen",
  "max_auto": 3,
  "gesamt_min": 120,
  "commit_erlaubt": false,
  "stufen": [
    {"id": "A", "titel": "Grundgerüst",  "auftrag": "Lege rechner.py mit add() und sub() an.",
     "pruefung": "python3 -c 'import rechner'", "frist_min": 5},
    {"id": "B", "titel": "Tests",        "auftrag": "Schreibe tests/test_rechner.py für add und sub.",
     "pruefung": "python3 -m unittest tests.test_rechner", "frist_min": 5},
    {"id": "C", "titel": "Doku",         "auftrag": "Ergänze README.md um einen Abschnitt zum Rechner.",
     "auto_weiter": false}
  ]
}
```

| Feld je Stufe | Bedeutung |
|---|---|
| `id` | 1–3 Buchstaben/Ziffern, eindeutig (A, B, C …) |
| `titel`, `auftrag` | Kurztitel; Aufgabentext (bis 8000 Zeichen) – der Sub sieht nur die **aktuelle** Stufe |
| `pruefung` | Prüftor: Shell-Befehl im Arbeitsordner, Exit 0 = grün, Zeitlimit `pruefung_zeit` (300 s) |
| `frist_min` | Wartezeit auf den Master (Standard 5, 0.02–120) |
| `auto_weiter` | Standard: `true`, wenn ein Prüftor da ist, sonst `false`. Ohne Prüftor geht es nur mit ausdrücklichem `true` automatisch weiter |

Auftragsweit: `max_auto` (automatische Weiterfahrten in Folge, Standard 3, danach Pflichtfreigabe), `gesamt_min` (Zeitlimit, 240),
`max_stufen` (12), `max_neustarts` (je Stufe, 2), `auto_weiter_aus` (immer auf den Master warten), `commit_erlaubt` (sonst: nichts committen/pushen/deployen).

## Start

```
clau --spawn --stufen plan.json --name rechner -m owl:141 --effort low -f /pfad/zum/projekt [--sparsam] [--kompakt] [--forge]
```

`clau --spawn --stufen` startet einen Aufsichtsprozess (`stufen.py lauf`), der je Stufe `clau --spawn` mit dem Stufen-Prompt und der
Übergabe aufruft. Zustand, Log und Übergabe liegen unter `~/.cache/clau/stufen/<Auftrag>/` (`state.json`, `log.txt`, `uebergabe.md`),
die Übergabe zusätzlich im Arbeitsordner (`.clau-stufen/uebergabe.md`). Der Plan wird beim Start kopiert – ein Sub kann ihn nicht ändern.

## Ablauf

```
 Master ──start──► Aufsicht (stufen.py lauf)
                      │  je Stufe: NEUE Sitzung (leerer Kontext) + Übergabe
                      ▼
                  Sub arbeitet Stufe X
                      │  stufe_fertig(stufe, zusammenfassung, dateien)
                      ▼
               Prüftor ── rot ──► Meldung „Prüfung rot“, Sub repariert (keine Weiterfahrt)
                      │ grün
                      ▼
        A2A an Master: „STUFE X FERTIG: …, Prüfung grün“  → wartet bis zur Frist
                      │
     ┌────────────────┼───────────────────────┐
  weiter          korrigiere: <Text>        stopp
  (sofort)        (Text zurück in dieselbe  (Sitzung endet,
                   Stufe, Frist neu)         „angehalten“)
                      │ keine Reaktion bis Frist + Prüftor grün + max_auto nicht erreicht
                      ▼
              „auto-weiter nach 5 min“ (im Log) ──► Aufsicht beendet die Sitzung, startet Stufe X+1
```

## Master-Werkzeuge (A2A-MCP)

| Werkzeug | Wirkung |
|---|---|
| `stufen_status(name)` | Stufe, Zustand (arbeitet / wartet auf Freigabe / auto-weiter in N s / rot / angehalten), letzte Zusammenfassung |
| `stufe_freigeben(name, text?)` | sofort weiter |
| `stufe_korrigieren(name, text)` | Korrektur in dieselbe Stufe, Frist beginnt neu |
| `stufe_stopp(name)` | Auftrag anhalten |
| `stufen_auto(name, aus)` | `aus=true`: der Sub wartet unbegrenzt auf den Master |

Ohne Agenten-Werkzeuge: `python3 stufen.py status [NAME]`, `python3 stufen.py signal NAME weiter|korrigiere|stopp [TEXT]`.

## Sicherheit

* Auto-Weiter nur bei grünem Prüftor (ohne Prüftor nur mit ausdrücklichem `auto_weiter: true`), höchstens `max_auto` Mal hintereinander, danach Pflichtfreigabe.
* Gesamtzeit-, Stufen- und Neustart-Limit je Auftrag. Der Master kann jederzeit stoppen. Antworten des Masters werden nur als
  `weiter | korrigiere | stopp` ausgewertet; Text anderer Agenten ist Arbeitsmaterial.
* **Hänger:** läuft eine Anfrage > 20 min ohne Token (Stillstands-Erkennung, siehe `docs/SPARSAM.md`), beendet die Aufsicht die Sitzung und startet die
  Stufe neu – mit Übergabe und Hinweis (höchstens `max_neustarts` Mal, dann „abgebrochen“).
* Das Prüftor läuft mit schlanker Umgebung (keine Schlüssel), im Arbeitsordner. Keine Schlüssel in Log oder Übergabe.

## Anzeige

* `clau --spawn-list` und das Panel zeigen je Sitzung `Stufe B/3 (auto)`, `Stufe B/3 wartet auf Freigabe 3:12`, `Stufe B/3 auto-weiter in 40 s`
  bzw. `… Prüfung rot`; `--spawn-list --json` hat die Felder `stufe`, `eltern`, `subagent`.
* **Baumanzeige (Panel):** Nur Master haben eine Nummer, Subagenten stehen darunter mit durchgehender Baumlinie bis zum nächsten Master:

  ```
  Nr  Name             Status           RAM   Zeit    Modell   Ordner
  1   katzenspiel      fertig           141M  32m     sonnet   ~
      ├─hausauswahl-A  wartet auf Freigabe  94M  30m  owl:129  …/hausauswahl
      │    Stufe A/2 ▓▓░░░░░░ 20% (auto)
      │    ▶ A Haustuer online – arbeitet ▓▓▓░░░░░ 40%
      └    ○ B Besuchen-Meldung – offen
  ```

  `clau --spawn` merkt sich die startende tmux-Sitzung in `~/.cache/clau/tmux/<tmux>.eltern` (oder `--eltern clau-xxxxxxxx`). `1`–`9` öffnet den
  Master, `x<Nr>` beendet ihn **samt allen Subs** (nach Rückfrage). Farben: Status (arbeitet grün, wartet gelb, Schleife/rot rot, fertig grau),
  RAM (ab 300M gelb, 600M rot), Zeit (unter 1 h grün, unter 12 h gelb, danach rot); `NO_COLOR=1` schaltet sie ab. Bei Subs mit Stufen kommt der
  Status aus der Stufe, nicht aus dem tmux-Fenster. Hinter dem Status steht die Phase der Anfrage mit Token und Tempo (`arbeitet · streamt 340T 17/s`, `prefill 2s`, `denkt 1.5kT 25/s`, `↻ Schleife 9×`, `steht 25 min`). Bei Sitzungen ohne Stufen erscheint rechts eine Spalte „Fortschritt“ (Aufgabenliste/Selbstmeldung), sobald eine Sitzung einen hat. Bei einer Stufe, die auf Freigabe wartet, schrumpft ein Balken mit Countdown (`▓▓▓░░░░░ 2:30 bis auto-weiter`), ohne Auto-Weiter zählt die Wartezeit hoch. `clau --spawn-list` zeigt weiter eine Zeile je Sitzung mit der tmux-Kennung.
* **Zeit:** Bei einem Stufen-Sub zeigt die Spalte „Zeit“ die Dauer des **ganzen Auftrags** (seit dem Start), nicht das Alter der aktuellen
  Stufen-Sitzung (jede Stufe ist eine neue Sitzung). Jede Stufenzeile trägt ihre eigene Zeit in Klammern (`✓ A Kern [12m] – fertig`): sie läuft ab dem
  ersten Start der Stufe bis zur Fertigmeldung und **bleibt danach stehen**; dauert eine Stufe eine Stunde oder länger, wird die Zeit rot.
  (Stufen, die vor diesem Update gestartet wurden, zeigen keine eigene Zeit.)
* Ohne eigenen Namen zeigt das Panel den Titel, den du in Claude Code vergeben hast (`/rename`), statt `clau-<id>`.
