titel: WireGuard-Client einrichten (allgemein)
merkmal: wireguard
system: debian ubuntu mint
risiko: mittel

# WireGuard-Client einrichten

Allgemeines Vorgehen für einen WireGuard-Client. **Ohne echte Schlüssel/Adressen**
— die Platzhalter ersetzt David durch die tatsächlichen Werte (siehe `docs/ADMIN.md`,
Stufe 3). Beispiel-Netz 203.0.113.0/24 (Dokumentationsnetz, kein echtes Ziel).

Paket installieren:

```bash
sudo apt-get update
sudo apt-get install -y wireguard
```

Eigene Schlüsselpaar erzeugen (Client):

```bash
wg genkey | tee /root/client.key | wg pubkey > /root/client.pub
sudo chmod 600 /root/client.key
```

Konfig `/etc/wireguard/wg0.conf` (Platzhalter ersetzen):

```ini
[Interface]
PrivateKey = <CLIENT_PRIVAT>
Address = 203.0.113.7/32
DNS = 203.0.113.1

[Peer]
# Server-Öffentlicher-Schlüssel (vom Server-Administrator)
PublicKey = <SERVER_PUB>
AllowedIPs = 203.0.113.0/24
Endpoint = <SERVER_ADRESSE>:51820
PersistentKeepalive = 25
```

Starten und prüfen:

```bash
sudo systemctl enable --now wg-quick@wg0
wg show
ip addr show wg0
```

Hinweis: Der öffentliche Server-Schlüssel und die Endpoint-Adresse kommen vom
Server; hier werden bewusst keine echten Werte gespeichert.
