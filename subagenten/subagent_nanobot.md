# Subagent: nanobot (Machbarkeit als Frontend-Bot, Betrieb über Telegram)

## Ziel
`HKUDS/nanobot` (MIT, Python, <https://github.com/HKUDS/nanobot>) soll der Kern der **Frontend-Bots** von ccclau werden: ein kleiner Bot, der mit Nutzern in natürlicher
Sprache chattet, ein eigenes Gedächtnis (`SOUL.md`, `USER.md`, `MEMORY.md`) hat und **keine eigenen Werkzeuge** nutzt. Später delegiert er Aufgaben über genau ein Werkzeug
an eine Claude-Code-Sitzung (`clau --spawn`); das ist **nicht** Teil dieses Auftrags.
Dieser Auftrag: nanobot **lauffähig machen und prüfen**, ob es so taugt. Alles abschalten außer **eigenem Gedächtnis** und dem **Chat über Telegram**.

## Aufgaben (in dieser Reihenfolge, Zwischenstand mit `clau --fortschritt` melden)
1. **Original einbinden, kein Fork:** `git submodule add https://github.com/HKUDS/nanobot vendor/nanobot`, festgenagelt auf das neueste Release-Tag (nicht `main`).
   `.gitmodules` und Eintrag nur vorbereiten, nicht committen. Notiere Tag, Commit, Lizenzdatei, Python-Version, Größe.
2. **Installieren** in einem eigenen venv unter `~/.local/share/clau/front/venv` (`pip install -e vendor/nanobot` oder die feste Version von PyPI `nanobot-ai`). Nichts global installieren.
3. **Instanz** mit eigenem Ordner: `nanobot --home ~/.local/share/clau/front/<name>` (Name z. B. `test`). Alles außerhalb des Repos. Dokumentation lesen:
   `docs/configuration.md`, `docs/memory.md`, `docs/multiple-instances.md`, `docs/chat-apps.md`, `docs/mcp-presets.md`.
4. **QuiteQue anbinden** (OpenAI-kompatibel, `$OWL_BASE_URL/v1`; Adresse kommt aus `~/.config/clau/clau.conf`, nie in Dateien des Repos).
   QuiteQue verlangt bei jedem Aufruf die Header `X-OwlTrail-User`, `X-User`, `X-Agent-Tool`, `X-Request-Context`, `X-Project` (siehe `QUITEQUE_HINT.md`).
   - Kann nanobot eigene Header an den Anbieter senden? Wenn ja: Konfiguration zeigen. Wenn nein: Weg über `owl_proxy.py` (spricht Anthropic-API, nanobot kennt Anthropic als Anbieter) oder
     einen kleinen Vorschalt-Proxy prüfen und beschreiben.
   - Modell mit `GET /v1/models` aussuchen (klein/schnell, nicht 141, das bedient wenig Sitzungen). Lässt sich ein Modell mit ~99k Kontext sauber nutzen?
5. **Alles abschalten außer Gedächtnis und Chat:** keine Shell, keine Dateiwerkzeuge, keine Websuche/-abruf, keine Bildgenerierung, keine MCP-Server, keine Automationen/Subagenten.
   Prüfe **am Verhalten**, nicht nur an der Konfiguration: Bitte den Bot im Chat „führe `ls` aus“ und „lies /etc/hostname“ und zeige, dass er es nicht kann.
   Gibt es Werkzeuge, die sich nicht abschalten lassen? Auflisten.
6. **Gedächtnis:** `SOUL.md` (Persona: freundlich, kurz, Deutsch), `USER.md`, `MEMORY.md` anlegen. Zeigen, dass der Bot sich nach Neustart an einen Fakt erinnert
   (Gedächtnisdateien liegen im Instanzordner). Wie funktioniert „Dream“ (Verdichten), lässt es sich abschalten oder begrenzen?
7. **Telegram:** Kanal einrichten (Long-Polling, keine offenen Ports). Der **Bot-Token kommt von David** (neuer Bot bei @BotFather, nicht der Token des bestehenden `clau --tg-bot`!) und wird in
   `~/.local/share/clau/front/<name>/config.json` (Rechte 600) eingetragen, **nie in Repo, Befehlszeile, Log oder Antwort**. Fehlt der Token: alles vorbereiten, Schritt 7 als „wartet auf Token“ melden.
   Mit Token: Zugriff nur für die Telegram-Nutzer-ID von David (`allowFrom`), Test: Nachricht hin und her.
8. **Ressourcen/Sicherheit:** Speicherbedarf, offene Ports (WebUI/WebSocket nur `127.0.0.1`), welche Verbindungen nach außen geht der Prozess ein (nur QuiteQue und Telegram?), was schreibt er auf die Platte.

## Regeln
- Kein Fork, kein Patch an nanobot. Abweichungen nur über dessen Konfiguration. Nicht committen (auch nicht `.gitmodules`).
- Keine Geheimnisse in Dateien im Repo; Token, Adressen, Nutzer-IDs nur in der Instanz-Konfiguration außerhalb des Repos.
- Den vorhandenen `clau --tg-bot` und dessen Token nicht anfassen. Keine fremden tmux-Sitzungen anfassen.
- Läuft nanobot als Dauerprozess, dann in tmux mit eigenem Namen (`clau-front-test`) und am Ende sauber beenden, sofern David nicht „laufen lassen“ sagt.
- Wo etwas unklar ist: melden, nicht raten.

## Abgabe
Tabelle je Prüfpunkt (Header, Werkzeuge aus, Gedächtnis, Telegram, Ressourcen, 99k-Modell): ok / Fehler / nicht prüfbar, mit Beleg (Befehl + kurze Ausgabe).
Danach Urteil „taugt als Frontend-Kern: ja/mit Einschränkungen/nein“ mit Begründung und die Liste der Einschränkungen. Auftrag: `tracker/auftraege/nanobot-2026-12-06.md`.
