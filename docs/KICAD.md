# KiCad-Plugin

Das KiCad-Plugin ist nicht mehr in ccclau eingebaut. Es lebt im eigenen Repo
[clau-plugin-kicad](https://github.com/DavidFroe/clau-plugin-kicad) und bringt mit:

- Projekte lesen, ERC/DRC, Stückliste, Export (Gerber/PDF/SVG) über `kicad-cli` (KiCad 10)
- Bibliotheksverwaltung (eigene Bibliothek, git-gesicherte Änderungen)
- Einrichtung beim Aktivieren (Projektordner, Bibliothek), Fach-Agent und Bot-Persona

Installation:

```
clau --plugin-add git@github.com:DavidFroe/clau-plugin-kicad.git
```

Danach im Plugin-Menü einschalten; die Einrichtung fragt die Ordner ab.
Doku, Werkzeuge und Tests stehen im Plugin-Repo.
