titel: clau installieren / aktualisieren
merkmal: python3 venv
system: debian ubuntu mint
risiko: niedrig

# clau installieren / aktualisieren

clau ist das eigene Einstiegsskript (Shell + Python). Es braucht `python3` und
`venv`. Installation = Repo holen und `clau.sh` auf dem PATH (oder Alias).

```bash
# Voraussetzungen
sudo apt-get update
sudo apt-get install -y python3 python3-venv git

# Repo holen (Beispiel-Ort; tatsächlicher Ort nach David)
git clone <CLAU_REPO_URL> ~/clau
```

Aufruf über den absoluten Pfad oder ein Symbol-Link/alias:

```bash
bash ~/clau/clau.sh --help
```

Aktualisieren (bestehende Installation):

```bash
cd ~/clau && git pull --ff-only
```

Danach den Systemstatus neu messen, damit Abhängigkeiten aktuell sind:

```bash
bash ~/clau/clau.sh --systemstatus
```

Hinweis: `<CLAU_REPO_URL>` ist ein Platzhalter — der echte Repo-Ort steht in
`docs/ADMIN.md` (Stufe 3) und wird von David angegeben.
