titel: tmux installieren
merkmal: tmux
system: debian ubuntu mint arch
risiko: niedrig

# tmux installieren

Für persistente Sessions und mehrerer paralleler Terminals.

```bash
# Debian/Ubuntu/Mint
sudo apt-get update && sudo apt-get install -y tmux

# Arch
sudo pacman -S tmux
```

Prüfen:

```bash
tmux -V
```

Grundgebrauch: `tmux new -s clau` anlegen, `tmux ls` auflisten, `tmux a -t clau`
wieder verbinden (nach Neuanmelden bleibt die Session erhalten).
