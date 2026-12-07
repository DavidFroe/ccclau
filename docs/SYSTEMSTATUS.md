# Systemstatus (Stufe 1: Statusdatei)

`systemstatus.py` erfasst, welche Spezifikation dieser Rechner erfüllt, und speichert
sie in `~/.config/clau/system.json` (Rechte 600). Programme/Plugins, deren
Anforderungen nicht erfüllt sind, können daraus als „abhängig" erkannt werden.

Rein lesend: es wird nichts installiert oder verändert, kein sudo, und keine
Messung darf hängen — jede externe Abfrage (Docker, QuiteQue) hat ein Zeitlimit.
Nur Standardbibliothek, Python 3.8+, Linux; auf anderen Systemen bleiben
unmessbare Merkmale „unbekannt" (`?` / `null`) statt abzustürzen. Läuft auch
ohne Claude Code (z. B. nur mit Qode/nano), weil es ein eigenes, kleines Skript ist.

## Merkmale

| id | Bedeutung | Quelle |
|---|---|---|
| `sse4_2`, `avx`, `avx2` | CPU-Flags | `/proc/cpuinfo` (Pfad per `CLAU_CPUINFO` überschreibbar) |
| `ram_mb`, `ram_frei_mb`, `swap_mb` | Speicher | `/proc/meminfo` |
| `platte_frei_mb` | freier Platz im Home | `shutil.disk_usage` |
| `python3`, `pip`, `venv`, `node`, `npm`, `git`, `tmux`, `sudo` | Befehl vorhanden | `shutil.which` (venv: `import venv`) |
| `docker` | Befehl **und** Daemon erreichbar | `docker info` (Zeitlimit `CLAU_DOCKER_TIMEOUT`, Standard 10 s) |
| `kvm` | `/dev/kvm` vorhanden | Dateisystem |
| `wireguard` | Schnittstelle `wg*` oder `wg`-Befehl | `/sys/class/net` / `which` |
| `quiteque` | `GET $OWL_BASE_URL/v1/models` (3 s) | Adresse aus Umgebung bzw. `~/.config/clau/clau.conf`, nie fest im Code |

Ein Wert ist `true`/`false`, bei Zahlen der Messwert, bei „unbekannt" `null`.

## Befehle

```
clau --systemstatus            = python3 systemstatus.py pruefen
python3 systemstatus.py pruefen           neu messen + schreiben + kurze Tabelle
python3 systemstatus.py zeigen            Tabelle aus der Datei
python3 systemstatus.py erfuellt <ausdr>..  Exit 0 wenn alle erfüllt, sonst 1
python3 systemstatus.py fehlt <ausdr>..     nur die nicht erfüllten ausdrucken
```

Merkmal-Ausdrücke: `sse4_2`, `docker`, `ram_mb>=2048` (auch `<=`, `>`, `<`, `==`, `!=`).

## Anforderungen der Harnesses/Plugins

`anforderungen.json` ordnet jeder Harness/Plugin eine Liste von Ausdrücken zu;
`pruefe(name)` liefert die Liste der fehlenden Merkmale.

| Name | Anforderungen |
|---|---|
| `claude` | `sse4_2`, `node` |
| `opencode` | `sse4_2` |
| `nano` (Qode) | `python3`, `venv` |
| `kicad` | — (`kicad-cli` optional) |
| `picogk` | `docker` |
| `matlab` | `kvm` (Windows-VM via qemu) |
| `solidcraft` | — (Brücke wird zur Laufzeit geprüft) |

Beispiel: auf einer alten CPU ohne SSE4.2 meldet `pruefe("claude")` → `["sse4_2"]`,
während `nano` (Qode) lauffähig bleibt.

## Tests

`tests/test_systemstatus.py` (ohne Netz, Wegwerf-HOME, Attrappen über PATH in einem
Wegwerf-Ordner): CPU-Flags mit/ohne SSE4.2, fehlender Befehl, hängende
Docker-Attrappe (Zeitlimit greift), Ausdrücke `ram_mb>=…`, Datei-Rechte 600,
Exitcodes von `erfuellt`/`fehlt`, und dass `pruefe("claude")` auf alter CPU
`sse4_2` meldet.

## Ausblick

**Stufe 2 — Admin-Plugin (MCP):** Wissensbasis über die Merkmale, Diagnose
(„warum läuft X nicht?") und Änderungen **nur nach Bestätigung**. Programme mit
unerfüllten Anforderungen werden als „abhängig" angezeigt, mit dem Hinweis, das
Admin-Plugin zu nutzen, um die Lücke zu schließen.

**Stufe 3 — Betrieb (Details offen):** WireGuard, eigenes Software-Repo, VMs und
Docker-Images — also die Möglichkeit, fehlende Merkmale gezielt nachzurüsten.
