# Auftrag an systemstatus — Systemspezifikation erfassen (Stufe 1 Admin-Plugin, 2026-12-07)

Idee (David): ccclau führt eine Statusdatei, welche Spezifikationen das System erfüllt. Programme/Plugins mit unerfüllten Anforderungen werden als „abhängig“ angezeigt, mit dem Hinweis, das (spätere) Admin-Plugin zu nutzen. Muss überall laufen, auch nur mit Qode (nano), ohne Claude Code.

Erst lesen: in `clau.sh` `_cpu_alt`, `_cpu_alt_hinweis`, `_ensure_nano`; `plugins/README.md`; `tests/test_altcpu.py`.

## Erwartet
1. `systemstatus.py` (nur Standardbibliothek, Python 3.8+, Linux; auf anderen Systemen sauber „unbekannt“): ermittelt als Merkmale (id → wahr/falsch/Wert):
   `sse4_2`, `avx`, `avx2` (aus /proc/cpuinfo, Pfad per `CLAU_CPUINFO` überschreibbar), `ram_mb`, `ram_frei_mb`, `swap_mb`, `platte_frei_mb` (Home), `python3`, `pip`, `venv`, `node`, `npm`, `git`, `docker` (Befehl da + Daemon erreichbar, nur `docker info` mit Zeitlimit), `kvm` (/dev/kvm), `wireguard` (Schnittstelle wg* vorhanden oder `wg` Befehl), `tmux`, `sudo`, `quiteque` (GET $OWL_BASE_URL/v1/models mit Zeitlimit 3 s, Adresse aus Umgebung bzw. ~/.config/clau/clau.conf; nie fest im Code).
   Keine Messung darf hängen (Zeitlimits), nichts installieren, nichts verändern, kein sudo.
2. Schreibt `~/.config/clau/system.json` (Zeitstempel, Rechnername gekürzt auf Hash, Merkmale) — Rechte 600. Befehle: `python3 systemstatus.py pruefen` (neu messen + schreiben + kurze Tabelle), `zeigen` (aus Datei), `erfuellt <merkmal>...` (Exit 0/1, für Skripte), `fehlt <merkmal>...` (gibt fehlende aus).
   Merkmal-Ausdrücke: `sse4_2`, `docker`, `ram_mb>=2048`.
3. Anforderungen der Harnesses in einer Datei `anforderungen.json`: claude → `["sse4_2","node"]`, opencode → `["sse4_2"]`, nano (Qode) → `["python3","venv"]`, plus Plugins kicad → `[]` (kicad-cli optional), picogk → `["docker"]`, matlab/solidcraft → nach Lage im Code. Funktion `pruefe(name)` → Liste fehlender Merkmale.
4. In `clau.sh` nur minimal: Befehl `clau --systemstatus` ruft `systemstatus.py pruefen` auf (Hilfe-Zeile ergänzen). `_cpu_alt` NICHT umbauen (kommt später).
5. Tests `tests/test_systemstatus.py` (ohne Netz, Wegwerf-HOME, Attrappen über PATH in einem Wegwerf-Ordner; NIEMALS durch Symlinks in echte Dateien schreiben — erst löschen, dann Attrappe anlegen): cpuinfo mit/ohne sse4_2, fehlender Befehl, docker-Attrappe die hängt → Zeitlimit greift, Ausdruck `ram_mb>=…`, Datei hat Rechte 600, `erfuellt`/`fehlt` Exitcodes, `pruefe("claude")` meldet sse4_2 auf alter CPU.
6. Kurze Doku `docs/SYSTEMSTATUS.md` inkl. Ausblick Stufe 2 (Admin-MCP: Wissensbasis, Diagnose, Änderungen nur nach Bestätigung) und Stufe 3 (WireGuard, Software-Repo, VMs, Docker — Details offen).

## Regeln
Nicht committen. `plugins.py` NICHT ändern (anderer Agent arbeitet daran). Keine IPs/Tokens (Beispiel 203.0.113.7). Alle `tests/test_*.py` grün. Fortschritt mit `clau --fortschritt set` melden.
