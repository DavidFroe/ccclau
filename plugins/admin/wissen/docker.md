titel: docker installieren (offizielles Paket der Distribution)
merkmal: docker
system: debian ubuntu mint
risiko: mittel

# docker installieren

Nötig für PicoGK und andere Docker-Plugins. Bewusst das offizielle
Distributionspaket (nicht das externe Docker-Repo), damit Updates über `apt` laufen.

```bash
sudo apt-get update
sudo apt-get install -y docker.io
```

Den Daemon starten und bei Boot aktivieren:

```bash
sudo systemctl enable --now docker
```

Den aktuellen Benutzer zur Gruppe `docker` hinzufügen (sonst sudo bei jedem Aufruf):

```bash
sudo usermod -aG docker "$USER"
```

(Anschließend ab- und wieder anmelden, damit die Gruppe greift.)

**Achtung:** Mitglieder der Gruppe `docker` haben faktisch root-Rechte auf dem Rechner.
Nur für vertrauenswürdige Benutzer; alternativ rootless Docker oder weiter mit sudo.

Prüfen:

```bash
docker info
docker run --rm hello-world
```

Hinweis: `docker` als Merkmal gilt erst dann als erfüllt, wenn Befehl **und**
Daemon erreichbar sind (`docker info` mit Exit 0).
