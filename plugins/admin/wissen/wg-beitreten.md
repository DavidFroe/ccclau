titel: WireGuard-Netz beitreten (wg-connect)
merkmal: wg_privat wg_gast
system: debian ubuntu mint
risiko: mittel

# WireGuard-Netz beitreten (externes `wg-connect`)

Beitritt in ein bestehendes WireGuard-Netz (privates Netz `wg0` bzw. Gästezimmer
`wg1`). Der eigentliche Aufbau — Schlüssel anfordern, Port-Knocking, Konfiguration
anlegen — übernimmt das **externe Werkzeug `wg-connect`**, das NICHT Teil von
ccclau ist. Hier nur: wie man beitritt und wie man danach prüft.

## Beitritt

```bash
# privates Netz (wg0)
wg-connect --interface wg0 --netz privat --server <vps>

# Gästezimmer (wg1)
wg-connect --interface wg1 --netz gast --server <vps>
```

`wg-connect` erledigt dabei selbst:
- Schlüsselpaar erzeugen und beim Server registrieren,
- **Port-Knocking** (das Werkzeug klopft, bevor der Endpoint geöffnet wird),
- `wg<N>.conf` schreiben und die Schnittstelle starten.

Echte Schlüssel/Adressen werden **nie** im Repo gespeichert; `<vps>` ist ein
Platzhalter für die Server-Adresse.

## Prüfen

```bash
wg show            # Schnittstellen und Peers
wg show wg0        # nur das private Netz
ip addr show wg0   # zugewiesene Adresse
```

Ein aktueller Handshake (wenige Sekunden alt) bedeutet: verbunden.

## Typische Fehler

- **Kein Handshake (Alter bleibt „—" / groß):**
  - **Uhrzeit** falsch → Zertifikat/Zeitstempel passen nicht; NTP setzen.
  - **Firewall** blockiert den Endpoint (UDP-Port).
  - **Endpoint** (Adresse/Port) falsch oder Server nicht erreichbar.
  - Port-Knocking noch nicht abgeschlossen → `wg-connect` erneut ausführen.
- **Schnittstelle existiert nicht:** `wg-connect` lief nicht durch oder der
  Kernel-Modul fehlt (`modprobe wireguard`).
- **Gast statt privat (oder umgekehrt):** falsches `--netz` übergeben.

Nach dem Beitritt: `clau --systemstatus` zeigt `wg_privat`/`wg_gast` als „ja",
wenn letzter Handshake < 300 s alt ist.
