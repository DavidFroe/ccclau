# Auftrag an datenschutz — 2026-12-06

Erst `subagenten/subagent_datenschutz.md` lesen, dann diesen Auftrag.

## T-023 (Pflege): Repo-Hygiene
Prüfen (nur melden): `DavidFroe/ella-native` (öffentlich), `DavidFroe/Propellerlabs-Coder`, `DavidFroe/Strix`, `DavidFroe/whatson`,
`DavidFroe/ContainerGott`, `DavidFroe/kartoffelFax-`, `DavidFroe/MathGuard`, `DavidFroe/ccclau` (nur Nachkontrolle), `DavidFroe/witheRAG` (privat).
Bekannt (nicht erneut suchen, nur bestätigen und Fundstellen nennen): `ella-native/CLAUDE.md` enthält ein Passwort im Klartext, interne IPs und Pfade.

### Muster
```
git log --all -p --no-color -G'(passw|secret|token|api[_-]?key)' | grep -aiE '^[+-].*(passw|secret|token|api[_-]?key)'
git grep -nIE '\b(10|11|192\.168)\.[0-9]+\.[0-9]+\.[0-9]+\b' $(git rev-list --all)
git log --all --format='%ae' | sort | uniq -c
```
