titel: node und npm installieren
merkmal: node npm
system: debian ubuntu mint
risiko: niedrig

# node und npm installieren

Notwendig für Claude Code (Harness `claude`).

```bash
sudo apt-get update
sudo apt-get install -y nodejs npm
```

Prüfen:

```bash
node --version
npm --version
```

Hinweis: Die Distribution-Version kann veraltet sein; für neuere node-Versionen
gibt es das NodeSource-Setup-Script. Für die meisten Zwecke reicht die
Distributionspakete-Version.
