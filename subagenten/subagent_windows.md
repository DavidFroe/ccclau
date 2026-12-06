# Subagent: Windows (Installation und Betrieb in Git Bash)

## Ziel
`install.cmd` und `install.sh` laufen auf Windows 10/11 durch und `clau` startet danach in Git Bash und in `cmd`.
Stand: nie auf einem echten Rechner bestätigt. Erste Versuche scheiterten an `winget` (Exitcode 5, Installation per SSH ohne Administrator-Rückfrage),
am WSL-`bash.exe` (kein Linux installiert) und an nicht gefundenem Git.

## Voraussetzung
Zugang zu einem Windows-Rechner (direkt oder `ssh`). Per SSH gibt es **keine** Administrator-Rückfrage: Git zuerst von Hand installieren
(git-scm.com, „Benutzer“-Installation reicht).

## Aufgaben
1. `install.cmd` Schritt für Schritt auf dem Rechner ausführen, jede Ausgabe festhalten. Funktioniert: Git per Registry gefunden, Benutzer-Installation per `winget --scope user`?
2. `install.sh` in Git Bash: Klonen mit LF-Zeilenenden (`.gitattributes`), `clau --install`, `clau.cmd` im PATH, `clau --help`.
3. `clau` starten: Hauptmenü, neue Session mit einem owl-Modell, Fortsetzen. Was fehlt, steht im README („Windows 10 (Git Bash)“): tmux-Funktionen sind bewusst nicht dabei.
4. Fehler einzeln mit Ursache beschreiben (Datei:Zeile, Meldung). `install.cmd` ist als CRLF-Datei mit `-text` im Repo: Zeilenenden nicht verändern.

## Regeln
- Nur Dateien im eigenen Benutzerordner ändern; nichts deinstallieren, keine Systemeinstellungen ändern.
- Fehler **melden**, nicht still umbauen. Reparatur nur nach Auftrag.
- Nicht committen.

## Abgabe
Tabelle: Schritt · Ergebnis (ok/Fehler/nicht prüfbar) · Beleg (Befehl + Ausgabe, kurz) · Fehlerbeschreibung. Auftrag: `tracker/auftraege/windows-2026-12-06.md`.
