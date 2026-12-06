# Subagent: Overlord (`clau --overlord`: mehrere clau-Systeme auf verschiedenen Rechnern verwalten)

## Ziel
In einer übergeordneten Sitzung steuert ein `clau` mehrere untergeordnete `clau`-Systeme auf anderen Rechnern (Workstation, Server, Propeller, Windows-Rechner …).
Verbindung nur per SSH mit Schlüssel (kein Passwort im Chat, keine offenen Ports). Der Overlord bekommt ein MCP, mit dem das Modell die Rechner ansprechen kann.
Vorbild: das bestehende `ssh <name>` (Alias in `~/.ssh/config`) und die vorhandene Fernsteuerung `clau --api` (`clau_api.py`: Rollen, tmux, Status).

## Bausteine
1. **Rechnerliste** `~/.config/clau/overlord.json` (nie im Repo): `{"name": {"ssh": "<Alias oder user@host>", "clau": "clau", "beschreibung": "..."}}`.
   Befehle: `clau --overlord add <name> <ssh-ziel>`, `list`, `remove <name>`, `test <name>` (SSH-Erreichbarkeit, `clau --version`, Revision, Modelle).
2. **Schlüssel**: `add` erzeugt einen eigenen ed25519-Schlüssel `~/.ssh/clau_overlord_<name>` (ohne Passwort-Eingabe im Chat), zeigt den öffentlichen Teil an und
   fragt, ob er mit `ssh-copy-id` übertragen werden soll (Passwort tippt der Mensch am Terminal, nicht der Agent). `known_hosts` streng (`StrictHostKeyChecking=yes`
   nach erster, bestätigter Aufnahme).
3. **Gegenstelle** `clau --overlord-agent <befehl>`: kleine, feste Befehlsmenge auf dem Zielrechner (`status`, `sessions`, `spawn`, `send`, `lesen`, `stop`, `update`),
   gebaut auf `clau --api` / `clau --spawn` (T-024). In `authorized_keys` mit `command="clau --overlord-agent",restrict` eintragbar (Option `--forced-command` zeigt die Zeile),
   dann kann der Schlüssel nichts anderes. Ausgaben als JSON.
4. **MCP-Server** `overlord_mcp.py` (Muster `clau_delegate_mcp.py`): `rechner_liste`, `rechner_status(name)`, `sitzungen(name)`, `starten(name, auftrag, modell, effort, ordner)`,
   `senden(name, sitzung, text)`, `lesen(name, sitzung, zeilen)`, `stoppen(name, sitzung)`, `aktualisieren(name)`. Mehrere Rechner parallel abfragen (Zeitlimit je Rechner).
5. **`clau --overlord`**: startet eine Sitzung mit diesem MCP und kurzem Systemhinweis („du steuerst diese Rechner: …“); Übersicht aller Rechner mit Sitzungen und Status (Tabelle).
6. **Plugin**: als `plugins/overlord/` nach dem Muster aus `subagent_plugins.md`, sobald T-016 da ist.

## Sicherheit (verbindlich)
- Nur Schlüsselanmeldung. Kein Passwort, kein Token in Befehlszeile, Log oder Antwort. Private Schlüssel nie anzeigen, nie ins Repo.
- Gegenstelle führt **nur** die feste Befehlsmenge aus (kein freies `bash`). Namen/Pfade nie in eine Shell einsetzen (Listen statt Strings, `shlex.quote` wo unvermeidbar).
- Zerstörende Aktionen (`stoppen`, `update`, Löschen) verlangen eine Bestätigung des Menschen in der Overlord-Sitzung.
- Jeder Fernaufruf wird mit Zeit, Rechner, Befehl protokolliert (`~/.cache/clau/overlord.log`, ohne Inhalte von Aufträgen mit Geheimnissen).
- Keine echten Hostnamen, IPs oder Benutzer im Repo; nur `*.example`.

## Regeln
- Tests ohne echte Rechner: Attrappe für `ssh` (Skript im PATH, das den Befehl aufzeichnet) und eine zweite lokale Gegenstelle; ein echter Test nur auf Anweisung von David mit einem benannten Rechner.
- tmux-Tests nur mit eigenem Socket (`-L`), nie `kill-server`.
- Wartet auf T-024 (`--spawn`). Bausteine 1, 2 und die Attrappen können vorher fertig werden.
- `clau.sh` hat keinen Main-Guard: Funktionen per `sed -n` herausschneiden. `bash -n clau.sh`, alle Tests laufen. Nicht committen.

## Abgabe
Dateien, Testausgabe, Beispielablauf (`add` → `test` → `starten` → `lesen`) gegen die Attrappe, offene Punkte. Auftrag: `tracker/auftraege/overlord-2026-12-06.md`.
