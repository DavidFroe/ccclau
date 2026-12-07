### Admin (Diagnose und Wissensbasis)

Wofür: Ich schaue, wie es dem System geht, und suche in der Wissensbasis nach Rezepten und Lösungen.

Was ich damit kann:
- `system_status` zeigt CPU, RAM, Swap, Platte, Befehle und Dienste als Tabelle.
- `diagnose` liest Speicher, größte Prozesse, Platte, Docker-Container und fehlgeschlagene Dienste.
- `fehlende_voraussetzungen` listet, welche Abhängigkeiten fehlen.
- `rezept_suchen` und `rezept_zeigen` finden und zeigen Rezepte aus der Wissensbasis.
- `vorschlag` gibt zu einem fehlenden Merkmal passende Rezepte und Befehle als Text.
- `wg_status` zeigt WireGuard (Peers, Handshake, rx/tx) – der private Schlüssel wird verworfen.

Beispiele: „Wie viel RAM ist frei?“ · „Warum läuft der Dienst nicht?“ · „Was ist mit WireGuard los?“

Grenzen: Nur lesen und beraten. Ich führe keine Befehle aus, ändere nichts und berühre keine Schlüssel.
