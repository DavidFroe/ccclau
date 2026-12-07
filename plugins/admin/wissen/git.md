titel: git installieren
merkmal: git
system: debian ubuntu mint arch
risiko: niedrig

# git installieren

Basis für Repos, Plugins als eigenes Repo und Updates.

```bash
# Debian/Ubuntu/Mint
sudo apt-get update && sudo apt-get install -y git

# Arch
sudo pacman -S git
```

Prüfen:

```bash
git --version
```

Optionale einmalige Grundeinstellung (Name/Mail) für Commits:

```bash
git config --global user.name "David"
git config --global user.email "david@example.invalid"
```
