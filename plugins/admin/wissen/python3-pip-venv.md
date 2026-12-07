titel: python3, pip und venv installieren
merkmal: python3 pip venv
system: debian ubuntu mint
risiko: niedrig

# python3, pip und venv installieren

Basis für Qode (nano) und viele Skripte.

```bash
sudo apt-get update
sudo apt-get install -y python3 python3-pip python3-venv
```

Prüfen:

```bash
python3 --version
python3 -m venv --help >/dev/null && echo venv-ok
```

Hinweis: Auf Debian/Ubuntu neuere Versionen verlangen für pip-Installationen ein
virtuelles Umfeld (PEP 668). Pro Projekt ein `python3 -m venv .venv` anlegen statt
global zu installieren.
