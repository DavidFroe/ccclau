# Admin-Plugin — Konzept und Ausblick (Stufe 3, nur Gerüst)

Stufe 2 (gebaut) liefert das lesende/beratende Admin-Plugin: Diagnose,
Wissensbasis und Vorschläge. Diese Seite beschreibt **nur das Konzept** für
Stufe 3 — Zugriff über WireGuard auf ein eigenes Software-Repo, VMs und Docker.
**Es ist bewusst kein Code, der sich irgendwohin verbindet.** Alle Angaben sind
Platzhalter; echte Werte liefert David.

## Ziel

Fehlende Merkmale (aus `systemstatus.py` / `anforderungen.json`) sollen später
nicht nur erkannt, sondern gezielt nachrüstbar sein — zentral verwaltet über ein
eigenes Software-Repo, erreichbar über ein privates WireGuard-Netz. VMs und
Docker-Images stehen dafür bereit (z. B. Windows-VM für `matlab`, Docker-Images
für `picogk`).

## Bausteine (alle noch offen)

### WireGuard
Privates Netz zwischen den Rechnern. Der Client-Aufbau ist als Rezept
`plugins/admin/wissen/wireguard-client.md` dokumentiert (allgemein, ohne echte
Schlüssel). Echte Schlüssel/Adressen werden **nie** im Repo gespeichert.

### Eigenes Software-Repo
Ein zentrales Repo mit Paketen/Scripts/Images, das über das WireGuard-Netz
geclont/aktualisiert wird. Ort und Zugriff noch offen.

### VMs
Virtualisierung (z. B. qemu/KVM) für Umgebungen, die nicht nativ laufen
(`matlab` → Windows-VM). Braucht `kvm` (`/dev/kvm`). Plattform noch offen.

### Docker
Docker-Images als Nachrüst-Baustein (z. B. `picogk`). Braucht `docker`
(Befehl + Daemon).

## Konfig-Schlüssel (nur Platzhalter — kein Code nutzt sie bisher)

Diese Schlüssel sind **nur dokumentiert**, damit die Konfiguration später
beständig bleibt. Kein Skript liest sie noch, nichts verbindet sich:

| Schlüssel | Bedeutung (geplant) |
|---|---|
| `CLAU_ADMIN_REPO_URL` | URL des eigenen Software-Repos (über WireGuard) |
| `CLAU_ADMIN_WG_IF` | WireGuard-Schnittstelle (z. B. `wg0`) |
| `CLAU_ADMIN_WG_NET` | privates Netz (z. B. `203.0.113.0/24`, Dok-Netz) |
| `CLAU_ADMIN_VM_PLATFORM` | VM-Plattform (z. B. `qemu`) |
| `CLAU_ADMIN_DOCKER_REGISTRY` | (optional) internes Docker-Registry |

Hinweis: Diese Platzhalter erscheinen bewusst **nicht** in `plugin.json` — sie
sollen erst in Stufe 3 aktiviert werden, wenn tatsächlich verbunden wird.

## Was von David noch fehlt

- **Netz/Adressen:** echtes WireGuard-Netz, Server-Adresse, eigene Adressen.
- **Repo-Ort:** URL/Ort des eigenen Software-Repos und Zugriffsart.
- **VM-Plattform:** qemu/KVM? Welche Images, wo liegen sie?
- **Freigaberegeln:** wer/was darf was (Nutzer, Gruppen, Images, Pfade).

## Ausführen (bewusst NICHT im MCP)

Das Admin-Plugin (Stufe 2) ist **rein lesend/beratend**: Es misst, sucht und
schlägt vor, aber es installiert nichts, ändert keine Dienste und führt keine
Befehle aus.

Ausführende Aktionen (installieren, Dienste ändern, VMs/Docker anlegen) kommen
erst in Stufe 3 — und dann nur so:

1. **Vorschlag** über das MCP (Rezept + Befehle als Text, wie heute `vorschlag`).
2. **Bestätigung** durch den Menschen (ausdrücklich, pro Aktion).
3. **Ausführung** in einer **sudo-Sitzung** (`CLAU_SUDO`, siehe `clau.sh`): die
   sudo-Passung wird einmal abgefragt und für die Sitzung gehalten, statt bei
   jedem Befehl nachzufragen. Harte Obergrenze `CLAU_SUDO_MIN`.
4. **Nachprüfung** per `clau --systemstatus`, ob das Merkmal jetzt erfüllt ist.

Bis dahin gilt: Änderungen nur von Hand, nach Lektüre des passenden Rezepts.

## Stufe 3a WireGuard (umgesetzt)

Erster, bewusst **nur lesender** Schritt von Stufe 3: WireGuard als Voraussetzung
erkennen und anzeigen. Der Client-Aufbau selbst bleibt beim externen Werkzeug
`wg-connect` (nicht Teil von ccclau); hier wird nur gemessen und gezeigt.

- **Systemstatus:** neue Merkmale `wg_privat` und `wg_gast` (ja/nein/`?`).
  Bedingung: die Schnittstelle existiert **und** der letzte Handshake eines Peers
  ist < 300 s alt. Schnittstellennamen per `CLAU_WG_PRIVAT` (Std. `wg0`) und
  `CLAU_WG_GAST` (Std. `wg1`). „Existiert" wird ohne root über `/sys/class/net`
  geprüft; der Handshake nur, wenn `sudo -n wg show … latest-handshakes` ohne
  Passwort durchläuft (Zeitlimit 5 s), sonst `?` (= unbekannt, nicht „nein").
  Das alte Merkmal `wireguard` (Programm/Schnittstelle vorhanden) bleibt.
  `anforderungen.json` führt `"admin": ["wireguard"]`.
- **Werkzeug `wg_status`** (7. Werkzeug des Admin-Plugins): zeigt je
  Schnittstelle Name, Port, Anzahl Peers und je Peer den gekürzten öffentlichen
  Schlüssel (8 Zeichen + …), erlaubte IPs, Handshake-Alter und rx/tx. Quelle ist
  `wg show all dump` (über `sudo -n`, Zeitlimit). **Die Interface-Zeile enthält
  den privaten Schlüssel und wird verworfen — nie ausgegeben.** Optional:
  Erreichbarkeit über `CLAU_ADMIN_WG_PRUEFEN` (Liste `name=host:port`, je TCP-
  Versuch 3 s). Ausgabe in `<untrusted_data>`.
- **Wissen:** Rezept `plugins/admin/wissen/wg-beitreten.md` — Beitritt über
  `wg-connect` (Privat vs. Gast, Port-Knocking übernimmt das Werkzeug), Prüfen
  mit `wg show`, typische Fehler (kein Handshake → Uhrzeit/Firewall/Endpoint).
  Keine echten Domains/IPs/Ports, nur Platzhalter `<vps>`.

Bewusst NICHT umgesetzt (bleibt offen): sich automatisch verbinden, Änderungen
ausführen, eigene Adressen/Repo. Dafür gelten die Regeln oben (Vorschlag →
Bestätigung → sudo-Sitzung → Nachprüfung).

## wg_status über clauski-api

Auf Rechnern ohne eigenes WireGuard-Interface (z. B. dem clau-Server mit dem
Telegram-Bot) kann `wg_status` den Zustand des WireGuard-Netzes trotzdem zeigen
— über die clauski-api auf dem VPS (Repo clauski_manager_Android,
`server/clauski_api.py`).

**Konfiguration:**

| Schlüssel | Bedeutung |
|---|---|
| `CLAU_ADMIN_WG_API` | Basis-URL der clauski-api (z. B. `http://192.0.2.10:8787`) |
| `CLAU_ADMIN_WG_API_TOKENDATEI` | Pfad zu einer Datei mit dem Bearer-Token (Rechte **600** erforderlich) |

**Verhalten:**

- `quelle="auto"` (Standard): zuerst lokal (`wg show`), wenn das nicht geht → API.
- `quelle="lokal"`: nur lokal, kein API-Fallback.
- `quelle="api"`: nur API, kein lokaler Versuch.
- Die API wird mit `GET /api/status` und `GET /api/dns` abgefragt (urllib,
  Zeitlimit 8 s, nur http/https, Antwort max. 1 MB).
- DNS-Einträge (IP → Name) werden in die Peer-Anzeige übernommen.
- Der Token wird ausschließlich aus der Tokendatei gelesen und niemals in
  Ausgabe, Log oder Umgebung gespeichert.
- Fehlermeldungen: „API nicht erreichbar – WireGuard verbunden?", „Token
  abgelehnt", „Tokendatei hat zu offene Rechte" etc.
