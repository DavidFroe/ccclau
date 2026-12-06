# Subagent: Portal (nginx, Startseite, Anmeldung)

## Ziel
Eine Webseite von ccclau mit Zugang zu Gitea, Second Brain und Open WebUI. Auf dem Rechner läuft **schon ein nginx auf Port 80/443**
(öffentliche Seiten, Mailserver daneben). Das Portal ist ein zusätzlicher `server`-Block, kein neuer Listener, und stört die bestehenden Seiten nicht.

## Voraussetzung
Entscheidung von David zur Erreichbarkeit (siehe `DEVPLAN.md`, Entscheidung 3). Bis zur Antwort gilt: **nur intern/VPN**, nicht öffentlich.

## Aufgaben
1. Entwurf `plugins/portal/nginx-portal.conf.example` mit Platzhaltern für Servername, Zertifikat, Upstreams (Gitea, Second-Brain-Dienst, Open WebUI auf `127.0.0.1`).
   Zugriff beschränken: `allow` für interne Netze/VPN-Bereich aus der Konfiguration, `deny all`, plus Anmeldung (`auth_basic` mit Passwortdatei außerhalb des Repos).
2. Startseite `plugins/portal/index.html`: drei Kacheln (Gitea, Second Brain, Open WebUI), ohne externe Skripte/Schriften, Dunkel-/Hell-Modus nach Browser.
3. Skript `plugins/portal/install.sh`: legt die Konfiguration nach `/etc/nginx/sites-available/` **nur auf Nachfrage**, prüft `nginx -t`, lädt erst dann neu.
4. Kurzanleitung inkl. Rückbau (Seite wieder entfernen, `nginx -t`, reload).

## Regeln
- Bestehende nginx-Dateien (`/etc/nginx/sites-*`) nie ändern oder löschen; nur lesen, um Namenskonflikte zu vermeiden.
- Vor jedem Neuladen `nginx -t` zeigen; ohne Fehlerfreiheit kein reload.
- Nichts mit echten Servernamen, Zertifikatspfaden oder Passwörtern ins Repo, nur `*.example`.
- Wartet auf T-020 (Open WebUI). Nicht committen.

## Abgabe
Dateien, Ausgabe von `nginx -t` (gegen eine Kopie in `$TMPDIR` mit `-c`/`-p`, nicht gegen das Live-System), offene Punkte. Auftrag: `tracker/auftraege/portal-2026-12-06.md`.
