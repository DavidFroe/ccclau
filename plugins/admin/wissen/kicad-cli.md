titel: kicad-cli installieren
merkmal: kicad
system: debian ubuntu mint
risiko: niedrig

# kicad-cli installieren

Für das KiCad-Plugin (ERC/DRC/Stückliste/Export). Das CLI-Werkzeug ist Teil des
KiCad-Pakets.

```bash
sudo apt-get update
sudo apt-get install -y kicad
```

Prüfen:

```bash
kicad-cli version
```

Hinweis: Auf Debian/Ubuntu kann das Paket je nach Version `kicad` oder
`kicad-cli` als Binary liefern; `kicad-cli version` zeigt, ob es erreichbar ist.
Das Plugin nutzt den Pfad über `CLAU_KICAD_CLI` (Standard `kicad-cli`).
