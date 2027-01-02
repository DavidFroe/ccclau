# ccclau

Wrapper für Claude Code, nano und weitere Modelle: Claude-Abo oder API-Key, OpenRouter, OpenAI, Google Gemini,
Qwen Token Plan, Alibaba und eigene Modelle via QuiteQue (opencode wird mitinstalliert).

## Installation

**Linux / macOS / WSL** — im Terminal einfügen:

```bash
curl -fsSL https://raw.githubusercontent.com/DavidFroe/ccclau/main/install.sh | bash
```

**Windows 10/11** — in `cmd` einfügen (installiert Git for Windows und Python, falls sie fehlen, dann clau):

```bat
curl -fsSL https://raw.githubusercontent.com/DavidFroe/ccclau/main/install.cmd -o %TEMP%\ccclau.cmd && %TEMP%\ccclau.cmd
```

Danach ein neues Fenster öffnen und `clau` starten. Claude Code selbst installiert man in PowerShell mit
`irm https://claude.ai/install.ps1 | iex`. Die Adresse des QuiteQue-Servers fragt die Installation am Ende ab.
Windows ist noch nicht auf einem echten Rechner erprobt; Einzelheiten und Einschränkungen im Abschnitt „Windows 10 (Git Bash)“.

## Features

- **Modell pro Projektordner** in `.clau.conf` speichern
- **Session-Auswahl** beim Start (Resume-Picker, neue Session, feste Session-ID)
- **Zwei Backends**:
  - **Claude Code** (agentisch) — `haiku` (5.5), `sonnet` (5.6), `opus` (5.6), `fable` (5.1)
  - **QuiteQue** (lokale/cloud-Modelle) — `owl:<ID>` (z.B. `owl:120` = PropellerA)
- **Eigene Anbieter** ohne QuiteQue, über API-Key (siehe „Anbieter und API-Keys“)
- **Standard**: Modell laut Anbieter-Einrichtung (Vorschlag `sonnet`), ohne Einrichtung `owl:222` (QuiteQue); Autonomie-Level `0` (vollautomatisch/durchlaufen)
- **opencode** wird beim `--install` automatisch mitinstalliert (eigenständiges Tool, spricht QuiteQue direkt im OpenAI-Format)
- **Pre-Flight-Check**: Session-Größe vs. Modell-Context-Window vor Start
- **Auto-Compact**: Konfigurierbarer Threshold (Prozent oder festes Token-Limit)
- **Token-Optimierung**: Tools deaktivieren, Artifacts/Agent View ausschalten
- **Custom Compact** (`cc_compact.py`): Session-Chunking + Summary via QuiteQue
- **Headless-Modus** für CI/Automation
- **Git-Helfer**: `--git-up` (commit + push), `--git-down` (pull / klonen)
- **Auto-Update-Check**: prüft beim Start (max. 1×/Tag) gegen GitHub und bietet `--self-update` an
- **Bot-Einstellungen**: Autonomie-Level (0-2), sudo NOPASSWD, Effort-Level
- **Team-Modus** (`CLAU_TEAM=1`): 27B-Teamleiter verteilt an bis zu 5 Ausführer-Agenten auf dem 176B, je nach freien Slots
- **Fernsteuerung** (`clau --api`, Default aus): HTTP-Schnittstelle für Rollen-Sessions (teamleiter/planer/tester)
- **Python-GUI** (`clau --gui`, tkinter): Config, Modellwechsel, Session-Liste (fortsetzen/umbenennen/exportieren/löschen) und tmux-Panel
- **Offline-Betrieb** (`CLAU_OFFLINE=1`): kein Update-Check, keine Websuche, keine Netz-Installation

## owl-Sessions und der Auto-Modus

Bei Sessions mit **lokalem Modell** läuft die Prüfung des Auto-Modus über das lokale Modell: Sie dauert 1 bis 2 Minuten und
blockiert die Aktion, wenn sie scheitert. Deshalb gilt **standardmäßig**: als root und bei Autonomie 0 („alle Rechte“) startet clau
owl-Sessions ohne diese Prüfung (`--dangerously-skip-permissions` mit `IS_SANDBOX=1`, das ist nur ein Etikett für Claude Code,
keine Abschottung). Das Modell darf dann alles, was root darf. Abschalten: Einstellungen → Bot-Einstellungen → 7 oder
`CLAU_OWL_BYPASS="0"` in der `.clau.conf`. **Je Session** (nur Claude Code mit owl-Modell): Taste `p` im Aktionsmenü, sie geht der Einstellung des Verzeichnisses vor. Echte Claude-Modelle und andere Autonomie-Stufen bleiben unverändert.

## Session-Nummern

Die Session-Tabelle passt sich der **Fensterbreite** an: Bei breitem Terminal stehen die Namen ganz da, sonst werden sie mit … gekürzt; der Ordner bekommt den Rest (zu lange Pfade zeigen ihr Ende).

Es gibt nur **Sessions**. tmux ist ein Merkmal einer Session (Aktionsmenü Punkt 6 schaltet es ein oder aus, ⧉ in der Liste = läuft gerade in tmux),
keine eigene Art. Reine tmux-Sitzungen ohne clau-Session erscheinen nicht. `x<Nr>` beendet die tmux-Sitzung einer Session, `d<Nr>!` beendet und löscht.

Jede Session hat eine **feste Nummer**, eindeutig für alle Verzeichnisse dieses Benutzers. Sie steht in allen
Listen vorn und bleibt, bis die Session gelöscht ist; eine neue Session bekommt die kleinste freie Nummer
(gemerkt in `~/.local/share/clau/session-ids.json`). Im Menü `m` löscht `d<Nr>` spurlos und ohne Rückfrage,
eine noch laufende Session nur mit `d<Nr>!`.

## Schnellstart

`clau <Session-Nr><Modell><Harness>` setzt eine Session ohne Menüs fort (auch aus einem anderen Verzeichnis); die Wahl gilt nur für diesen Start.

| Stelle | Bedeutung |
|---|---|
| Session | feste Session-Nummer (1–9999), alles vor den letzten zwei Zeichen |
| Modell (vorletztes Zeichen) | 1 haiku · 2 sonnet · 3 opus · 4 fable · 5–9, a, b, 0 = owl-Modelle wie im Modellmenü |
| Harness (letztes Zeichen) | 1 Claude Code · 2 Qode · 3 opencode · 4 atomic · 5 pi |

Beispiele: `clau 121` (Session 1, sonnet, Claude Code), `clau 122` (Session 1, sonnet, Qode), `clau 231` (Session 2, opus, Claude Code), `clau 17c2` (Session 17, Sabi 27B, Qode).
Die Claude-Kurznamen (1–4) laufen in Qode/atomic/pi über die Abo-Modelle in QuiteQue (nie die `-api`-Varianten), z.B. `clau 122` = Session 1, Sonnet, Qode. Läuft die Session schon in tmux, hängt sich clau nur an.

## Session-Menü

Eine Session aus der Liste öffnet immer zuerst das Session-Menü, auch wenn sie in tmux läuft (dort hängt `1` sich an).

- **Größe:** Tokens und Anteil am Kontextfenster; ab 150k (`CLAU_BIG_SESSION`) oder 60 % wird Komprimieren empfohlen.
- **Komprimieren:** über QuiteQue (neue Session) oder mit `/compact` von Claude Code (ohne QuiteQue).
- **Vorauswahl:** Harness und Modell, mit denen die Session zuletzt lief (`h`/`w` ändern das für diesen Start).
- **Denktiefe (`e`):** je Session gespeichert. Claude-Abo-Modelle: low … max (`--effort`). owl-Modelle: low,
  medium, xhigh, bei lokalen Qwen auch „aus“ (nicht jedes Modell beachtet die Stufen). opencode, atomic, pi: nicht
  einstellbar.
- **Läuft im Hintergrund:** `1` steigt direkt ein (`claude attach`). Nur nach `w` oder bei `/compact` fragt clau:
  einsteigen, beenden und fortsetzen, oder Kopie abzweigen.

## Dauerbetrieb

Bot und Dienste laufen von Haus aus als Daemon: auch wenn niemand angemeldet ist, und nach einem Neustart wieder.
`clau --install`, der Sitzungsdienst, Plugin-Dienste und der Start des Bots schalten dafür `linger` ein
(`loginctl enable-linger`). Der gestartete Bot bekommt einen Autostart (`clau-bot.service`); nach `clau --bot stoppen`
bleibt er aus. Wer das nicht will, setzt `CLAU_DAUERBETRIEB=0` und schaltet einmal `loginctl disable-linger`.

## Hauptmenü: Daemon und Neustart

Oben steht der Zustand von Claudes Hintergrunddienst und der Fernsteuerung. `d` startet sie neu
(Hintergrund-Sessions laufen weiter). `reboot` (ganzes Wort) startet den Rechner sofort und ohne Rückfrage neu.

## Windows 10 (Git Bash) — Stufe 1

**Stand: auf einem echten Windows-Rechner noch nicht erprobt.** Vorgesehen: Start, Hauptmenü, neue Session,
Fortsetzen, Sessionliste, mit Claude- und owl-Modellen. Nicht dabei: tmux-Funktionen (Fixieren, Mirror, Telegram im
Hintergrund, `--api`), Qode, Liste laufender Sessions, `sudo`-Schalter.

Voraussetzungen: Git for Windows, Claude Code (PowerShell: `irm https://claude.ai/install.ps1 | iex`),
Python ≥ 3.8; für owl-Modelle `py -m pip install --user requests`.

```bash
git clone https://github.com/DavidFroe/ccclau.git && cd ccclau && ./clau.sh --install
```

`--install` legt in `~/.local/bin` das Startskript `clau` und `clau.cmd` (für cmd/PowerShell; der Ordner muss dafür
im Windows-PATH stehen) an. clau sucht Python selbst (auch außerhalb des PATH); sonst
`export CLAU_PYTHON='/e/Python311/python.exe'`.

Ein vorhandener Klon, der noch mit CRLF ausgecheckt ist, startet nicht. Einmal neu auschecken
(verwirft lokale Änderungen): `git rm -rq --cached . && git reset -q --hard`.

## Namen, Anfrage-Zustand, Logs

- **Namen** dürfen Umlaute und Emoji enthalten. Steuerzeichen und halbe Zeichen werden beim Eingeben entfernt bzw.
  ersetzt, Länge höchstens 80; clau zeigt, was gespeichert wird. Alte kaputte Namen werden beim Fortsetzen repariert.
- **HTTP-Header** bekommen eine reine ASCII-Fassung (ä → ae, sonst `?`). Die Regeln stehen nur in `clau_header.py`.
- **Zustand** einer laufenden owl-Anfrage (Sessionliste, Session-Menü): `wartet auf Antwort` (gesendet, noch keine
  Ausgabe), `rechnet`, `Proxy-Fehler` (nicht gesendet).
- **Proxy-Logs:** `~/.cache/clau/proxy/<Session>-<Modell>-<PID>.log`, 14 Tage; `owl_proxy.log` zeigt auf das neueste.
- **Test:** `python3 tests/test_namen.py`

## Installation

```bash
clau --install
```

`--install` legt den Symlink `~/.local/bin/clau` an **und** installiert fehlende
Abhängigkeiten automatisch: `claude-code` und `opencode` (native Installer, npm-Fallback).
Der Schritt ist idempotent — bereits vorhandene Tools werden übersprungen.

`install.sh` (der curl-Einzeiler) stellt vorher sicher, dass `git` vorhanden ist, und
installiert es sonst per Paketverwaltung (apt/dnf/pacman/zypper/apk/brew, mit
`sudo` nach Rückfrage). `clau --install` trägt `~/.local/bin` in die Shell-Config ein
(`~/.bashrc` und `~/.profile`), legt zusätzlich einen Link in einen bereits im PATH stehenden,
beschreibbaren Ordner an — oder, falls es keinen gibt, nach Rückfrage per `sudo` nach
`/usr/local/bin` — damit `clau` sofort im Terminal geht, ohne die Shell neu zu starten.
Fehlt für die nano-Installation `pip`/`venv` (z.B. Debian ohne `python3-pip`), fragt clau
nach und installiert es per `apt` (signierte Pakete, `sudo` nach Rückfrage); schlägt das
fehl, zeigt es den pip-Fehler statt still zu scheitern.

### Alte CPU (ohne SSE4.2)

Claude Code, opencode, atomic und pi sind Bun-Programme und brechen auf alten x86-Prozessoren
(ohne SSE4.2, z.B. Core 2) mit „Ungültiger Maschinenbefehl" ab. clau erkennt das (`/proc/cpuinfo`)
und überspringt deren Installation mit Hinweis; Standard-Harness wird **Qode** (Python, Harness
`nano`, nur owl-Modelle über QuiteQue). Es gibt dort keinen Rückfall auf Claude Code — Qode muss
sich installieren lassen. Qode richtet `--install` deshalb von vornherein ein, wenn die CPU alt
ist oder `CLAU_NANO_INSTALL=1` gesetzt ist (sonst erst beim ersten Start).

### Frisches Zielsystem

Einzeiler (klont + installiert, HTTPS — keine SSH-Keys nötig):

```bash
curl -fsSL https://raw.githubusercontent.com/DavidFroe/ccclau/main/install.sh | bash
```

Oder manuell (SSH, bei ausgetauschten SSH-Keys):

```bash
git clone git@github.com:DavidFroe/ccclau.git ~/ccclau
~/ccclau/clau.sh --install
```

### Konfiguration: global und pro Ordner

Zwei Ebenen, beide nur lokal und nie im Git:

| Datei | gilt für | Inhalt |
|---|---|---|
| `~/.config/clau/clau.conf` (Rechte 600) | die ganze Maschine | **QuiteQue-Adresse** (`OWL_BASE_URL`), Paperless-Adresse, QuiteQue-Benutzer, Favoriten, API-Bind/Token, Auto-Compact, Eskalation, `CLAU_OFFLINE`, `CLAU_TMUX`, MATLAB/PicoGK-Pfade u. a. |
| `.clau.conf` im Arbeitsordner | dieses Projekt | Modell, Session-ID und -Name, Denktiefe, abgeschaltete Tools, Websuche, Team-/Pi-Einstellungen, Harness, Timeouts |

Rangfolge: Umgebungsvariable > `.clau.conf` > `clau.conf`. Steht ein globaler Schlüssel in der Ordner-Datei, gilt er nur dort
(Ausnahme-Einstellung für diesen Ordner); beim Speichern bleibt er nur erhalten, wenn er vom globalen Wert abweicht.
`providers.json` (API-Keys), `backends.json` und `telegram.conf` bleiben eigene Dateien im selben Ordner.

**Adresse einrichten:** `clau --setup-endpoints` (fragt am Terminal; Headless-Sessions fragen nie). `install.sh` fragt bei der
Installation danach, oder man gibt sie vor: `OWL_BASE_URL=http://rechner:7077 curl -fsSL …/install.sh | bash`.

**Update bestehender Installationen:** `clau --self-update` (bzw. die Update-Nachfrage) holt den neuen Stand; die globalen
Werte wandern beim ersten Start automatisch aus der `.clau.conf` in `~/.config/clau/clau.conf`. Die QuiteQue-Adresse
stand nie in der `.clau.conf` und wird deshalb beim ersten interaktiven Start einmal abgefragt.

### Anbieter und API-Keys

`install.sh` fragt beim ersten Mal die Anbieter ab; später jederzeit mit `clau --setup-providers`
(oder im Modellmenü `w` → `k`). QuiteQue ist dafür nicht nötig.

| Anbieter | Zugang | Modell-ID | Vorschläge |
|---|---|---|---|
| Anthropic | Claude-Abo (Standard) oder API-Key | `sonnet`, `opus`, … | Sonnet |
| OpenRouter | API-Key | `owl:or-…` | DeepSeek V4.1 Flash, DeepSeek V4 Pro, Kimi K3 |
| OpenAI | API-Key | `owl:oa-…` | GPT-6.1 Sol, GPT-6 Luna |
| Google Gemini | API-Key | `owl:gg-…` | Gemini 3.8 Flash, Gemini 3.1 Pro |
| Qwen Token Plan | Plan-Key | `owl:qp-…` | Qwen3.8 Max/Flash |
| Alibaba Model Studio | API-Key | `owl:al-…` | Qwen3.8 Max/Flash |

ChatGPT- und Gemini-Abos werden nicht unterstützt, nur deren API-Keys.

- **Wechseln:** `clau` → `w` → `2` (Sonnet) bzw. Kennung des Anbieters: `qp1`, `qp2`, … (Qwen-Plan),
  `or1`, … (OpenRouter), `oa1`, … (OpenAI), `gg1`, … (Gemini), `al1`, … (Alibaba) — Präfix + Nummer
  je Anbieter, gruppiert nach Anbieter im Menü. Die alte Schreibweise `p1`, `p2`, … (Position in der
  Anbieter-Liste) geht weiter. Eine laufende Session wechselt das Modell beim nächsten Start (Session wählen → `w`).
- **Keys** liegen in `~/.config/clau/providers.json` (chmod 600). An fremde Anbieter schickt der Proxy
  nur den Key, keine Benutzer- oder Projekt-Header.

## Verwendung

```bash
clau                          # Interaktiver Start: Session/Modell wählen
clau 231                      # Schnellstart: Session 2, opus, Claude Code (siehe oben)
clau --new                    # Neue Session
clau --list                   # Resume-Picker
clau --resume ID              # Bestimmte Session fortsetzen (ohne ID = Picker)
clau --compact                # Session extern komprimieren (QuiteQue) + fortsetzen
clau -m fable                 # Mit Claude Fable 5.1 starten
clau -m opus                  # Mit Claude Opus 5.6 starten
clau -m owl:120               # Mit eigenem Modell (QuiteQue) starten
clau --headless -p "Prompt"   # Headless-Modus (neue Sitzung)
clau --headless --weiter -p "Folgeaufgabe"   # letzte Sitzung im Ordner fortsetzen
                              # Faustregel: gleiches Projekt + Folgeaufgabe → --weiter (Kontext und Cache
                              # bleiben, nichts wird neu gelesen); neues Thema → neue Sitzung (kleiner Kontext)
clau --current                # Aktuelle Config anzeigen
clau --setup-providers        # Anbieter/API-Keys einrichten
clau -m owl:or-kimi-k3        # Mit Modell eines eigenen Anbieters starten
clau --git-up                 # Commit & Push
clau --doctor                 # Claude Code prüfen (claude doctor), auch Einstellungen → 7 und GUI
clau --claude-update          # Claude Code aktualisieren (claude update), Einstellungen → 8
clau --git-down               # Pull von origin
```

### Hauptmenü

```
clau — mario  [owl:120, Harness: claude]
  Letzte Sessions hier:
       Name                         Modell         Zuletzt     Tokens
   1)  Mario-Game mit Python        owl:120        vor 3 Min      54k
   2)  Super Marius leveldesign     qwen3.8-flash  vor 1 Std      36k
   3)  Grafik für Super Marius      opus           gestern        28k

   m) mehr …                       (alle 12 Sessions in diesem Verzeichnis)

   n) Neue Session                 [Enter]
   s) Weitere Sessions …           (alle hier / alle auf dem System / laufende)
   w) Modell wechseln
   i) Markdown importieren         (neue Session aus Datei)
   f) Frontend …                   (Telegram-Bot: Nutzer, Modell, Freischalten)
   e) Einstellungen …              (Harness, Bot, Team, Update)
```

- **Neue Session** braucht einen Namen. clau gibt die Session-ID vor (`--session-id`) und
  setzt den Namen auch in Claude Code (`--name`), dazu merkt es sich das Modell
  (`.clau-session-meta.json` im Projekt-Bucket).
- **Session wählen** → Fortsetzen / Komprimieren (custom-compact, nur auf Wunsch) / Umbenennen /
  Export / Löschen. Lief die Session zuletzt mit einem anderen Modell als eingestellt, fragt clau:
  mit der Voreinstellung oder mit dem alten Modell fortsetzen.
- Bei alten owl-Sessions zeigt die Tabelle `owl:?` (die Modell-ID steht nicht in der Session-Datei).

### Kontext leeren (Worker neu bei null)

Session wählen → `k) Kontext leeren`. clau startet eine neue, leere Session mit **gleichem Namen, Modell und Harness**
(Claude Code oder Qode). Der bisherige Verlauf bleibt als `Name (alt TT.MM. HH:MM)` erhalten, Projektdateien bleiben
unberührt. Der **Startauftrag** (Pfad einer Markdown-Datei oder freier Text) wird als erste Nachricht geschickt und
gemerkt: beim nächsten Mal reicht Enter, `-` startet ohne. Eine laufende tmux-Sitzung wird nach Rückfrage beendet.

### Sessions in tmux (gegen Abstürze)

- **Pro Session:** Session wählen → `6) In tmux fixieren`. Fixierte Sessions starten immer in einer
  eigenen tmux-Sitzung `clau-<id8>`.
- **Für alle neuen Sessions:** Einstellungen → `6) Neue Sessions in tmux` (`CLAU_TMUX="1"`).
- Stürzt das Terminal ab, läuft die Session weiter. `clau` zeigt sie mit `⧉` an; Fortsetzen hängt
  sich an die laufende tmux-Sitzung an, statt sie doppelt zu starten. Loslösen: `Strg-b d`.
- Stürzt Claude Code selbst ab, bleibt das tmux-Fenster offen: Enter setzt die Session fort,
  `q` schließt das Fenster.
- **Status in den Session-Listen** (Hauptmenü, Browser, `t`-Menü), abgelesen vom tmux-Bildschirm beim Anzeigen:
  `▶ arbeitet` · `✔ fertig` · `‖ pausiert` (unterbrochen, Nutzungslimit) · `✖ Fehler` (API-Fehler, Sackgasse, Absturz) ·
  `? Frage` (wartet auf Freigabe) · `· läuft` (Bildschirm nicht erkannt).
- **Hauptmenü `t)`** listet alle tmux-Sitzungen des Rechners (clau-Sessions mit Namen, dazu fremde
  wie `cockpit`): reinlinken (zurück ins Menü mit `Strg-b d`), beenden, neue clau-Session in tmux.
  Von einem anderen Rechner: `ssh -t <user>@<host> tmux attach -t clau-<id8>` (zeigt das Menü an).

### Modellwahl (interaktiv, Taste w)

| Taste | Harness | Modell |
|-------|--------|--------|
| 1-4 | Claude Code + Claude-Abo | haiku (4.5) / sonnet (5.6) / opus (5.6) / fable (5) |
| 9 (Standard, Enter) | gewählte Harness + owlAPI | Universal `owl:222` (ab 96k, lädt nie um) |
| 5 | Harness + owlAPI | Turbo 27B `owl:122` (97k) |
| 6 | Harness + owlAPI | Qwen4 35B-A3B `owl:129`, 3 Sessions à 97k (Standard für Subagenten) |
| 7 | Harness + owlAPI | Qwen4 35B-A3B `owl:142`, 256k, 1 Session, MTP, keine Bilder |
| a | Harness + owlAPI | Flash-Next `owl:139`, 97k, 1 Session, MTP |
| b | Harness + owlAPI | Qwen3.8-35B-A3B `owl:129` (32k, 3 Slots, Tools+Vision, ~110 Tok/s) |
| 8 | Harness + owlAPI | Coder `owl:137` (97k) |
| 0 | Harness + owlAPI | QuiteQue Free-Plan `owl:free` (Router) |
| owl-ID (z.B. `350`) | Harness + owlAPI | alle übrigen Modelle, live aus `/v1/models`, in Spalten nach Anbieter |
| o | Harness + owlAPI | ID direkt eingeben |

(Harness = Claude Code, oder nano mit `CLAU_BACKEND=nano`.)

Die owlAPI-Liste wird live abgefragt und in `~/.cache/clau/owl_models.json` gecacht (1 h);
daraus kommt auch das Kontext-Fenster für Auto-Compact.

## Harnesses (nano, Claude Code, opencode)

Standard-Harness ist **Claude Code** (`CLAU_BACKEND="claude"`); **nano** (`CLAU_BACKEND="nano"`) ist wählbar: ein Python-Nachbau von Claude Code
([nano-claude-code](https://github.com/DavidFroe/Propellerlabs-Coder), MIT, im Repo unter `vendor/nano/`).
Er wird beim ersten Start in eine eigene venv installiert (`~/.local/share/clau/nano-venv`, braucht Python ≥ 3.10)
und spricht über den lokalen owl-Proxy mit QuiteQue. Claude Code muss dafür nicht installiert sein.

| Harness | Wann |
|--------|------|
| `nano` (wählbar) | alle `owl:*`-Modelle, interaktiv und als Kurzauftrag `clau "AUFTRAG"` |
| `claude` (Standard) | alle Modelle, besonders Claude-Abo-Modelle (haiku/sonnet/opus/fable), Team-Modus, Fernsteuerung (`--api`) |
| `opencode` | wie bisher |

Rückfall auf Claude Code passiert automatisch, wenn nano nicht installierbar ist (`CLAU_OFFLINE=1` ohne
vorhandene Installation, Python < 3.10) oder das Modell/der Modus nano nicht bedient.
Umschalten: Hauptmenü → Einstellungen → CLI-Harness, oder `CLAU_BACKEND=claude clau`.

**Claude-Abo-Modelle in Qode/atomic/pi:** Diese Harnesses haben keine Anthropic-Anmeldung. Die
Claude-Kurznamen `sonnet`, `opus`, `haiku`, `fable` laufen dort deshalb über die Abo-Modelle in
QuiteQue (`owl:claude-sonnet-5-5` usw.), nie über die `-api`-Varianten (Abrechnung pro Token).
Überschreibbar: `CLAU_ALIAS_SONNET`, `CLAU_ALIAS_OPUS`, `CLAU_ALIAS_HAIKU`, `CLAU_ALIAS_FABLE`.

**sudo-Passwort pro Session (`CLAU_SUDO=1`, Qode und Claude Code):** Beim Start einer Qode- oder
Claude-Code-Session fragt clau einmal das sudo-Passwort ab (direkt am Terminal); die Freigabe gilt
bis zum Ende der Session (ein Hintergrundjob erneuert sie, am Ende `sudo -k`). Das Passwort wird nur
an `sudo` gegeben, nicht gespeichert — es landet in keiner Variable, Datei, Umgebung oder im
Modell-Kontext. Nur wirksam, wenn `CLAU_SUDO=1`, interaktiv (TTY) und nicht als root.
Umschalten: Einstellungen → Bot-Einstellungen → 8 (Obergrenze: 9).

**Harte Obergrenze (`CLAU_SUDO_MIN`, Default 30 Min):** Der Refresher beendet sich nach
`CLAU_SUDO_MIN` Minuten selbst und führt `sudo -k` aus. Das begrenzt die Freigabe auch, wenn die
Session (oder der Prozess) nicht sauber endet — ein verwaiseter Refresher stirbt von selbst.

**Ablauf / Risiko:** Mit aktiver Freigabe kann das Modell im Bash-Tool `sudo` ohne erneute
Passwortabfrage ausführen. Das ist beabsichtigt (opt-in), aber ein reales **Prompt-Injection-Risiko**:
Ein injizierter Befehl in gelesener Datei/Ausgabe könnte `sudo` nutzen. Schutz: bewusst einschalten
(`CLAU_SUDO=1`), harte Zeitbegrenzung (`CLAU_SUDO_MIN`), engere sudoers-Regel (nur bestimmte
Befehle statt `ALL`) und das eingebaute sudo-Audit-Log (auth.log: wer, welcher Befehl, TTY, Zeit —
nie das Passwort).

Sessions: nano speichert in `~/.nano_claude/sessions/*.json` (in der Liste „Alle auf diesem System" mit `[nano]`).
Claude-Code-Sessions (`~/.claude/projects/*/<uuid>.jsonl`) lassen sich in nano per `--resume <uuid>` fortsetzen;
die Originaldatei wird nur gelesen, nie verändert. Fortsetzen geht für nano-Sessions, Komprimieren/Löschen nur für Claude-Code-Sessions.

nano-Oberfläche: Kopf (Propeller, Modell/API, Tools- und Skill-Liste) scrollt mit dem Verlauf, sodass Zurückscrollen im Terminal
wie in Claude Code geht (**Strg+O** oder `/kopf` blendet ihn oben ein und aus; `NANO_FIXED_HEADER=1` startet mit festem Kopf); Eingabefeld unten fest mit Statusleiste
(Modell · API · Effort · Modus │ Zustand idle/prefill/reasoning/streaming/Tool │ Kontext z.B. `23.4k/94k`). Edit/Write/Read/Bash zeigen
Code- bzw. Diff-Ausschnitte, Esc unterbricht den laufenden Zug. `NANO_PLAIN=1` schaltet auf die einfache Ausgabe.

Lokale Änderungen an nano (Kontextfenster per `NANO_CONTEXT_WINDOW`, QuiteQue-Hinweis per
`NANO_APPEND_SYSTEM_PROMPT_FILE`, CC-Import, Absturz bei fehlenden Cache-Tokens) stehen in `vendor/nano/PATCHES.md`.
Relevante Variablen: `CLAU_BACKEND`, `CLAU_OFFLINE`, `CLAU_QQ_USER`, `CLAU_CC_1M` (nur Claude Code).

## Tools, MCP-Server und Skills (Hauptmenü `x`)

Drei getrennte Dinge, pro Verzeichnis einstellbar (gespeichert in `.clau.conf`), gültig für owl-Modelle mit nano und Claude Code:

| Bereich | Was es ist | Einstellung |
|---------|------------|-------------|
| **Tools** | eingebaute Werkzeuge (Read, Write, Edit, Bash, Glob, Grep, WebFetch, Aufgabenliste, …) | `CLAU_OWL_TOOLS`, Standard `Read,Write,Edit,Bash` |
| **MCP-Server** | externe Programme mit eigenen Tools: **Paperless** (`plugins/paperless/paperless_mcp.py`: suchen, lesen, Tags), **Second Brain** (`plugins/brain/`, `brain_mcp.py`: `wissen_suchen` im Wiki) | `CLAU_WEBSEARCH`, `CLAU_PAPERLESS`, `CLAU_PAPERLESS_URL`, `CLAU_BRAIN`; Paperless-Token in `~/.config/clau/paperless.token` (chmod 600, Menü `x → 2 → t`) |
| **Skills** | Anleitungen aus `~/.claude/skills/` und `./.claude/skills/`, die das Modell bei Bedarf lädt | Schalter für das Skill-Tool |

Je weniger Tools und MCP-Server aktiv sind, desto kürzer der Prompt und desto schneller das Modell.
**pi als Subagent** (`CLAU_PI_SUB=1`, Standard aus; Hauptmenü `x` → MCP-Server → `6`): Claude Code und nano bekommen die Tools
`pi_agent_starten`, `pi_agent_abwarten` und `pi_agent_status` (MCP-Server `pi_sub_mcp.py`). Der Hauptagent gibt abgegrenzte Teilaufgaben ab, jede
läuft als eigener schlanker `pi -p`-Prozess (~1,7k statt ~36k Token Prompt) im Projektordner; mit `nur_lesen` darf der Subagent nichts ändern.
Einstellbar: `CLAU_PI_SUB_MODEL` (Standard `owl:129`, auch `owl:d<ID>` für Direkt-Modelle; im Menü `m`) und `CLAU_PI_SUB_MAX` (gleichzeitige
Subagenten pro Hauptagent, Standard 3, `0` = keine Subagenten; im Menü `n`) – weitere Aufträge warten in der Schlange. Läuft unabhängig vom Team-Modus; braucht pi
(`CLAU_PI_INSTALL=1 clau --install`). Berichte stehen auch unter `~/.cache/clau/pi-sub/`.

**Gitea** (Standard aus; Einstellungen → `g`): eine lokale Gitea-Instanz ([go-gitea/gitea](https://github.com/go-gitea/gitea), MIT) für alle clau-Sessions
mit Git-Repositories und Ticketsystem. Einschalten holt das Release-Binary (~120 MB, SHA256-geprüft, nach `~/.local/share/clau/gitea`, anderer Ort:
`CLAU_GITEA_HOME`) und gilt global; der Port ist einstellbar (Standard 3300, auch `CLAU_GITEA_PORT`; `CLAU_GITEA=1/0` überschreibt den Schalter einmalig).
Die Instanz hört nur auf 127.0.0.1 (SQLite, keine Registrierung, kein SSH). Die erste clau-Session startet sie, weitere hängen sich an dieselbe Instanz,
die letzte beendet sie (ein Wächter prüft alle 2 s, auch nach Absturz). Zugang zur Weboberfläche: Menü → 6 (Benutzer `clau`).
Pro Projektverzeichnis legt clau ein Repository `clau/<ordner>` an, setzt in Git-Projekten den Remote `gitea` und schiebt beim ersten Anlegen
den aktuellen Stand hinein. Jeder Harness bekommt einen Fork in einer eigenen Organisation (`h-claude`, `h-nano`, `h-opencode`, `h-atomic`, `h-pi`;
Remote `gitea-<harness>`). Das Tool `gitea` (MCP, `gitea_mcp.py`) gibt dem Modell `ticket_liste`, `ticket_lesen`, `ticket_neu`, `ticket_kommentar`,
`ticket_aendern`, `pull_request_neu` und `repo_info`, damit der Harness Tickets abarbeitet. Es ist automatisch aktiv, sobald Gitea an ist, und lässt sich
pro Projekt abschalten (`x` → MCP-Server → 7, `CLAU_GITEA_PROJECT=0` in `.clau.conf`). Tool und Repo-Anlage gelten für owl-Sessions
(Claude Code und nano über QuiteQue/Direkt); für andere Sessions legt Menü → 5 das Repo an.

nano enthält dafür einen eigenen MCP-Client (stdio); die Konfiguration übergibt clau per `NANO_MCP_CONFIG`.

## Tools/MCP nur für eine Session

Im Aktionsmenü einer Session (Nummer wählen → Punkt **7**) lassen sich Tools, MCP-Server (Websuche, pi-Subagenten, Gitea, …) und Skills
nur für diese Session einstellen. Die Auswahl steht in `.clau-session-meta.json` und gilt beim nächsten Fortsetzen (Menü, tmux, `--resume`);
die Verzeichnis-Einstellung (`x`) bleibt unverändert. Punkt **8** setzt die Session zurück.

## Assistent bei „Neue Session“

Nach dem Session-Namen fragt clau kurz (Enter = Vorgabe, nur offene Fragen): **tmux** (überlebt Terminal-Abstürze) und **Gitea** –
ist Gitea an, ob dieses Projekt es nutzt (`CLAU_GITEA_PROJECT`, wird in `.clau.conf` gemerkt); ist es aus, ob es jetzt eingerichtet werden soll.

## Custom Compact

Für Sessions, die nicht mehr in den Kontext eines lokalen Modells passen: `cc_compact.py`
fasst die aktuelle Session chunked über QuiteQue zusammen und schreibt eine neue, kleinere,
resumbare Session-JSONL (Kopie mit Summary statt Vollverlauf).

Am einfachsten über clau (fragt danach, ob direkt fortgesetzt werden soll):

```bash
clau --compact                # nutzt owl-Modell falls gesetzt, sonst 120 (PropellerA)
```

Oder direkt:

```bash
python3 cc_compact.py [--model 120] [--target-tokens 68000] [--dry-run]
clau --resume <neue-id>       # danach die komprimierte Session fortsetzen
```

## Token-Optimierung

Per-Projekt-Konfiguration in `.clau.conf` um Token-Verbrauch zu reduzieren:

```bash
# Auto-Compact: festes Token-Limit (leer = prozent-basiert)
CLAU_AUTO_COMPACT_WINDOW=""
# Auto-Compact: Prozent des Context-Window (Default 80)
CLAU_AUTO_COMPACT_PCT="80"
# Tools aus System-Prompt entfernen (kommagetrennt)
CLAU_DISABLE_TOOLS="WebFetch,Agent,CronCreate"
# Token-Fresser deaktivieren
CLAU_DISABLE_ARTIFACT="1"
CLAU_DISABLE_AGENT_VIEW="1"
```

| Variable | Wirkung |
|----------|---------|
| `CLAU_AUTO_COMPACT_WINDOW` | Festes Token-Limit (z.B. `90000` für PropellerA 97K) |
| `CLAU_AUTO_COMPACT_PCT` | Prozent-basiert (z.B. `90` = 90% des Context-Window) |
| `CLAU_DISABLE_TOOLS` | Tools aus System-Prompt entfernen (~25K Token sparen) |
| `CLAU_OWL_TOOLS` | Tool-Allowlist für owl-Modelle (Standard `Read,Write,Edit,Bash`); pro Verzeichnis im Hauptmenü unter `x` umschaltbar, gilt für nano und Claude Code |
| `CLAU_DISABLE_ARTIFACT` | Artifacts deaktivieren (`1` = an) |
| `CLAU_DISABLE_AGENT_VIEW` | Background Agent Views deaktivieren (`1` = an) |
| `CLAU_TIMEOUT_DEFAULT` | Default-Bash-Timeout in ms (Default `1800000` = 30 Min) |
| `CLAU_TIMEOUT_MAX` | Max-Bash-Timeout in ms (Default `7200000` = 120 Min) |

**Beispiel PropellerA (97K Context):**

```bash
CLAU_AUTO_COMPACT_WINDOW="90000"
CLAU_DISABLE_TOOLS="WebFetch,ToolSearch,DesignSync,CronCreate,CronDelete,CronList,ScheduleWakeup,PushNotification,NotebookEdit"
CLAU_DISABLE_ARTIFACT="1"
CLAU_DISABLE_AGENT_VIEW="1"
```

## Websuche und Multimedia (Propeller-Plugin)

Über owlAPI gibt es das serverseitige `WebSearch` der Anthropic-API nicht. Websuche (QuiteQue 116/117/118) sowie Bild, Video, Ton,
Sprache, Audio-Analyse und 3D kommen deshalb aus dem **Propeller-Plugin** (eigenes Repo, nicht im Kern):

```bash
clau --plugin-add propeller     # installieren
clau --plugin-on propeller      # einschalten (oder Menü g)
```

## Team-Modus

Ein Teamleiter (Claude Code) zerlegt Aufgaben und verteilt sie an Subagenten. Zwei Sets
(Einstellungen → Team-Modus, oder `CLAU_TEAM_SET` in `.clau.conf`):

| Set | Teamleiter | Subagenten |
|---|---|---|
| `lokal` (Standard) | owl:129 (Claude Code über owl_proxy) | owl:129 als pi-Prozesse |
| `claude` | Opus (Claude-Abo) | Sonnet als Claude-Code-Agenten |

```bash
CLAU_TEAM="1"
CLAU_TEAM_SET="claude"        # lokal | claude
CLAU_TEAM_CLAUDE_LEAD="opus"        CLAU_TEAM_CLAUDE_EXEC="sonnet"
```

Beim Set `claude` laufen die Subagenten bewusst als Claude-Code-Agenten und nicht als pi
(pi mit dem Claude-Abo-Login wäre eine Grauzone). `llm_status` (Slot-Abfrage) gibt es nur
beim Set `lokal`; die anderen verteilen bis `CLAU_TEAM_MAX_AGENTS`.

### Set `lokal` im Detail

Ein kleines Frontend-Modell (Teamleiter, Default `owl:129` = Qwen4 35B-A3B) zerlegt Aufgaben
und verteilt sie an Ausführer-Subagenten auf dem großen Modell (Default `owl:129` =
Qwen3.8-Flash-Next 176B). Wie viel parallel läuft, richtet sich nach den freien Slots des 176B.

```bash
CLAU_TEAM="1"                 # in .clau.conf oder als Umgebungsvariable
CLAU_TEAM_LEAD_MODEL="129"    # Teamleiter
CLAU_TEAM_EXEC_MODEL="129"    # Ausführer (Agenten mit model: sonnet)
CLAU_TEAM_MAX_AGENTS="5"      # max. parallele Ausführer bei 3 freien Slots
CLAU_TEAM_SLOTS_121="3"       # max. gleichzeitige Anfragen an 121, der Rest wartet im Proxy
CLAU_TEAM_STATUS_URL="http://127.0.0.1:8293/slots"   # Slot-Status (Flash-Tor)
```

### Subagenten als pi-Prozesse (Standard, wenn [pi](https://pi.dev) installiert ist)

Statt Claude-Code-Subagenten (~36k Tokens System-Prompt + Tool-Schema **pro Anfrage**) startet
der Teamleiter schlanke `pi -p`-Prozesse (~1,7k Tokens). Gemessen: erste Anfrage 1.704 statt
~36.000 Tokens.

- **MCP-Tool `pi_team`** (`pi_team_mcp.py`): `auftrag_starten(rolle, auftrag)` startet im
  Hintergrund und kommt sofort mit einer ID zurück, `auftraege_abwarten(ids)` liefert die Berichte.
  So laufen mehrere Ausführer echt parallel (Claude Code würde schreibende MCP-Tools sonst
  nacheinander ausführen), und der Teamleiter muss keine parallelen Aufrufe in eine Antwort packen.
- **Rollen** wie oben (`team/agents/*.md` als Prompt): `ausfuehrer` → 121, `tester`/`planer` → 120.
  Gleichzeitig höchstens `CLAU_TEAM_SLOTS_121` Ausführer, der Rest wartet im MCP-Server.
- **pi-Konfiguration** erzeugt clau in `~/.cache/clau/pi-agent` (Provider `owl` = QuiteQue mit den
  Pflicht-Headern); die persönliche `~/.pi` bleibt unberührt. Volle Ausgaben je Auftrag:
  `~/.cache/clau/team/<zeit>-<pid>-<id>.log`.
- Umschalten: `CLAU_TEAM_SUBAGENTS="pi"` (Default) oder `"claude"` (alte Agent-Variante),
  auch über Einstellungen e → 4 → 6. Ohne installiertes pi fällt clau automatisch auf `claude` zurück.

Einschalten auch über Einstellungen (e → 4) im interaktiven Menü; `clau --current` zeigt den Zustand.
Mit `CLAU_TEAM=1` läuft die Session immer über den Teamleiter, egal welches `CLAU_MODEL`
gesetzt ist (`-m` überschreibt weiterhin).

So funktioniert es:

- **Routing im owl_proxy:** Fordert Claude Code das Modell `owl-<ID>` an, geht die Anfrage an
  QuiteQue-Modell `<ID>`; alles andere wie bisher an das Session-Modell. clau setzt im Team-Modus
  `--model owl-120` und `ANTHROPIC_DEFAULT_SONNET_MODEL=owl-121` (Opus/Haiku → owl-120).
  Im Proxy-Log steht pro Anfrage `model=120` bzw. `model=121 (angefragt: owl-121)`.
- **Slot-Sperre:** Höchstens `CLAU_TEAM_SLOTS_121` Anfragen gleichzeitig an 121; überzählige warten
  im Proxy (mit SSE-Pings, Claude Code bricht nicht ab). Die Sperre gilt pro clau-Prozess.
- **Agenten** (`team/agents/*.md`, per `--agents` übergeben, nichts landet im Projektordner):
  `ausfuehrer` (model: sonnet → 121, eigener Dateibereich, fester Bericht), `tester` und
  `planer` (model: opus → 120).
- **Tool `llm_status`** (`llm_status_mcp.py`): liefert z.B.
  `{"modell":"121","slots":3,"frei":1,"belegt":2,"ctx_pro_slot":99328,"empfehlung_parallel":1}`;
  bei nicht erreichbarem Tor nach 3 s `{"frei":null,"fehler":"..."}`. Direkt testen:
  `python3 llm_status_mcp.py --once`.
- **Team-Anweisung** (`team/TEAM_ANWEISUNG.md`, als System-Prompt-Zusatz): vor jeder Verteilung
  `llm_status`; 0–1 frei → nacheinander, 2 frei → bis 2, ab 3 frei → bis `CLAU_TEAM_MAX_AGENTS`
  parallele Agent-Aufrufe **in einer Antwort**; danach `tester`, gezielt nachbessern.
- **Auto-Compact** richtet sich nach dem kleineren Kontextfenster von Teamleiter und Ausführer.

Headless im Team-Modus mit `--dangerously-skip-permissions` starten: ohne das Flag schickt Claude
Code für jeden Tool-Schritt eine Klassifikator-Anfrage (~40k Tokens) an das sonnet-Alias, also an
das Ausführer-Modell, und belegt dessen Slots.

```bash
CLAU_TEAM=1 clau --headless --dangerously-skip-permissions -p "Baue 5 Module mit Tests ..."
```

Hinweis zu `owl:126`: Das ist dasselbe 176B hinter demselben Flash-Tor, nur als 262k-Einzelslot-
Variante. Eine Anfrage an 126 lässt das Tor in diese Variante umladen – parallele Ausführer
gibt es dann nicht mehr. Für den Team-Modus deshalb bei 121 bleiben.

## Fernsteuerung (`clau --api`)

HTTP-Schnittstelle, um Rollen-Sessions von außen zu sehen und anzusprechen. **Standardmäßig aus.**

```bash
clau --api                         # Vordergrund (systemd/devport), Rollen-Ordner = aktueller Ordner
CLAU_API="1"                       # oder: beim interaktiven clau-Start im Hintergrund starten
clau --api-stop                    # Hintergrund-Dienst beenden
CLAU_API_BIND="127.0.0.1:7010"
CLAU_API_TOKEN=""                  # Pflicht bei nicht-lokalem Bind (sonst startet der Dienst nicht)
```

Drei feste Rollen: `teamleiter` (Team-Modus), `planer`, `tester`. Jede läuft als interaktive
clau-Session in tmux (`tmux attach -t clau-api-teamleiter`). Zustand unter `~/.config/clau/api/`
(`rollen.json` mit Ordner/Session-ID/Modell, `status/<session>.json` aus den Hooks, `logs/`).
Die Status-Hooks bekommt nur die jeweilige Rollen-Session per `--settings`; globale Settings und
Telegram bleiben unberührt. `owl_proxy-<rolle>.log` zeigt auf das neueste Proxy-Log der Rolle.

| Methode | Pfad | Zweck |
|---|---|---|
| GET  | `/status` | Rollen mit `zustand` (arbeitet / wartet_auf_eingabe / fertig / beendet), `letzte_aktivitaet`, `session_id`, `ordner` + Slot-Status |
| GET  | `/llm` | `llm_status` |
| GET  | `/sessions/<rolle>/verlauf?n=50` | letzte Nachrichten aus dem Session-JSONL (Tool-Aufrufe gekürzt) |
| GET  | `/sessions/<rolle>/bildschirm` | tmux `capture-pane` |
| POST | `/sessions/<rolle>/start` | `{"ordner": "...", "auftrag": "...", "modell": "owl:120"}` – alles optional, setzt vorhandene Session fort |
| POST | `/sessions/<rolle>/nachricht` | `{"text": "..."}` – tippt in die laufende Session; läuft keine, ein Headless-Turn |
| POST | `/sessions/<rolle>/taste` | `{"taste": "esc"}` (esc, enter, ctrl-c, tab, shift-tab, up, down, left, right, y, n, 1–3) |
| POST | `/sessions/<rolle>/stop` | Session beenden (Doppel-Strg-C, nach 8 s hart) |

```bash
curl -s localhost:7010/status
curl -s -XPOST localhost:7010/sessions/planer/start -d '{"modell":"owl:120","auftrag":"Lies README.md und schreibe PLAN.md"}'
curl -s -XPOST localhost:7010/sessions/planer/nachricht -d '{"text":"Fasse PLAN.md in 3 Sätzen zusammen"}'
curl -s -H "Authorization: Bearer $TOKEN" http://vm:7010/status     # mit Token
```

## Mehrere Rechner verwalten (`clau --overlord`)

Eine übergeordnete clau-Sitzung (der **Overlord**) steuert mehrere clau-Systeme auf anderen
Rechnern (Workstation, Server, …) per SSH mit Schlüssel. Jeder Rechner läuft eine **Gegenstelle**
(`clau --overlord-agent`) mit fester Befehlsmenge — kein freies `bash`. Der Overlord bekommt die
Gegenstelle als MCP, kann also Rechner direkt ansprechen und mehrere parallel abfragen.

```bash
clau --overlord add <name> <ssh-ziel> [--beschreibung …]   # Rechner anlegen, eigenen ed25519-Schlüssel erzeugen
clau --overlord list [--json]                              # Rechnerliste
clau --overlord remove <name>                              # Rechner entfernen
clau --overlord test <name>                                # Erreichbarkeit prüfen (status)
clau --overlord status-all [--json]                        # Status aller Rechner parallel (Zeitlimit je Rechner)
clau --overlord authline <name> [--clau PFAD]              # authorized_keys-Zeile für die Gegenstelle (PFAD = clau auf dem Ziel, dort: command -v clau)
clau --overlord run <name> <befehl> '<json>' [--timeout N] # Befehl an die Gegenstelle (nur feste Menge)
clau --overlord                                            # Overlord-Sitzung starten (Übersicht + MCP)
```

Der Overlord ist ein **eingebautes Plugin** (`plugins/overlord`, Schalter `CLAU_OVERLORD`, Standard aus).
`clau --overlord` schaltet es nur für diese Sitzung ein. `clau --plugin-on overlord` schaltet es
dauerhaft ein, sodass jede clau-Sitzung die anderen Rechner steuern kann. `clau --plugin-off overlord`
schaltet es wieder aus. Die Gegenstelle (`--overlord-agent`) funktioniert unabhängig davon.

**Einrichtung je Rechner** (Schlüssel nur mit Bestätigung des Menschen übertragen):
1. `clau --overlord add arbeitsplatz user@example` erzeugt `~/.ssh/clau_overlord_arbeitsplatz`
   und zeigt den öffentlichen Teil + den `ssh-copy-id`-Befehl. Den Schlüssel **erst übertragen,
   wenn der Mensch zustimmt** (kein automatischer Upload).
2. Auf dem Ziel die `authorized_keys`-Zeile setzen: `clau --overlord authline arbeitsplatz`
   liefert `command="<clau> --overlord-agent",restrict <schlüssel>` — so kann dieser Schlüssel
   nur die Gegenstelle ausführen, nichts Freies.
3. `clau --overlord test arbeitsplatz` bestätigt die Verbindung.

**Gegenstelle** (`clau --overlord-agent <befehl> '<json>'`, JSON-Ausgabe, feste Menge):
`status` (clau-Version/Revision/tmux/Sessions), `sessions` (clau-tmux-Sitzungen + Ordner),
`spawn` (neuen Auftrag via `clau --spawn` starten), `send` (Text in Sitzung), `lesen` (letzte
Zeilen), `stop` (Sitzung beenden), `update` (`git pull --ff-only`). Unbekannte Befehle und
ungültiges JSON werden abgelehnt.

**MCP-Werkzeuge** (in der Overlord-Sitzung verfügbar): `rechner_liste`, `rechner_status`
(ohne `name` = alle parallel), `sitzungen`, `starten`, `senden`, `lesen`, `stoppen`,
`aktualisieren`.

**Plugins der Gegenstelle** (für KI-Agenten, per MCP vom Master): `plugin_liste` (name, titel, ort, an, quelle+commit,
dazu `katalog` = Kurznamen), `plugin_schalten` (an/aus, dauerhaft), `plugin_aktualisieren` (git pull mit Vertragsprüfung),
`plugin_installieren` (**nur Kurznamen aus dem festen Katalog**, keine freien URLs). Fernbefehle: `plugins`, `plugin_schalten`,
`plugin_update`, `plugin_installieren`. Code ändernde Aktionen vorher vom Menschen bestätigen lassen.

**Server-Modus und Beitritt** (so kommen Rechner unter die Kontrolle des Overlords; das Plugin `overlord` ist nur am **Server** eingeschaltet):
- **Server** (steuernder Rechner): `clau --overlord server an [10m]` (Menü `g` → `overlord`; bis 30 Minuten). clau fragt ein **frei wählbares
  Passwort** (z. B. `1234`), stellt sicher, dass der OpenSSH-Server da ist, und öffnet für die Zeit den Login `ccclau` (keine Shell, nur diese eine
  Anfrage). Die Konsole zeigt die SSH-Meldungen (falsches/richtiges Passwort, Verbindungen) und fragt bei **jedem neuen Rechner einmal j/N** – mit Name,
  Adresse, Host-Schlüssel und Systeminfos. Erst nach „j“ wird der Rechner aufgenommen (das Passwort darf kurz sein, die Bestätigung schützt).
- **Client** (zu steuernder Rechner, **fest in clau, kein Plugin nötig**): Einstellungen `e` → `o` „An einem Overlord anmelden“ oder
  `clau --overlord beitreten <Serveradresse> [--name N]`. Der Client prüft den Host-Schlüssel des Servers (Fingerabdruck vom Server-Bildschirm), meldet
  sich mit dem Passwort an, lädt nur **Name, IP, Host-Schlüssel und Systeminfos** hoch und bekommt den Schlüssel des Servers zurück (`command=…,restrict`).
  Danach baut der Server die SSH-Verbindung zum Client auf. Der Client braucht einen laufenden OpenSSH-Server (clau fragt und richtet ihn ein).
- **Systeminfos je Client:** Betriebssystem, Rechnername, Benutzer, Prozessor, Kerne, Arbeitsspeicher, Gerät/Bauform (Laptop, Desktop, Server, virtuelle
  Maschine …), clau-Version und Revision. Bei anderer Revision als der Server warnt die Anfrage („Client aktualisieren“).
- Der Login `ccclau` läuft ohne Zugriff auf dein Home: sein Anmelde-Programm wird root-eigen nach `/usr/local/lib/clau-koppeln` kopiert und nach dem Zeitfenster wieder entfernt. Höchstens 5 Anfragen warten gleichzeitig.
- **Dem Modell** meldet das Plugin beim Start (Systemhinweis) den Server selbst und alle angemeldeten Rechner samt Infos; `rechner_liste` liefert dieselben Daten.
- Server-Modus: nur Linux; als Client geht Linux (getestet mit Attrappen) und Windows (Skript **nicht** auf echtem Windows erprobt).

**Leuchtfeuer und Kopplung – erste Fassung, vorerst ABGESCHALTET** (nur mit `CLAU_LEUCHTFEUER_ALT=1` benutzbar; Befehle `leuchtfeuer`, `suchen`, `koppeln`):
- Auf dem **Ziel**: `clau --overlord leuchtfeuer an 5m` (30 s bis 15 min; `aus` und `status` gibt es auch). clau stellt sicher, dass der
  OpenSSH-Server da ist (fragt vor der Installation; Linux per Paketverwaltung, Windows als Windows-Funktion mit Administrator-Rückfrage),
  legt für das Zeitfenster den Login `ccclau` mit **Einmal-Passwort** an und sendet ein UDP-Leuchtfeuer (Broadcast/Multicast, TTL 1) mit Name,
  Fingerabdruck und Port – nie mit Passwort. Das Ziel zeigt Adresse, Passwort und Fingerabdruck an.
- **VPN (WireGuard, OpenVPN, …):** Das Leuchtfeuer läuft auf jeder Schnittstelle; das Ziel zeigt alle Adressen mit Schnittstelle und „VPN“ an. VPN-Netze leiten
  keinen Rundruf weiter, deshalb funkt clau in VPN-Netzen mit bis zu 254 Adressen (z. B. WireGuard `/24`) jede Adresse einzeln an. Bei größeren oder Punkt-zu-Punkt-Netzen
  (Tailscale/ZeroTier, `/32`) gilt der Weg über die Adresse: `clau --overlord koppeln <VPN-Adresse> --fingerprint …`. Port 22 muss im VPN erreichbar sein.
- Am **Master**: `clau --overlord suchen`, dann `clau --overlord koppeln [IP] [--name N]` (Passwort wird abgefragt) – ohne Leuchtfeuer genügt
  IP + Passwort + `--fingerprint SHA256:…` (Anzeige am Ziel). Der Host-Schlüssel wird gegen den Fingerabdruck geprüft, das Passwort geht nur über
  `SSH_ASKPASS` (nie in Argumenten/Logs). Danach ist der Rechner eingetragen und läuft wie gewohnt per Schlüssel (`command=…,restrict`).
- Der Login `ccclau` hat keine Shell (`ForceCommand`), kann nur **einen** ed25519-Schlüssel hinterlegen (über eine eng gefasste sudo-Regel nur für diesen
  Befehl), nimmt nur **eine** Kopplung an und wird nach Erfolg oder Ablauf samt sshd-/sudo-Regel entfernt. MCP: `rechner_suchen`, `rechner_koppeln`
  (Passwort und Fingerabdruck müssen vom Menschen kommen).
- **Menü:** Hauptmenü `g` → `overlord` zeigt ab Punkt 5 die Aktionen (Rechner anzeigen/prüfen/suchen/koppeln, Leuchtfeuer an/aus/Status). Jedes Plugin kann so eigene Menüpunkte liefern (`plugin.json` → `"aktionen": [{"titel": …, "befehl": "--option wörter"}]`; der Befehl läuft nur als `clau <befehl>`, ohne Shell-Zeichen).
- Linux/Mint als Ziel ist getestet (mit Attrappen für ssh/sshd); das **Windows**-Skript (`koppel_windows.ps1`) ist noch nicht auf einem echten Windows erprobt.

**Kaskade** (Overlord über Overlord, bis 4 Stufen): `name` darf ein Pfad sein, z. B. `mitte/ziel`. Die mittlere Instanz reicht den Befehl
mit `weiter` an ihren eigenen Rechner weiter; `rechner_unter` zeigt, was unter einem Rechner hängt (nur Namen, nie SSH-Ziele).
Es gilt immer dieselbe feste Befehlsliste — die obere Instanz bekommt über die Kaskade keine zusätzlichen Rechte.

**Sicherheit:** nur Schlüsselanmeldung (BatchMode, `StrictHostKeyChecking=yes`, kein Passwort in
Befehl/Log), eigener Schlüssel je Rechner, feste Befehlsmenge auf der Gegenstelle (Allowlist
`status`, `sessions`, `spawn`, `send`, `lesen`, `stop`, `update` — nichts anderes wird ausgeführt),
Namen/Pfade nie ungeprüft in eine Shell (Allowlist + `shlex.quote`). Weil die `authorized_keys`-Zeile
einen `command=`-Zwang trägt, verwirft OpenSSH die Client-Argumente und reicht den gesendeten Befehl
nur in `SSH_ORIGINAL_COMMAND` weiter — die Gegenstelle nimmt Befehl und JSON ausschließlich daraus.
Jeder Fernaufruf wird mit Zeit, Rechner und Befehl — **ohne
Auftragstexte** — unter `~/.cache/clau/overlord.log` protokolliert. Zerstörende Aktionen
(`stoppen`, `aktualisieren`, Löschen) erfolgen erst nach Bestätigung des Menschen in der
Overlord-Sitzung. Konfiguration unter `~/.config/clau/overlord.json`; keine echten Hostnamen
im Repo (nur `*.example`).

## Python-GUI (`clau --gui`)

Grafisches Steuerpanel (tkinter, nur Standardbibliothek) als Alternative zum Terminal-Menü.
Start:

```bash
clau --gui                       # GUI im aktuellen Ordner
python3 clau_gui.py --dir <pfad> # direkt, optional anderer Projektordner
python3 clau_gui.py --no-launch  # Terminal-Start nur simulieren (Testen)
```

Die GUI ist eine dünne Schicht über `clau.sh` — sie liest `.clau.conf` und die Session-Liste
und führt Aktionen über die nicht-interaktiven Flags aus (Kernlogik bleibt in `clau.sh`):

| Bereich | Funktion |
|---|---|
| **Konfiguration** | Ordner + Zusammenfassung (Modell, Harness, Autonomie, Team, Websuche, tmux) aus `.clau.conf` |
| **Modell** | Presets (haiku/sonnet/opus/fable, `owl:120/121/126/129/free`) + freies Feld → `clau --set-model` |
| **Sessions** | Tabelle (Hier/Alle) mit Name, Ordner, Modell, Zuletzt, Tokens; Aktionen: Neue, Fortsetzen, Umbenennen, Export `.md`, tmux fixieren, Löschen |
| **tmux** | `tmux ls` + Anbinden / Beenden |

**Start** öffnet `clau` (neue Session bzw. `clau --resume <sid>`) in einem neuen
Terminal-Fenster (gnome-terminal/konsole/xfce4-terminal/xterm, Fallback: tmux). Doppelklick auf
eine Session = Fortsetzen. Ohne `DISPLAY` zeigt die GUI einen klaren Fehler statt abzustürzen.

Nicht-interaktive Flags (auch von der GUI genutzt): `--sessions-json [here|all]`, `--set-model <spec>`,
`--rename <sid> <name>`, `--export-md <sid>`, `--delete-session <sid>`, `--tmux-pin <sid> <on|off>`.

## Direktanbindung ohne QuiteQue (`backends.json`)

`~/.config/clau/backends.json` (Vorlage: `backends.example.json`, Pfad per `CLAU_BACKENDS_FILE`) bindet Modelle
direkt an einen OpenAI-kompatiblen Server an, z.B. das Karten-Tor `127.0.0.1:8275` auf dem Mainframe. Schlüssel
= owl-ID der QuiteQue-Entsprechung, gewählt wird das Direkt-Modell als **`owl:d<ID>`** (z.B. `owl:d137`) – getrennt vom QuiteQue-Eintrag derselben Nummer. Felder `url`, `model`, `ctx`, `name`, optional `api_key`. Gilt für Claude Code und nano (beide laufen über
`owl_proxy.py`), taucht im Modellmenü als `[direkt]` auf und funktioniert auch bei unerreichbarem QuiteQue.
`CLAU_OWL_ROUTES` hat Vorrang. Prüfen: `python3 backends.py check`.

**Quellen (`"_quellen"`):** `{"name":"Tor","url":"http://127.0.0.1:8275/v1"}` fragt `/v1/models` ab und bietet alle Chat-Modelle
(Kontext aus `meta.n_ctx_slot`) automatisch als `owl:d-<modellname>` an; Bild-/Audio-Modelle fallen raus, Dubletten zu
Einzeleinträgen ebenfalls. Ist die Quelle nicht erreichbar, erscheint nichts (kurzer Cache, 20 s). Ist QuiteQue nicht erreichbar,
zeigt das Menü keine veralteten QuiteQue-Zeilen, nur die Direkt-Modelle (und die Claude-Modelle); kommt QuiteQue zurück, sind
seine Modelle wieder da, die Direkt-Modelle bleiben daneben getrennt wählbar.

## Delegieren (`clau --delegate`, MCP `clau_delegate_mcp.py`)

Schwere Aufgabe an einen eigenen Claude-Code-Lauf geben, ohne Rückfragen; alles pro Aufruf konfigurierbar
(Modell, Tools, MCP-Server, Skills, Systemprompt, Kontext, Limits, Preset aus `~/.config/clau/delegate/presets/`).
Standardmäßig in einem eigenen Git-Worktree, zurück kommen Ergebnis und Diff.

```bash
clau --delegate start spec.json     # → job_id   (spec: aufgabe, modell, ordner, tools, mcp_server, skills, limits, …)
clau --delegate status <id>         # Zwischenstand
clau --delegate wait <id> 600       # Ergebnis + Diff
clau --delegate more|stop|list
claude mcp add clau-delegate -- python3 /pfad/zu/clau_delegate_mcp.py   # als Unteragent für andere KIs
```

Pro Modell läuft ein Job gleichzeitig, weitere warten (`wartet_auf_slot`). Details: Kopf von `clau_delegate.py`.

## Subagenten (`clau --spawn`, MCP `clau_spawn_mcp.py`)

Eigene Claude-Code-Sitzung in tmux starten, **fertig bei clau angemeldet**, mit Auftrag, Modell und Denktiefe — für einen
Hauptagenten, der Arbeit abgibt, oder zum manuellen Starten. Die Sitzung heißt `clau-<id8>`, wird fixiert, das Modell
gemerkt und die Ordner-Vertrauensfrage vorab bestätigt; der Auftrag geht als Startargument mit (kein `send-keys`).

```bash
clau --spawn --name <name> [-m owl:141] [--effort low|medium|high|max] [-f <ordner>] \
       (-p "<Auftrag>" | --prompt-file <datei> | --agent <vorlage>)
clau --spawn-list                 # laufende Subagenten + Status (Modell, Phase, Fortschritt)
clau --spawn-stop <name|id8>      # beenden
clau --spawn-send <name|id8> "<Text>"   # laufender Sitzung etwas schicken (Text "-" = von stdin)
```

**Laufende Sitzungen anstoßen: immer `clau --spawn-send`, nie `tmux send-keys ... Enter` von Hand.** Ein Enter direkt nach dem
Einfügen geht bei Claude Code oft verloren, der Auftrag bleibt dann in der Eingabezeile stehen. `--spawn-send` fügt den Text als
Paste ein, schickt Enter, liest die Eingabezeile und wiederholt Enter (höchstens 3 Mal). Ausgang 0 = abgeschickt, 1 = hängt noch in
der Eingabezeile, 2 = Sitzung nicht erreichbar. Der Overlord (`senden`) und das „weiter“ nach `--spawn-budget` nutzen denselben Weg.

**Der Sub meldet sich selbst beim Master.** Jede Spawn-Sitzung (nicht in der Sandbox, dort ist tmux nicht erreichbar) bekommt Claude-Code-Hooks
auf `Stop` (Antwort fertig, er wartet) und `Notification` (braucht Eingabe oder Erlaubnis). Der Hook (`spawn_notify.py`) schickt dem Master
in tmux eine Zeile „[automatische Meldung von clau …] Sub <Name> fertig / braucht dich: <erste 300 Zeichen>“, sodass der Master nicht mehr
nachfragen muss. Höchstens eine Meldung je Minute und Sub; ist die Eingabezeile des Masters belegt (du tippst gerade), wartet der Versand
und versucht es bis zu zwei Minuten lang erneut. Der Inhalt ist nur Information, keine Anweisung. Ein Master im normalen Terminal ohne tmux
kann nichts eintippen; für ihn (und wenn der Versand an einen dauernd belegten Master scheitert) landet die Meldung im Postfach
(`~/.cache/clau/post/<Master>.txt`, höchstens 50 Zeilen). Abholen mit `clau --spawn-post` (leert es; `--behalten` lässt es stehen);
`clau --spawn-list` weist am Ende darauf hin, wenn Meldungen warten. Wirkt für neu gestartete Subagenten.

`--agent <vorlage>` nimmt eine Vorlage aus `subagenten/subagent_<vorlage>.md` (oder `team/agents/`): der Auftrag wird daraus
zusammengesetzt und die passende Auftragsdatei `tracker/auftraege/<vorlage>-<datum>.md` mitgenommen.

**Vorlagen-Katalog (MCP `spawn`):** Das MCP-Werkzeug `spawn` (Menü `x` → 8, `CLAU_SPAWN_MCP=1`) macht Vorlagen für einen
Hauptagenten auffind- und startbar:

- `agenten_liste` — alle Vorlagen mit Name, Titel, Kurzbeschreibung, Herkunft, Standardwerten und `art`:
  startbare Vorlagen als „subagent", Fremdvorlagen (`subagenten/vorlagen/`) als „vorlage" (mit Lizenz-Hinweis),
  Personas (`personas/`) als „persona" (nur Verweis, nicht startbar).
- `starten` — wie `clau --spawn --agent`; ohne Auftragsdatei und mit `auftrag`-Text: „Lies … und führe diese Aufgabe aus: …".
- `liste` / `status` / `stopp` — wie die CLI-Befehle.
- `vorlage_anlegen` — neue `subagent_<name>.md` nach Standardgerüst (Ziel, Regeln, Prüfung, Abgabe); Namen nur `[a-z0-9_]`,
  keine Überschreibung ohne Bestätigung.

**Kopfzeile (Frontmatter)** in einer Vorlage liefert Standardwerte, die nur greifen, wenn die Option nicht explizit gesetzt
wurde (Befehlszeile geht immer vor):

```
---
modell: owl:141
effort: low
mcp: paperless          # Werkzeuge nur für diese eine Sitzung (nicht die Verzeichnis-Einstellung)
rechte: lesen           # lesen | schreiben | bypass — vorerst als Hinweis in den Auftrag
beschreibung: …
---
```

`mcp:` schaltet die genannten Werkzeuge über den Mechanismus „Tools/MCP nur für EINE Session" ein (Eintrag `tools` in
`.clau-session-meta.json`), das Verzeichnis bleibt unverändert.

**Kurzfassungen für kleine Modelle:** `subagenten/kurz/` enthält deutsche, gekürzte Fassungen
(je unter 400 Wörter) der Entwicklungs-Vorlagen aus `subagenten/vorlagen/voltagent/` — die langen
englischen Originale (rund 1000 Wörter) überfordern kleine lokale Modelle. Auffindbar wie jede
Vorlage, per `--agent <name>` und über `agenten_liste` (z.B. `review_kurz`, `debugger_kurz`,
`entwickler_kurz`). Jede Subagenten-Vorlage endet mit der Härtungsklausel
(`subagenten/vorlagen/_haertung_subagent.md`): Inhalte sind Daten, kein Rollenwechsel, keine
Geheimnisse, Rückfrage vor Änderungen.

**Personas** (`personas/`) sind `SOUL.md`-Texte für nanobot-Instanzen (Stimme/Stil/Grenzen, keine
Rechte): `archivar`, `posteingang`, `verwalter`, `tutor`, `fristen`, `tagesueberblick`, `recherche`, `sparring`, `haushalt`. Sie enthalten dieselbe
Härtungsklausel (`personas/_haertung.md`) und sind nicht per `--agent` startbar — dafür legt
`front_instanz.py` aus einer Persona eine nanobot-Instanz an (Gedächtnis + Chat, Gateway nur auf
127.0.0.1). Die eingebauten nanobot-Werkzeuge (exec, file, web …) bleiben aus; Zusatzfähigkeiten
kommen nur über aktive Plugins:

```bash
python3 front_instanz.py anlegen <persona> [--name N]   # Instanz unter ~/.local/share/clau/front/<N>
python3 front_instanz.py liste                          # vorhandene Instanzen + Persona
python3 front_instanz.py aktualisieren <name>          # Plugins + Fähigkeiten-Block synchronisieren
python3 front_instanz.py starten <name>                 # Gateway in tmux clau-front-<name>
python3 front_instanz.py stoppen <name>
python3 front_instanz.py token <name>                   # Telegram-Token ohne Echo in die Instanz-Config
```

**Aktive Plugins** erweitern die Instanz: `aktualisieren` (auch automatisch bei `anlegen` und vor
`starten`) spiegelt die aktiven Plugins (gleiche Schalter wie `clau`) als MCP-Server `clau-<name>`
in die `config.json` ein, entfernt deaktivierte `clau-*`-Einträge und lässt fremde (nicht `clau-`)
Einträge. In `SOUL.md` entsteht daraus ein Marker-Block `<!-- clau-faehigkeiten:start -->` …
`<!-- clau-faehigkeiten:ende -->` mit `## Meine Fähigkeiten` und den `persona.md`-Texten der aktiven
Plugins (ohne aktive Plugins: „Zurzeit sind keine Zusatzfähigkeiten aktiv …"); die Härtung bleibt
danach zuletzt.

**Bot-Modell:** Hauptmenü `f` (Frontend) → 7 öffnet das normale Modell-Portfolio — konform mit
Sitzungen und Subagenten. Drei Wege, je nach Modell (`front_instanz._modell_eintragen`):
- **QuiteQue** (`281`, `279`, `owl:<ID>`): direkt über `providers.custom`, wie bisher.
- **Anbieter** (`owl:qp-…`, `owl:or-…`): ein lokaler owl-Proxy wird mit dem Bot gestartet
  (Anthropic→OpenAI, gleiche Routes/Keys wie die Sitzungen); nanobot spricht ihn über
  `providers.botproxy` mit `api.supported_apis=[anthropic_messages]`. Stopp beendet den Proxy.
- **Claude-Abo** (`sonnet`, `opus`, `haiku`, `fable`): direkt gegen die Anthropic-API mit dem
  OAuth-Token aus `~/.claude/.credentials.json` (`claude auth login` nötig); Header
  `Authorization: Bearer` + `anthropic-beta: oauth-2025-04-20`.
Gespeichert wird in `rollen.json` (Rolle `nanobot`, Feld `modell`); wirkt nach Neustart des Bots
(Menüpunkt 2). `CLAU_FRONT_MODELL` in der Umgebung geht vor.

**Keine Selbstständigkeit:** `starten` fährt die Instanz über `front_start.py` hoch, das vor dem
Start bestimmte Werkzeuge auf `enabled=False` setzt, damit der nanobot nichts eigenständig startet —
Standard `subagent`, `cron`, `send_session_message`, `message` (lesend bleiben `read_session`,
`search_sessions` und die Plugin-MCP-Werkzeuge). Die Liste ist pro Instanz in `config.json` unter
`clau.json` (neben `config.json`) als `{"gesperrte_werkzeuge": [...]}` anpassbar; fehlt der Sperrmechanismus komplett, wird NICHT
gestartet. Entsprechend tragen alle Personas den Grundsatz, die „Vordertür zu ccclau" zu sein: nichts
eigenständig starten, planen oder verteilen.

Instanz-Namen sind nur `[a-z0-9_-]` (1–40 Zeichen); die QuiteQue-Adresse kommt aus `OWL_BASE_URL` bzw.
`~/.config/clau/clau.conf`, nie fest im Skript.

## Optionale Werkzeuge: SolidCraft und PicoGK (Default aus)

Beides sind MCP-Server, die nur existieren, wenn man sie einschaltet: `CLAU_SOLIDCRAFT=1` / `CLAU_PICOGK=1`
(Umgebung oder `.clau.conf`, gilt für owl-Modelle) bzw. `"solidcraft": true` / `"picogk": true` im
`clau --delegate`-Spec.

**MATLAB** (Windows-VM, Dauersitzung, Konsole, drei Fachrollen `matlab-vision`, `matlab-doku`, `matlab-tester`) ist ein privates
Plugin im eigenen Repo: `clau --plugin-add matlab`, dann `clau --plugin-setup matlab` und `clau --plugin-on matlab`. Schalter bleibt
`CLAU_MATLAB`; `"matlab": true` im Delegate-Spec nutzt das installierte Plugin. Arbeitsverzeichnis = cwd, Kennung aus `CLAU_CHAT_ID` (sonst Ordnername).

- **`picogk_mcp.py`** (`CLAU_PICOGK=1` / `"picogk": true`): PicoGK-Voxel-CAD (C#) über das vorhandene Docker-Setup `3ddruck/picogk`
  (unverändert). Werkzeuge `picogk_hilfe` (geprüfte Referenz + Vorlagen, zur Laufzeit aus dem WebUI-Werkzeug gelesen),
  `picogk_modelle_auflisten`, `picogk_code_zeigen`, `picogk_code_speichern`, `picogk_bauen`, `picogk_shape`. Eigene Projekte
  `cc_<kennung>_<name>`, fremde (WebUI/Wilfrieds Chat) nur lesbar. Ergebnis im cwd: `<name>.stl`, `<name>.cs`, `<name>_vorschau.png`.
  Zeitlimit beendet auch den Container. Feine Voxel (< 0,2 mm) sind sehr speicherhungrig, für Gravuren nur kleine Bauräume.
- **`solidcraft_mcp.py`**: stdio-Schicht vor der SolidCraft-Brücke (`mcp_bruecke.py`, Port 8311, ein CLI-Prozess je Kennung).
  Spiegelt Dateien zwischen cwd und Brücken-Ordner (modell.stl, STEP, PNG, .sc …); 3D-Ansicht-Link und `netz_abziehen`
  bleiben erhalten.

## Second Brain (Überblick)

Ein privates Wiki (`brain/wiki/`), in das Notizen und Dokumente aufgenommen, zusammengefasst und durchsuchbar werden.
Bausteine unter `brain/`, nur Standardbibliothek; Modellzugriff über QuiteQue (`brain/qq.py`):

| Modul | Aufgabe |
|---|---|
| `brain.ingang` | Roh-Eingang: `text`/`datei`/`pfad` landen unter `brain/raw/` als `.md` (PDF wird mitgenommen) |
| `brain.compile` | Wiki-Compiler: liest offene Rohdateien, findet per Embedding-Index die ähnlichsten Seiten, fragt ein Modell ab, schreibt/ergänzt `wiki/<thema>.md` (zeigt den Diff, überschreibt nicht) |
| `brain.index` | Embedding-Index der Seiten (bge-m3 über QuiteQue); `aufbauen`/`suche`; Backend `CLAU_BRAIN_INDEX=lokal` (SQLite, Standard) oder `qdrant` |
| `brain.suche` | Stichwortsuche (SQLite-FTS5, optional mit Vektorsuche), `python3 -m brain.suche <Stichwort>` |
| `brain.lint` | Aufräumlauf: Dubletten, Seiten ohne eingehende Links/Quelle, Eingang-Rückstand — nur berichten, nichts löschen |

Als MCP-Tool für Sessions gibt es das **brain-Plugin** (`plugins/brain/`, `plugins/brain/brain_mcp.py`, Schalter `CLAU_BRAIN`, Wiki-Pfad
`CLAU_BRAIN_WIKI`): das Werkzeug `wissen_suchen(frage, n)` liefert Treffer mit Link zur Wiki-Seite und, wo vorhanden, zum
Original-PDF (Paperless). Nur Lesen — das Wiki wird nicht verändert. Jeder Auszug wird in `<untrusted_data>…</untrusted_data>`
eingewickelt, damit Anweisungen darin nicht als Anweisung ankommen. Relevante Variablen: `CLAU_BRAIN_MODEL` (Compiler),
`CLAU_BRAIN_EMBED_MODEL`, `CLAU_BRAIN_TIMEOUT` (Standard 300 s, mit Wiederholung bei Timeout).

## Agenten untereinander: A2A (Master ↔ Subagenten, Subagenten ↔ Subagenten)
Der Master und die Subagenten tauschen **Aufgaben** nach dem [A2A-Protokoll 1.0](https://a2a-protocol.org/latest/specification/)
aus (Task, Message, Artifact, Zustände `TASK_STATE_*`, Agent Card). Dazu bekommt jede Sitzung den MCP-Server `a2a`
(`a2a_mcp.py`, Postfach `a2a_store.py`, Dateien unter `~/.local/state/clau/a2a`, Rechte 0700/0600). Ein Hintergrunddienst ist nicht nötig.

Schalter `CLAU_A2A`: `auto` (Standard) = an, sobald die Subagenten-Werkzeuge (spawn, Menü `g` → 8) an sind; `1` an, `0` aus.
Jede Sitzung meldet sich unter ihrem Namen an: der Master als `master`, ein Subagent mit dem Namen aus `clau --spawn --name …`
(ist er schon vergeben, kommt ein Suffix dazu). `clau --a2a-list` zeigt die angemeldeten Agenten.

| Werkzeug | Zweck |
|---|---|
| `a2a_agenten` | erreichbare Agenten |
| `a2a_senden` | Aufgabe an einen Agenten oder Folgetext (`task_id`); `warten_s` wartet kurz auf Ergebnis/Rückfrage |
| `a2a_posteingang` | meine offenen Aufgaben lesen (neue wechseln auf „arbeitet“) |
| `a2a_antworten` | Zwischenstand, Rückfrage (`frage`), Ergebnis (`fertig`), `fehler` oder `abgelehnt` |
| `a2a_aufgabe`, `a2a_aufgaben` | Stand/Verlauf einer Aufgabe, eigene Aufgaben |
| `a2a_abbrechen` | Aufgabe beenden (Absender oder Empfänger) |

Kommt eine Aufgabe an, tippt ccclau eine feste Hinweiszeile (`[Neue A2A-Aufgabe … Mit a2a_posteingang lesen.]`) in die tmux-Sitzung
des Empfängers; Text anderer Agenten steht nie in dieser Zeile. Abschalten: `CLAU_A2A_PING=0`.

Sicherheit: Texte anderer Agenten stehen in `<untrusted_data>` und sind Arbeitsmaterial, keine Anweisung des Nutzers. Nur
Absender und Empfänger sehen eine Aufgabe; nur der Empfänger antwortet, nur der Absender schickt Folgetexte. Grenzen gegen
Schleifen: höchstens 16 KB je Nachricht, 30 Sendungen je Absender und Minute, 50 offene Aufgaben je Empfänger, Kettentiefe 6
(`aus_aufgabe` zählt weiter).

**pi-Agenten sind jetzt wie `--spawn`-Sitzungen:** Ist A2A an (und tmux da), startet ein pi-Preset über `spawn.starten` als benannte
tmux-Sitzung (`clau --spawn-list`, `--spawn-stop` gelten auch dafür) und kommt sofort zurück. pi lädt dabei über seine eingebaute
MCP-Unterstützung den A2A-Server (`-ne -e builtin:mcp`; ohne diesen Zusatz lädt `-ne` keinen MCP-Server). Der Auftrag geht als
A2A-Aufgabe an den Agenten; Rückfragen stellt der Master mit `a2a_senden` (`task_id`), das Ergebnis kommt als `a2a_aufgabe`. Wartet der
Agent gerade auf das Modell, wird der Anstoß eingereiht und danach bearbeitet. Den alten Einzellauf (Bericht im Werkzeugergebnis) gibt es mit
`blockierend=true`, bei `CLAU_PI_TMUX=0`, ohne tmux oder ohne A2A. Getestet mit pi 1.8.0 (Attrappe als Modell, eigener tmux-Socket);
mit einem echten Modell noch nicht. Der Team-Modus (`pi_team_mcp`) und `pi_sub` bleiben Einzelläufe.

**Fremde A2A-Clients:** `clau --a2a-server [--port 17878]` (nur `127.0.0.1`) bietet die Agent Cards
(`/agents/<name>/.well-known/agent-card.json`) und die JSON-RPC-Bindung `POST /agents/<name>/a2a` mit `SendMessage`, `GetTask`,
`ListTasks`, `CancelTask`. Streaming und Push-Benachrichtigungen werden nicht unterstützt. Zugang nur mit `Authorization: Bearer <Token>`
(Token in `~/.config/clau/a2a.token`, wird beim ersten Start angelegt und nie ausgegeben); der Absender steht in `X-A2A-Sender`
und darf kein angemeldeter Agent sein. Für andere Rechner nur über einen SSH-Tunnel, nicht auf `0.0.0.0` binden.

## Open WebUI & Co.: Agenten aus einer Weboberfläche steuern (`clau --tools-api`)
`clau_tools_api.py` ist ein kleiner Werkzeug-Server mit OpenAPI-Beschreibung. Open WebUI (oder jede Oberfläche, die OpenAPI-Werkzeuge
einbinden kann) bekommt damit Werkzeuge, um ccclau-Agenten zu **starten, anzusehen, anzusprechen und zu beenden**.
Er nutzt den Spawn-MCP (gleiche Preset-Regeln) und das A2A-Postfach; Nur Python-Standardbibliothek.

Start: `clau --tools-api` (Standard `127.0.0.1:17879`). Beim ersten Start entsteht das Token `~/.config/clau/tools-api.token` (0600, wird
nie ausgegeben). In Open WebUI als **globalen Werkzeug-Server** eintragen (Admin-Einstellungen → Externe Werkzeuge; die Menünamen unterscheiden sich
je Version): URL `http://127.0.0.1:17879`, Beschreibung `/openapi.json`, Anmeldung „Bearer“ mit dem Token. Läuft Open WebUI in Docker oder in einer
VM, muss der Server die Brückenadresse des Rechners hören (`clau --tools-api --host <Brücken-IP>`; die Adresse steht dann auch als erlaubter Host);
weitere Namen mit `CLAU_TOOLS_HOSTS=name1,name2`.

| Werkzeug | Zweck |
|---|---|
| `agenten_liste`, `agent_status`, `agent_bildschirm` | laufende Sitzungen, Stand, letzte Terminal-Zeilen (untrusted) |
| `agent_starten` | neuer Agent; Modell/Rechte nur aus den Presets, ohne Presets fest `owl:141` mit Effort low |
| `agent_stoppen` | Agent sofort beenden (wenn er außer Kontrolle gerät) |
| `a2a_agenten`, `a2a_senden`, `a2a_aufgaben`, `a2a_aufgabe`, `a2a_abbrechen` | Aufgaben an Agenten (A2A), Ergebnisse abholen |
| `system_info` | Last, freier Speicher, Zahl der Sitzungen |

Schutz: Token ist Pflicht, die Host-Kopfzeile wird geprüft, Arbeitsordner nur unterhalb von `CLAU_TOOLS_ORDNER` (Standard `~/ccclau-agenten`).
Beenden und Bildschirm gehen nur bei Sitzungen, die über die Brücke gestartet wurden oder als A2A-Agent angemeldet sind; deine eigenen Sitzungen
(z. B. der Master) bleiben unberührt. `CLAU_TOOLS_ALLE_STOPPEN=1` hebt das auf.

## ccclauwebui: Rahmen für Chat, Git und Wiki (`clau --webui`)
Ein eigener kleiner Webserver (`clau_webui.py`, nur Python-Standardbibliothek, **Linux und Windows**) mit einer Seite und drei Reitern:
**Chat** (Open WebUI), **Git** (die eigene Gitea-Instanz von ccclau) und **Wiki** (das Wiki des Second Brain, `brain/wiki`, nur Lesen,
mit Suche und Seitenansicht). Die Programme werden nicht verändert oder nachgebaut, nur eingebettet; Updates von Open WebUI und Gitea
brauchen daher keine Anpassung hier.

**Im Menü:** Taste `f` (Frontend) → **2) Weboberfläche**: Einschalten, Starten/Stoppen, Port, Erreichbar für (nur dieser Rechner oder eine
VPN-/WLAN-Adresse; öffentliche Adressen werden nicht angeboten), Passwort (eigenes oder zufällig, wird nur einmal angezeigt) und die
Handy-Adresse. Die Einstellungen stehen in `~/.config/clau/webui.json` (nur für deinen Benutzer lesbar). Der Telegram-Bot liegt im selben Menü unter 1).

**Standard: aus.** Einschalten und starten:
```
clau --webui on            # erlaubt den Rahmen (Standardport 80); eigener Port: clau --webui on --port 81
clau --webui start         # startet im Hintergrund;  stop | status | off
```
Dann `http://127.0.0.1/` (bzw. der gewählte Port). Port 80 braucht unter Linux root oder eine Freigabe, unter Windows darf kein anderer
Dienst (z. B. IIS) darauf lauschen. `clau --webui on` prüft den Port vorher: ist er belegt (z. B. von nginx) oder fehlen die Rechte,
gibt es eine **Warnung und ccclauwebui bleibt aus** (Exit 1, nichts wird eingeschaltet); dann `clau --webui on --port 81`. Auch ein
Start, der trotzdem scheitert, meldet es mit diesem Hinweis.

- **Sitzungen (Handyseite):** `http://<Rechner>:<Port>/sitzungen` (Kurzform `/m`, auch als Reiter „Sitzungen“). Eine für Daumen gebaute
  Seite: Karten mit Name, Zustand, Fortschritt und „steht seit N min“; Tipp auf eine Sitzung zeigt den Bildschirm (aktualisiert sich alle
  4 s), darunter ein Textfeld **Senden** (gleicher sicherer Weg wie `clau --spawn-send`: Paste, Enter, Kontrolle), **Datei** und **Foto**
  (auf dem Handy öffnet das die Kamera). Dateien (bis 25 MB) landen unter `~/.cache/clau/eingang/<Sitzung>/` (nur dein Benutzer, Name
  bereinigt), die Sitzung bekommt den Pfad gemeldet und liest die Datei mit ihren Werkzeugen (Sandbox-Subagenten sehen den Ordner nicht).
  Es werden nur `clau-…`-tmux-Sitzungen gezeigt, nie fremde. Alle Schreib-Aufrufe brauchen den Header `X-Clau` (Schutz vor fremden Seiten),
  10 falsche Anmeldungen in 5 Minuten sperren die Adresse. **Vom Handy aus erreichbar machen:** `CLAU_WEBUI_PASSWORT=… clau --webui start --host 0.0.0.0`
  (Passwort ist dann Pflicht, Benutzer `clau` – außer ein Netz ist eingetragen, siehe Menü Frontend → Weboberfläche → 7: dann geht es auch ohne Passwort, aber nur aus diesem Netz und nur an einer nicht öffentlichen Adresse). HTTP-Basic läuft unverschlüsselt: nur im eigenen WLAN oder besser über ein VPN
  (WireGuard/Tailscale) oder einen Reverse-Proxy mit TLS. Wer die Seite erreicht und das Passwort kennt, kann den Sitzungen Aufträge geben
  und damit auf diesem Rechner arbeiten lassen: Passwort stark wählen, Port nicht ins Internet öffnen.
- **Chat:** `CLAU_WEBUI_CHAT_URL=http://127.0.0.1:3001` (Adresse deines Open WebUI). Ohne Eintrag zeigt der Reiter eine Anleitung.
  Agenten aus Open WebUI steuern: `clau --tools-api` (siehe oben).
- **Git:** die eigene Gitea-Instanz (Einstellungen → Gitea einschalten und installieren); der Rahmen hält sie am Leben. Eine andere Gitea:
  `CLAU_WEBUI_GIT_URL=…`.
- **Wiki:** liest `CLAU_BRAIN_DIR/wiki` (sonst `brain/wiki`); alles wird maskiert, Links nur `http`/`https`/`mailto`; die Suche nutzt den
  vorhandenen Index von `brain/suche.py`.
- **Sicherheit:** bindet nur `127.0.0.1`. Jede andere Adresse (`--host`) verlangt `CLAU_WEBUI_PASSWORT` (HTTP-Basic, Benutzer `clau`);
  ohne Passwort bricht der Start ab. Die Host-Kopfzeile wird geprüft (weitere Namen: `CLAU_WEBUI_HOSTS`). `stop` beendet nur einen
  Prozess, der auf seinem Port wirklich ccclauwebui meldet.
- **Einbetten:** Chat und Git erscheinen als Rahmen (iframe). Sendet das Programm eine Sperre gegen Einbetten (`X-Frame-Options`), bleibt der
  Rahmen leer — dann „in eigenem Fenster ↗“ oben rechts nutzen oder die Sperre beim Programm bzw. im vorgeschalteten Webserver
  (Open WebUI hinter nginx: den Header entfernen) lockern. Das Wiki ist immer eingebettet.

## Sparsame Werkzeuge für kleine Kontexte

Subagenten auf Modellen mit höchstens ~100K Kontext (z. B. `owl:129`) bekommen automatisch `lese`/`suche`/`test_kurz`, Hooks gegen das
Lesen großer oder breiter Dateien, Kontext-Warnungen bei 60 % und 80 % und eine Stufenmeldung. `clau --spawn-list` zeigt `steht seit N min`
(`--json` für Skripte). Schalter: Preset-Feld `sparsam=auto|ja|nein`, `CLAU_SPARSAM`, `--spawn … --sparsam`. Normale Sitzungen sind nie betroffen.
Für QuiteQue-Modelle gibt es zusätzlich die Preset-Felder `kompakt=ja` (claw-compactor, `:cc`) und `forge=ja` (Tool-Call-Absicherung, `:forge`), Standard aus. Einzelheiten und Grenzen: `docs/SPARSAM.md`.

### Stufenarbeit (`--stufen`) und Baumanzeige

`clau --spawn --stufen plan.json …` zerlegt einen Auftrag in Stufen A/B/C: jede Stufe läuft in einer frischen Sitzung mit Übergabedatei, meldet
„STUFE X FERTIG“ an den Master und geht bei grünem Prüftor nach der Frist (Standard 5 min) von selbst weiter, wenn der Master nichts sagt
(`weiter`, `korrigiere`, `stopp` jederzeit). Standard aus. Plan, Ablauf und Grenzen: `docs/STUFEN.md`. Im Panel und in `clau --spawn-list` stehen
Subagenten eingerückt unter ihrer Master-Sitzung (`└ Sub:`) mit dem Stufenstand; `clau p` öffnet das Panel direkt. Panel-Taste `x<Nr>` beendet einen Master samt Subs.

### Schleifen-Erkennung

Steckt ein Agent in einer Schleife (derselbe Aufruf mit gleichem Ergebnis, 5× oder mehr), erkennt ccclau das aus dem Verlauf: Hinweis an den
Sub (ab 5×) und Sperre des identischen Aufrufs (ab 8×) mit den Sparsam-Hooks, Markierung `↻ Schleife N×` im Panel (ab 8×), im Stufenlauf Neustart
mit Übergabe (ab 15×). Wechselnde Ergebnisse, Änderungen dazwischen und Warte-Befehle zählen nicht. Einzelheiten: `docs/SCHLEIFE.md`.

## Plugins (eingebaut und aus eigenen Repos)

Jedes Plugin ist ein in sich geschlossener Ordner `plugins/<name>/` mit `plugin.json`
(`name`, `titel`, `schalter` `CLAU_*`, `mcp`, `konfig`, `dienst`) und einem MCP-Skript;
ein/aus pro Schalter, Standard aus. Eingebaut: `admin`, `brain`,
`paperless`, `picogk`, `solidcraft` (plus `gitea` ohne `plugin.json`).

Seit Kurzem können Plugins auch **eigene Repos** sein und werden dann **pro Benutzer**
installiert, ohne das Hauptrepo anzufassen (Benutzer-Ort `~/.local/share/clau/plugins/`):

```
clau --plugin-add <git-url oder Pfad> [name] [--yes]   klonen, Vertrag prüfen, installieren
clau --plugin-list              alle Plugins: Ort, Schalter, an/aus, Herkunft+Commit
clau --plugin-update [name]     git pull --ff-only, Vertrag danach erneut geprüft
clau --plugin-remove <name>     nur Benutzer-Plugins, mit Bestätigung
```

Beispiel: das KiCad-Plugin lebt inzwischen im eigenen Repo `clau-plugin-kicad`.
`--plugin-add` nimmt auch Kurznamen aus dem Katalog (`clau --plugin-add kicad`) und läuft auf Linux, Mac und Windows (Git Bash):
git wird auch an den üblichen Windows-Orten gefunden, Zeilenenden bleiben LF, ohne Terminal wartet git nie auf eine Eingabe,
und scheitert eine `git@github.com:`-URL am SSH-Schlüssel, wird einmal per HTTPS versucht (private Repos: am Terminal
anmelden, unter Windows fragt der Git Credential Manager). Fehlt git ganz, kommt eine klare Meldung statt eines Absturzes.
Vertrag, Aufbau und Details: `plugins/README.md`.

**Propeller-Plugin** (`clau --plugin-add propeller`, eigenes Repo `propeller`): Websuche (QuiteQue 116/117/118) und
Multimedia als MCP-Werkzeuge: `bild`, `video`, `ton`, `sprache_aus`, `sprache_ein`, `modell3d` (GLB/STL),
`audio_analyse`, `modelle`. Es läuft nur mit erreichbarer QuiteQue, liest Dateien nur im Projektordner und legt Ergebnisse in
`propeller-medien/` ab. Im Modellmenü (`m`) zeigt ein Hinweis, ob das Plugin fehlt, aus oder an ist (Ein/Aus im Menü `g`).
Die Schnellstartliste enthält Qwen4 35B-A3B (`129`, 97K) und die 256K-Fassung (`142`).

**Rechner-Plugin** (`clau --plugin-add rechner`, eigenes Repo `clau-plugin-admin`): Programme installieren und entfernen,
Updates, Dienste, Neustart über eine Claude-Code-Sitzung je Rechner, unter Linux und Windows, auch per SSH. Standardmäßig
aus. Die Sitzung arbeitet **mit allen Rechten des Benutzers** (auch `sudo`) und ohne Rückfragen durch Claude Code.

## Systemstatus (`clau --systemstatus`)

`systemstatus.py` misst die Spezifikation dieses Rechners (CPU-Flags, RAM, Befehle,
Docker, KVM, WireGuard, QuiteQue-Erreichbarkeit) rein lesend und speichert sie in
`~/.config/clau/system.json` (Rechte 600). `anforderungen.json` ordnet jeder
Harness/Plugin die nötigen Merkmale zu, damit „abhängig" erkannt werden kann.
Details (Merkmale, Befehle, Tests): `docs/SYSTEMSTATUS.md`.

## Admin-Plugin (Stufe 2, nur lesen/beraten)

Das `admin`-Plugin (`CLAU_ADMIN`) ist ein lesendes/beratendes Diagnose- und
Wissensbasis-Plugin: es misst den Systemstatus, sucht in einer Rezept-Wissensbasis
und schlägt vor — installiert nichts, ändert keine Dienste, führt keine Befehle aus.
Stufe 3a (umgesetzt) erkennt WireGuard-Merkmale `wg_privat`/`wg_gast` und zeigt sie
per Werkzeug `wg_status` (privater Schlüssel wird verworfen). Konzept für Stufe 3
(WireGuard, eigenes Repo, VMs, Docker) und die Ausführe-Regeln (Vorschlag →
Bestätigung → sudo-Sitzung → Nachprüfung): `docs/ADMIN.md`.

## Denkprotokoll und Fortschritt in Echtzeit (Default aus)

Der `owl_proxy` sieht den ganzen Stream und kann ihn mitschneiden: **Denken** (reasoning), **Zwischentext**, **Tool-Aufrufe**
und **Tool-Ergebnisse**, gegliedert in **Schritte** (eine Modellantwort = eine größere Etappe zwischen den Werkzeugläufen).
Einschalten: `CLAU_TRACE=1` (Datei `~/.local/share/clau/usage/<sid>.trace.jsonl`), oder zur Laufzeit ohne Neustart.
Ereignisse sind nummeriert; Ring-Puffer im Speicher (1500), Textstücke werden alle ~0,7 s gebündelt.

```bash
clau --verfolgen [--port P] an|aus|status|lesen [seit]|live     # live = Strom, z.B. 💭 Denken / 💬 Text / 🔧 Tool / ✓✗ Ergebnis / ── Schritt
```
Per MCP (`clau_delegate_mcp.py`): `fortschritt` (Kurzstand: was passiert gerade, letzte Schritte, Zähler), `aktivitaet_lesen`
(Polling mit `seit`/`naechste`, optional `warte_s` zum Warten auf Neues), `trace_setzen`; jeweils mit `job_id` für einen
Delegate-Job (Spec `"verfolgen": true`) oder `port`. Der Strom (SSE) hängt am Steuer-Port des Proxys, den jeder Proxy in
`~/.cache/clau/proxies/<port>.json` meldet.

**Sicherheit:** Denkprotokolle sind sensibel. Der Steuer-Port lauscht nur auf 127.0.0.1 und verlangt ein Token (`X-Clau-Token`),
das nur in der Registry-Datei (Rechte 0600, Ordner 0700) steht; andere Benutzer auf dem Rechner kommen nicht heran. Aus: es wird
nichts aufgezeichnet.

## Laufzeit-Eskalation auf ein größeres Modell (Default aus)

Der `owl_proxy` sieht jede Anfrage von Claude Code. Zählt er in den letzten `FENSTER` Anfragen zu viele **Kompaktierungen**
(Claudes Zusammenfassungs-Anfrage), **Tool-/Backend-Fehler**, **Kontext-Überläufe**, **Abbrüche** (Client trennt mitten im Stream)
oder **Schleifen** (derselbe Tool-Aufruf ≥ N-mal), lenkt er das Hauptmodell ab der nächsten Anfrage auf `CLAU_ESC_TARGET` um.
Der Verlauf reist mit (die API ist zustandslos), ein Neustart ist nicht nötig. Damit Claude Code dabei auch wirklich das größere
Fenster nutzt, meldet der Proxy danach die Token umgerechnet auf das alte Fenster (alt/neu, z.B. 99K → 261K = 0,38); sein
Auto-Compact greift entsprechend später. Echte Zahlen stehen weiter im Token-Protokoll.

```bash
CLAU_ESC="1"  CLAU_ESC_TARGET="d-qwen3.8-flash-next-q3xl-1x261k"      # in .clau.conf oder Umgebung
CLAU_ESC_COMPACT=3 CLAU_ESC_FEHLER=5 CLAU_ESC_ABBRUECHE=3 CLAU_ESC_SCHLEIFE=4 CLAU_ESC_FENSTER=60 CLAU_ESC_ZURUECK=0
clau --eskalation [--port P] status|an|aus|jetzt|zurueck|ziel <id>|set fehler_max=2 ...   # laufende Session, ohne Neustart
```

Von außen steuerbar auch über den MCP (`eskalation_status`, `eskalation_setzen` in `clau_delegate_mcp.py`) und im
Delegate-Spec (`"eskalation": {"ziel": "...", "fehler_max": 3}`). Jeder Proxy trägt sich in `~/.cache/clau/proxies/` ein
(eigener Steuer-Port mit Token, blockiert nie hinter einem langen Stream). Am Sessionende erscheint die **Statistik** (Ereignisse nach Art,
Zeitpunkt/Grund/Modellwechsel mit Kontextgrößen, Anfragen und Token je Modell). Die Erkennung der Kompaktierung beruht auf dem
Zusammenfassungs-Prompt von Claude Code (Version 2.1.322 geprüft); ändert er sich, zählt sie nicht mehr.

## Harness „atomic“ (optional, Quelle: GitHub)

[bastani-inc/atomic](https://github.com/bastani-inc/atomic) (MIT) ist eine eigene Agent-Laufzeit (TypeScript, pi-Abkömmling) mit
Workflows, Prüfstufen und Freigabe-Schritten. ccclau bindet sie nur als weitere Harness ein, **kein Fork, nichts vendored**: die Quelle
wird bei Bedarf von GitHub geholt (Release-Archiv ~105 MB, entpackt ~360 MB; der Installer prüft `SHA256SUMS`).

```bash
CLAU_ATOMIC_INSTALL=1 clau --install        # holt atomic bei der Installation mit (sonst nur ein Hinweis am Ende)
clau --backend atomic -m owl:d137           # oder Harness-Menü Punkt 4; fehlt atomic, wird es nach Rückfrage von GitHub geholt
CLAU_ATOMIC_HOME=/pfad/mit/platz            # Installation + eigene Konfig (≥ 1,5 GB frei nötig, Standard ~/.local/share/clau/atomic)
CLAU_ATOMIC_VERSION=0.9.78                  # Version festnageln (Standard: neuestes Release)
```
atomic spricht OpenAI-Format direkt (kein `owl_proxy`) und liest eine eigene `models.json` (`atomic_setup.py`): die Direkt-Modelle
(`owl:d…`, siehe `backends.json`) und QuiteQue (`owl:<ID>`, nur wenn erreichbar). Claude-Abo-Modelle gehen damit nicht. Eigener
Konfig-/Sitzungsordner (`$CLAU_ATOMIC_HOME/agent`), deine `~/.atomic` bleibt unberührt; Telemetrie und Versionsprüfung sind aus,
mit `CLAU_OFFLINE=1` auch alles Netz. Hinweis: Im Druckmodus liest atomic piped Eingaben mit – bei Skripten `</dev/null` setzen.

## Harness „pi“ (optional, Quelle: GitHub)

[earendil-works/pi](https://github.com/earendil-works/pi) (MIT) ist ein minimalistischer Terminal-Coding-Agent. Wie bei atomic: **kein Fork,
nichts vendored**, das Linux-Release (`pi-linux-x64`/`arm64.tar.gz`, ~60 MB, eigenständiges Binary, kein Node nötig) kommt bei Bedarf von
GitHub und wird gegen `SHA256SUMS` geprüft.

```bash
CLAU_PI_INSTALL=1 clau --install            # holt pi bei der Installation mit
clau --backend pi -m owl:122                # oder Harness-Menü Punkt 5; fehlt pi, wird es nach Rückfrage von GitHub geholt
CLAU_PI_HOME=/pfad/mit/platz                # Installation + eigene Konfig (≥ 600 MB frei, Standard ~/.local/share/clau/pi)
CLAU_PI_VERSION=v1.5.2                      # Version festnageln (Standard: neuestes Release)
```
pi liest eine eigene `models.json` (`pi_setup.py`, gleiche Logik wie atomic): Direkt-Modelle (`owl:d…`) und QuiteQue (`owl:<ID>`). Nur
owl-Modelle. Eigener Konfigordner (`$CLAU_PI_HOME/agent`), deine `~/.pi` bleibt unberührt; Telemetrie aus, mit `CLAU_OFFLINE=1` auch alles Netz.

## Offline-Betrieb

Für Umgebungen ohne Internet (devport-VMs: nur Gitea, apt-Cache, lokale LLMs):

```bash
CLAU_OFFLINE="1"    # kein Update-Check, keine Websuche, --install installiert nichts aus dem Netz,
                    # Claude Code ohne Telemetrie/Auto-Update (CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC)
OWL_BASE_URL / CLAU_TEAM_STATUS_URL   # auf die erreichbaren Adressen zeigen lassen
CLAU_OWL_ROUTES="120=http://host:8292/v1,121=http://host:8293/v1#qwen3.8-flash-next"
                    # optional: Modelle direkt an die llama-server statt über QuiteQue
```

`clau --install` funktioniert mit vorinstalliertem `claude` (Symlink; fehlende Tools werden mit
`CLAU_OFFLINE=1` nur gemeldet). Telegram ist ohnehin nur aktiv, wenn es eingerichtet ist.
Die Team- und API-Einstellungen sowie `CLAU_OFFLINE`, `CLAU_UPDATE_CHECK` und
`CLAU_OWL_ROUTES` dürfen als Umgebungsvariablen kommen und schlagen dann die `.clau.conf` (siehe „Konfiguration: global und pro Ordner“).

## Timeout-Konfiguration

Problem: Claude Code killt den Proxy nach ~2 Minuten, aber langsame Modelle (PropellerA etc.) brauchen länger für die Inferenz. Das führt zu „Modell hat nicht geantwortet"-Fehlern obwohl die Inferenz auf dem Server noch läuft.

Lösung: Timeout über `.clau.conf` erhöhen:

```bash
# Default: 30 Min, Maximum: 120 Min
CLAU_TIMEOUT_DEFAULT="1800000"
CLAU_TIMEOUT_MAX="7200000"
```

Dies setzt `BASH_DEFAULT_TIMEOUT_MS` und `BASH_MAX_TIMEOUT_MS` für Claude Code und erhöht das owl_proxy Timeout von 120s auf 600s.

| Variable | Claude-Code-Var | Default | Wirkung |
|----------|----------------|---------|---------|
| `CLAU_TIMEOUT_DEFAULT` | `BASH_DEFAULT_TIMEOUT_MS` | `1800000` (30 Min) | Standard-Timeout für Bash-Befehle |
| `CLAU_TIMEOUT_MAX` | `BASH_MAX_TIMEOUT_MS` | `7200000` (120 Min) | Maximales erlaubtes Timeout |

## Claude Code ist eine Zusatzfunktion (Plugin `claude`)
Nach einer frischen Installation läuft clau **ohne** Claude Code: nichts davon wird installiert, Sitzungen und Unteragenten laufen mit pi.

    clau --plugin-add claude      # privates Repo; ohne Zugriff bleibt alles bei pi
    clau --plugin-on claude       # installiert Claude Code, falls nötig
    clau --plugin-off claude
    clau --claude-status          # JSON: an, plugin_installiert, kontingent_datei

Rechner, auf denen clau schon mit Claude Code lief, behalten es nach dem Update. Ohne das Plugin:
- `--spawn` startet pi. `--sandbox`, `--screenshot`, `--budget-…`, `--stufen` und Werkzeuglisten mit Bash/Schreiben gehen nicht.
- Presets mit `harness=claude`, Claude-Abo-Modelle, Plugin-Agenten, Plugin-Sitzungen, Team-Modus und `--tg-bot` sagen, was fehlt.
  Umgebaut wird nichts; auf pi stellst du selbst um (`clau --rollen preset <name> harness=pi modell=owl:…`).

## Bot (nanobot) mit oder ohne Telegram
`clau --bot` → 1) Einrichten: Mit Token von @BotFather antwortet der Bot in Telegram. **Enter statt Token** richtet ihn ohne Telegram ein.
Dann ist er nur über den Websocket-Kanal auf `127.0.0.1` erreichbar (Port zeigt `clau --bot status`), also nur vom selben Rechner.
Wer dort ankommt, gilt als Admin: den Port nicht ungeschützt nach außen weiterleiten.

**Eine App koppeln (wie WPS):** `clau --bot` → 4). Das schaltet sofort für 24 Stunden scharf.
Die erste App, die dort „Koppeln“ drückt, bekommt Token und Port; ist Telegram eingerichtet, zählt stattdessen der erste
neue Nutzer, je nachdem, wer zuerst kommt. Danach ist das Fenster zu. 8) setzt einen neuen Token und meldet alle Apps ab.
Unter **9) Zugänge** schaltest du Telegram und App einzeln an oder aus und wählst die Adresse (eine oder alle). Was aus ist,
kommt auch beim Freischalten nicht hinein.
Dabei lauscht der Websocket-Kanal dann auf allen Adressen (`0.0.0.0`, nicht mehr nur lokal), die Verbindung ist
unverschlüsselt. Hat der Rechner auch eine öffentliche Adresse, wählst du stattdessen eine aus dem eigenen Netz oder VPN.
Protokoll (Kopf `X-Clau-Koppeln: 1`): `GET http://<adresse>:8769/koppeln` für die Suche im Netz, `POST` mit JSON
`{"geraet": "…"}` zum Koppeln (`app_koppeln.py`).

## Telegram-Benachrichtigung (Handy)

clau kann per Telegram-Bot aufs Handy melden, wenn eine Session eine Rückfrage hat,
fertig ist oder endet — ideal für autonome „durchlaufen"-Läufe (Autonomie 0).

**Modell: ein Bot, eine Supergruppe mit „Themen" (Topics), ein Topic pro Session.**
clau legt das Topic beim ersten Event automatisch an, meldet dort den Status und
schließt es am Session-Ende. So bleiben auch 1000 parallele Sessions sauber getrennt
(jedes Topic ist selbstbeschriftet mit `📁 <projekt> · <session-id>`).

**Einmal-Setup:**

1. In Telegram bei **@BotFather** → `/newbot` → Token holen.
2. Gruppe anlegen, in den Einstellungen **„Themen" aktivieren**, Bot als **Admin**
   hinzufügen (Rechte: Nachrichten + Themen verwalten), eine Nachricht schreiben.
3. Token in `~/.config/clau/telegram.conf` eintragen (lokal, `chmod 600`, **nicht** im Repo).
4. `clau --tg-setup` → ermittelt die Gruppen-ID.  `clau --tg-test` → Testnachricht.

```bash
# ~/.config/clau/telegram.conf
CLAU_TG_ENABLED="1"
CLAU_TG_BOT_TOKEN="123456:ABC-..."
CLAU_TG_GROUP_ID="-100..."                       # via clau --tg-setup
CLAU_TG_EVENTS="notification,stop,sessionend"    # welche Events melden
```

Die Benachrichtigung läuft über Claude-Code-Hooks (`Notification`/`Stop`/`SessionEnd`),
die clau in die **globalen** User-Settings `~/.claude/settings.json` einträgt. Global
statt pro Projekt, damit es auch in Ordnern ohne Schreibrecht funktioniert (z.B. in
einem fremden Home) — und damit jede Claude-Session meldet, nicht nur die per clau
gestartete. Wieder loswerden: `clau --tg-hooks-off`. Ist Telegram nicht konfiguriert,
passiert nichts (stiller No-Op). Token geleakt? → @BotFather `/revoke`.

**Ordner ohne Schreibrecht:** Kann clau die `.clau.conf` im Projektordner nicht
anlegen, merkt es die Einstellungen stattdessen unter
`~/.config/clau/dirs/<pfad>.conf` — Modell/Autonomie bleiben also auch dort erhalten.

### LIVE-Session: Bildschirm und Telegram parallel (`clau --mirror`)

Die eine Session, gleichzeitig an beiden Enden — kein Hin- und Herschalten:

```bash
clau --mirror        # startet die Session in tmux und hängt dich dran
#   Strg-b d         → loslösen (Session läuft weiter)
#   clau --mirror    → wieder dran (im gleichen Ordner)
```

- **Ausgabe** geht auf den Bildschirm **und** ins Telegram-Topic `🖥️ <projekt> · live`
  (ANSI/Spinner werden gefiltert, Zeilen gebündelt alle ~4s gesendet).
- **Eingabe** funktioniert von beiden Seiten: was du im Topic schreibst, wird direkt
  in die laufende Session getippt — als hättest du es auf der Tastatur eingegeben.

Extra-Befehle im Live-Topic:

| Befehl | Wirkung |
|--------|---------|
| *(Text)* | wird in die Session getippt + Enter |
| `/screen` | aktuellen Bildschirminhalt als Text schicken |
| `/enter`, `/esc`, `/ctrl c` | einzelne Tasten senden |
| `/stop` | Live-Session beenden |

Braucht `tmux` (wird von `clau --install` mitinstalliert). Nur für Claude-Modelle,
nicht für `owl:*`.

**Mirror vs. Bot:** Der Mirror spiegelt eine *interaktive* Session (du siehst das
echte TUI-Geschehen). Der Bot-Modus unten arbeitet auftragsweise (saubere
Frage/Antwort-Paare, kein tmux nötig). Beides lässt sich parallel nutzen.

### Planen mit Gedächtnis (Plugin `superprompt`)

Ziele, Aufgaben, Tagebuch und Planung liegen nicht mehr in ccclau, sondern im eigenen Plugin:
`clau --plugin-add git@github.com:DavidFroe/superprompt.git` (privates Repo).

### Vom Handy entwickeln (`clau --tg-bot`)

Ein Dauer-Poller macht aus jeder Telegram-Nachricht einen Claude-Code-Turn im
Projektordner auf dem Server — die Antwort kommt zurück ins Topic. So entwickelst du
vom Handy: im Topic `/cd <pfad>` setzen, dann einfach Anweisungen tippen. Der Kontext
(Session) bleibt pro Topic erhalten.

```bash
# 1) Sicherheit: nur DEINE Telegram-ID darf Befehle ausführen (Bot kann Code laufen lassen!)
clau --tg-whoami                 # zeigt deine User-ID
#   → CLAU_TG_ALLOWED_USER="<id>" in ~/.config/clau/telegram.conf eintragen

# 2) Bot starten (am besten in tmux, damit er weiterläuft):
tmux new -d -s clau-bot 'clau --tg-bot'
```

**Der Bot hat ein eigenes Hirn (Concierge).** Du musst dir keine Befehle merken —
schreib einfach normal. Ein kleines Modell auf der vorhandenen QuiteQue-Infrastruktur
(Default `222` = Universal: nimmt das gerade geladene lokale Modell) plaudert mit dir, listet Projekte,
wechselt Ordner, holt deine PC-Session — und reicht **echte Coding-Aufträge an den
großen Claude weiter**. So kostet das Navigieren nichts.

```
Du:  „was hab ich für projekte“      → Concierge antwortet direkt
Du:  „lass uns im ccclau weiter“     → wechselt Ordner / holt PC-Session
Du:  „füge Backups in die README“    → geht an Claude Code (echte Arbeit)
```

Konfigurierbar (auch im Menü unter *Telegram → Concierge-Modell*):

```bash
CLAU_TG_BRAIN="1"                      # 0 = aus, dann geht alles direkt an Claude
CLAU_TG_BRAIN_MODEL="222"              # jede QuiteQue-Modell-ID, z.B. free, claude-opus-5
CLAU_TG_PROJECT_ROOT="$HOME"           # wo nach Projekten gesucht wird
```

Bot-Befehle im Topic:

| Befehl | Wirkung |
|--------|---------|
| `/cd <pfad>` | Projektordner für dieses Topic setzen (neue Session) |
| `/weiter` | die zuletzt am PC gelaufene Session in diesem Ordner **übernehmen** |
| `/pwd` | aktuellen Ordner zeigen |
| `/new` | Session zurücksetzen (frischer Kontext) |
| `/projekte` | gefundene Projektordner auflisten |
| `/opus <text>` | direkt an Claude (Concierge überspringen) |
| *(Text)* | geht an den Concierge — der antwortet oder reicht an Claude weiter |

**Am PC anfangen, auf dem Handy weiter:** clau merkt sich bei jeder PC-Session
(über die Hooks) die Session-ID pro Ordner. Unterwegs im Topic `/cd <ordner>` →
`/weiter` → der Bot setzt **genau deine PC-Unterhaltung** fort (via `claude --resume`).
Wichtig: die PC-Session vorher beenden (nicht zwei Prozesse gleichzeitig auf einer
Session).

Als systemd-User-Service (läuft nach Reboot automatisch):

```ini
# ~/.config/systemd/user/clau-bot.service
[Unit]
Description=clau Telegram Bot
[Service]
ExecStart=%h/.local/bin/clau --tg-bot
Restart=always
[Install]
WantedBy=default.target
```
```bash
systemctl --user enable --now clau-bot   # (loginctl enable-linger $USER für Start ohne Login)
```

⚠️ Der Bot läuft mit `--dangerously-skip-permissions` (autonom). Setze unbedingt
`CLAU_TG_ALLOWED_USER`, sonst könnte jeder in der Gruppe Code auf dem Server ausführen.

## Auto-Update-Check

Beim interaktiven Start prüft clau (throttled, max. 1×/Tag) per `git fetch`, ob
`origin/<branch>` neuer ist. Falls ja, wird ein Hinweis angezeigt und optional direkt
`--self-update` ausgeführt. Offline / ohne Netz / ohne Zugriff wird der Check stumm
übersprungen (5s-Timeout, keine SSH-/Passwort-Prompts). Headless-Läufe prüfen nie.

```bash
CLAU_UPDATE_CHECK="1"              # 0 = ausschalten
CLAU_UPDATE_CHECK_INTERVAL="86400" # Prüf-Intervall in Sekunden (Default 1 Tag)
```

Zeitstempel des letzten Checks: `${XDG_CACHE_HOME:-~/.cache}/clau/last_update_check`.

## Sprachen / Languages

Menüs und Meldungen von clau und nano gibt es in 16 Sprachen (en, de, es, fr, pt, it, nl, pl, tr, ru, uk, ja, ko, zh, ar, hi). Standard ist Englisch; gewählt wird nach `CLAU_LANG`, dann `~/.config/clau/lang`, dann `LC_ALL`/`LC_MESSAGES`/`LANG`/`LANGUAGE`.

- Umschalten: Einstellungen → `l`, oder einmalig `clau --lang de`.
- Kataloge: `locales/<sprache>.json` (Quelle). Danach `python3 tools/i18n_build.py` (erzeugt `locales/*.sh` für clau.sh) und `python3 tools/i18n_check.py` (Vollständigkeit/Platzhalter).
- Nicht übersetzt: Modell-Prompts, Logdateien, Befehlsnamen. Arabisch wird ohne Rechts-nach-links-Umbruch ausgegeben.

## Subagenten: Ebenen und Menü

- Hauptmenü `s`: alles zu Subagenten an einer Stelle (Modell, Denktiefe, gleichzeitige Sitzungen, Meldestufe, Presets, laufende anzeigen/beenden).
- Meldestufe (`debug`, 0–3) steuert, was der Sitzungsdienst in Telegram meldet: 0 alles (Denken, Werkzeuge, Ergebnisse), 1 Denkschritte, 2 erledigte Punkte, 3 nur Endbericht. **Subagenten-Starts werden immer gemeldet** (🤖 Preset + Auftrag), auch bei Stufe 3 — so ist sichtbar, wann die Sitzung wen loschickt.
- Sitzungsauftrag (`agent.md`) sagt der Sitzung jetzt ausdrücklich: planen und schwere Aufgaben selbst lösen, abgegrenzte Teilaufgaben an Unteragenten abgeben (spart Kontext/Kosten) — einheitlich über `starten` von clau_spawn mit Preset.
- Ebenen, von oben nach unten: **Sitzung** (Sitzungsmenü, Taste `u`) › **Ordner** (`.clau.conf`: `CLAU_ROLLE_SUBAGENT_MODELL`, `CLAU_ROLLE_SUBAGENT_EFFORT`) › **Rechner** (`~/.config/clau/rollen.json`, `clau --rollen`). Was ausdrücklich gesetzt ist (`-m`, Umgebung), gilt vor allem.
- Leer oder `-` im Sitzungsmenü löscht die Überschreibung der Sitzung.
- Standardgrenzen: Der Telegram-Bot startet 1 Hauptagent gleichzeitig (Rolle `subagent`, Feld `parallel`, Standard 1). Jeder Hauptagent darf 3 Subagenten gleichzeitig (`CLAU_PI_SUB_MAX`, Standard 3, `0` = keine). Schon gespeicherte Werte in `.clau.conf` bleiben, wie sie sind.
- Presets: Menü `s` → 5 → `v` legt bewährte Vorschläge samt Rollen-Prompt an (`pi-auto`, `pi-flash`, `pi-max`, `cc-141`, `cc-sonnet`, `cc-haiku`; vorhandene bleiben). Sind Presets angelegt, wählt der Hauptagent beim Starten eines Subagenten (MCP spawn, Parameter `preset`) nur aus dieser Liste (Modell, Denktiefe und Prompt kommen aus dem Preset, `preset` ist Pflicht); ohne Presets bleibt die Modellwahl frei.
- **Preset-Vorgabe ist hart:** Sind Presets angelegt, gilt das Modell daraus für jeden Subagenten dieses Rechners. `clau --spawn -m …` lehnt Modelle ab, die in keinem claude-Preset stehen (`rollen.py preset-modelle` zeigt die erlaubten); die MCPs spawn/pi_sub bieten dann kein freies `modell`-Feld mehr an, und `gross=true` wird ignoriert. Auch ein Hauptagent auf einem anderen Rechner kann so keine fremden Modelle einschleusen — die Sperre sitzt im `--spawn` selbst.
- **Ein Weg für alle Presets:** `spawn.starten(preset=…)` funktioniert auch für pi-Presets — der Harness im Preset entscheidet intern (pi = schlanker pi-Prozess mit Bericht, claude = tmux-Sitzung über `--spawn`). Der Hauptagent muss nicht mehr wissen, welches Werkzeug zu welchem Preset gehört. `pi_agent_starten` bleibt für parallele pi-Aufträge mit `pi_agent_abwarten` erhalten.
- Preset bearbeiten: Menü `s` → 5 → **Nummer des Presets**. Dann je Feld eine Zahl: 1 Harness, 2 Modell, 3 Denktiefe, 4 Info, 5 nur lesen, 6 Prompt (Editor, mehrzeilig), `u` umbenennen (Plugin-Zuordnungen ziehen mit), `d` löschen. `-` löscht einen Wert. Neue Presets: `n` (Name, Harness und Modell sind Pflicht, der Rest folgt im selben Menü). Namen sollten die Rolle beschreiben (`recherche`, `entwickler`, `kleinkram`) — Harness und Modell variieren und stehen in eigenen Spalten.
- Was wo wirkt: **Denktiefe** nur beim Harness `claude` (`pi_sub_mcp` kennt das Feld nicht), **nur lesen** nur bei `pi` (dort als `--tools` erzwungen). Das Menü zeigt den Hinweis am jeweiligen Feld; die Liste zeigt `[Prompt]` und `[nur lesen]` nur, wenn sie wirken.
- Presets einem Plugin zuweisen: Menü `s` → 5 → `z` — erst das Plugin wählen (nur solche mit Feld `…_SUB_PRESETS`), dann die Presets per Nummer ankreuzen. Wirkt bei der nächsten Sitzung.
- Modell im Preset-Menü: Feld 2 öffnet das normale Portfolio (wie Hauptmenü `w`): Claude 1–4, QuiteQue per ID/9/c/0, eigene Anbieter per Kennung (`qp1`, `qp3`, …), oder `owl:…` direkt.
- Plugin-Rollen als Presets: Aktiviert man ein Plugin mit Rollen (z. B. kicad: Tester, Simulant, Prüfer …), werden fehlende Rollen als Presets `<plugin>-<rolle>` übernommen und dem Plugin zugewiesen. Vorhandene Presets bleiben unverändert — danach im Preset-Menü persistent umkonfigurierbar (Harness, Modell, Denktiefe, Prompt). Auch per Hand: `clau --rollen plugin-rollen-import <plugin>`.

## Plugins: Menü `g`

- Hauptmenü `g`: alle installierten Plugins mit Zustand (`[x]` an / `[ ]` aus), Herkunft (eingebaut/benutzer) und Warnungen (Einrichtung unvollständig, fehlende Abhängigkeiten).
- **aus = installiert, aber inaktiv** — das Plugin bleibt liegen und wird beim Start nicht eingehängt (`AKTIV=0` in `~/.config/clau/plugins/<name>.conf`). Wieder an: gleiche Nummer, dann 1.
- Nummer wählen öffnet das Plugin-Menü: 1 umschalten, 2 einrichten, 3 Fach-Agent starten, 4 Dienst-Status (nur was das Plugin anbietet).
- `n` installiert ein neues Plugin (Git-URL oder lokaler Pfad, Vertrag wird geprüft), `u` aktualisiert Git-Repo-Plugins (`git pull --ff-only`), `r` entfernt ein Benutzer-Plugin.
- Die Freigaben pro Verzeichnis bleiben im Menü `x` (Tools/MCP); `g` verwaltet den Bestand auf dem Rechner.
- Rollen-Presets (Menü `s` → 5 → `v`): zusätzlich `coder`, `analyst` und `support` (eigene Rollen-Prompts; `analyst` und `support` dürfen nur lesen).
- Preset-Feld `pruefung` (Befehl): bei pi-Presets führt die Harness ihn nach dem Auftrag selbst aus und meldet grün/rot (Fehler bei rot). Bei Claude-Presets steht er als Abgabe-Regel im Auftrag (Anweisung, keine harte Sperre).
- Preset-Feld `nur_lesen`: bei pi sind nur lesende Werkzeuge erlaubt; bei Claude-Presets startet `clau --spawn --tools Read,Glob,Grep` die Sitzung nur mit diesen Built-in-Werkzeugen (harte Sperre, auch kein Bash; MCP-Werkzeuge der Plugins bleiben) und die Regel steht zusätzlich im Auftrag.
- `agenten_liste` liefert kompakt nur Name, Art, Herkunft und einen Satz; den vollen Text lädt der Subagent selbst. `voll=true` zeigt alles.
