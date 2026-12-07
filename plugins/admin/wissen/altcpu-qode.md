titel: alte CPU ohne SSE4.2 — Qode (nano) nutzen
merkmal: sse4_2
system: debian ubuntu mint
risiko: niedrig

# Alte CPU ohne SSE4.2 — Qode (nano) nutzen

Claude Code (Harness `claude`) braucht `sse4_2` (und `node`). Fehlt das CPU-Flag,
läuft Claude Code nicht stabil. Der Ausweg: die leichtere Harness **Qode**
(Plugin-Name `nano`), die nur `python3` + `venv` benötigt.

Erst prüfen, was fehlt:

```bash
python3 /root/ccclau-admin/systemstatus.py fehlt sse4_2
```

Dann Qode-Voraussetzungen nachrüsten (falls noch nicht da):

```bash
sudo apt-get update
sudo apt-get install -y python3 python3-venv
```

Und Qode als Harness wählen (statt Claude Code). Die Merkmale für `nano` sind
damit erfüllt — `pruefe("nano")` meldet nichts mehr.

Hinweis: Das CPU-Flag selbst lässt sich nicht nachrüsten; hier ist der Wechsel
der Harness die Lösung, kein Paket.
