# Subagent: Open WebUI

## Ziel
Open WebUI (`open-webui/open-webui`) läuft auf dem ccclau-Rechner so wie auf dem Propeller, mit QuiteQue als Backend und einem Werkzeug für
Dokument-Abruf aus dem Second Brain (ClawRAG `/query`). Die Quellcode-Repos von Open WebUI, Gitea und Second Brain werden von ccclau
direkt genutzt: feste Version (Tag/Commit) in `plugins/webui/plugin.json`, Klon unter `~/.local/share/clau/plugins/webui/`.

## Voraussetzung (sonst Rückfrage an David, nichts raten)
Die Konfiguration vom Propeller (Compose-Datei, Umgebungsvariablen **ohne Geheimnisse**, Einstellungen, vorhandene Funktionen/Tools).
Ohne sie nur den Rahmen bauen und das als „unvollständig“ melden.

## Aufgaben
1. `plugins/webui/docker-compose.yml`: Image mit fester Version, Daten in einem benannten Volume, Port nur an `127.0.0.1` (z. B. 3080),
   `OPENAI_API_BASE_URL=$OWL_BASE_URL/v1`, API-Schlüssel und Secret aus `~/.config/clau/clau.conf`/`.env` (nicht im Repo).
2. Open-WebUI-Tool (Python-Funktion) `brain_suche`, das `POST $CLAWRAG_URL/query` mit `X-Allowed-Project: brain` aufruft; QuiteQue-Pflicht-Header beachten.
3. `plugin.json` mit `dienst.start/stop/status` (`docker compose up -d` usw.), Prüfung per `curl http://127.0.0.1:3080/health`.
4. Kurzanleitung `plugins/webui/README.md`: Start, Update auf neue Version, Sicherung des Volumes.

## Regeln
- Kein Port auf `0.0.0.0`. Erreichbarkeit von außen macht nur das Portal (T-021).
- Registrierung neuer Nutzer ausschalten (`ENABLE_SIGNUP=false`) nach Anlegen des ersten Admins.
- Keine echten Schlüssel in Dateien, nur Platzhalter. Nicht committen.

## Abgabe
Dateien, Ausgabe von `docker compose config` und `curl`-Test, offene Punkte. Auftrag: `tracker/auftraege/webui-2026-12-06.md`.
