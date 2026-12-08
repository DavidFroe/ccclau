# Anbieter-Schicht (Phase 1: Vertrag + Gateway, Text)

ccclau bindet Modell-Anbieter direkt an („bare metal"): OpenAI, OpenRouter,
Alibaba/Qwen, Google, DeepSeek, lokale vLLM/Ollama … **QuiteQue ist damit nur
noch ein Anbieter unter vielen.** Ein lokales, OpenAI-kompatibles Gateway
routet nach Modell-ID.

```
 ccclau / owl_proxy ──(CLAU_GATEWAY=1)──▶ clau_gateway (127.0.0.1:7377)
                                              │  POST /v1/chat/completions
                                              │  Routing nach Modell-ID
              ┌───────────────────────────────┼───────────────────────────────┐
              ▼                               ▼                               ▼
         QuiteQue (qq)                  OpenAI (oa)                  OpenRouter (or) …
        numerische IDs                api.openai.com                 lokale vLLM/Ollama …
```

Ohne `CLAU_GATEWAY=1` verhält sich alles exakt wie heute (owl_proxy → QuiteQue/OWL_ROUTES).

## Architektur

- **`anbieter/`** — Paket mit dem Anbieter-Vertrag und den konkreten Anbietern.
  Das Gateway spricht nur mit dem Vertrag, nicht mit konkreten APIs.
- **`clau_gateway.py`** — lokaler HTTP-Server (nur 127.0.0.1), OpenAI-kompatibel.
- **`owl_proxy.py`** — optionaler Schalter: `CLAU_GATEWAY=1` führt auf das Gateway.

## Vertrag (`anbieter/basis.py`)

Klasse `Anbieter` mit:

| Feld | Bedeutung |
|------|-----------|
| `id` | kurzer Anbieter-Identifikator (z. B. `qq`, `oa`) |
| `name` | Anzeigename |
| `art` | `api_key` \| `abo_oauth` \| `abo_cli` \| `lokal` \| `quiteque` |
| `faehigkeiten` | Menge aus `text, stream, tools, bild, tts, stt, video, embeddings, rerank` |

Methoden:

- `modelle() -> list[dict]` — `id`, `name`, `ctx` (und `model` = Upstream-Name).
- `chat(payload, stream)` — `stream=False` liefert ein `dict` (OpenAI-Antwort);
  `stream=True` einen Iterator von Bytes (SSE-Zeilen, **Byte-genau** durchgereicht).
- `gesundheit() -> dict` — mindestens `{status, detail}`; `status`: ok | fehler | offline.
- `medien(endpunkt, body, content_type) -> (status, content_type, daten)` —
  Medien-Aufruf (Phase 2). Body und Content-Type (samt boundary) werden unverändert
  an den Upstream gereicht; Status/Typ/Bytes kommen 1:1 zurück, auch bei 4xx/5xx.

Konkrete Anbieter:

- **`openai_kompatibel.py`** — generisch für alle OpenAI-kompatiblen APIs
  (base_url, Schlüssel, Zusatz-Header, `max_tokens`-Kappung, ctx-Standard).
  Nur Standardbibliothek (urllib), Zeitlimits, zeilenweises Streaming.
- **`quiteque.py`** — QuiteQue als Anbieter: Basis aus `clau_conf.qq_url()`/`OWL_BASE_URL`,
  übliche clau-Header, **unveränderte numerische Modell-IDs** (z. B. `141`, `222`),
  damit alles Bestehende weiter passt.

## Auflösung Modell-ID → (Anbieter, Upstream-Name)

1. **exakte ID** (z. B. `or-kimi-k3`, `d136`, `gpt-x`),
2. sonst **Präfix** `<anbieter-id>:<modell>` (z. B. `oa:gpt-x`),
3. sonst **QuiteQue** (numerische IDs laufen unverändert durch).

## Konfiguration

### `~/.config/clau/anbieter.json` (Pfad: `CLAU_ANBIETER_FILE`, Rechte 600)

```json
{
  "anbieter": [
    {
      "id": "oa",
      "typ": "openai_kompatibel",
      "name": "OpenAI",
      "base_url": "https://api.openai.com/v1",
      "schluessel_datei": "~/.config/clau/anbieter/oa.key",
      "modelle": [{"id": "gpt-…", "ctx": 400000}]
    }
  ]
}
```

- **Schlüssel NUR** in Schlüsseldateien (Rechte 600) oder per Umgebungsvariable
  (`"schluessel_env": "OPENAI_API_KEY"`), **nie** in `anbieter.json`.
- Falsche Rechte (z. B. 644) → Warnung, kein Crash.

### Übernahme ohne Löschen

Vorhandene `providers.json` und `backends.json` werden beim Laden zusätzlich als
Anbieter eingelesen — **mit den gleichen Modell-IDs wie heute** (`or-kimi-k3`, `d136` …).
Nichts wird gelöscht oder umbenannt. QuiteQue ist immer dabei, wenn eine Adresse gesetzt ist.

## Verhalten je Anbieter/Modell (`anbieter/verhalten.py`)

Wartezeiten, Wiederholungen, Slots, Temperatur und Denktiefe kommen aus einer Stelle – bisher standen sie fest
im owl_proxy. Standard = genau die bisherigen owl_proxy-Werte, es ändert sich also nichts ohne Einstellung.

| Feld | Standard | Bedeutung |
|---|---|---|
| `timeout` | 1800 | Sekunden je Anfrage (auch bis zum ersten Token – lokale Modelle brauchen lange für den Prefill) |
| `stream_idle` | 300 | Sekunden Stille im laufenden Stream, dann gilt er als hängend (0 = aus) |
| `heartbeat` | 15 | Sekunden zwischen Pings an den Client |
| `stream_retries` / `ueberlast_retries` | 6 / 10 | Wiederholungen bei Stream-Abbruch / Überlast |
| `slots` | 0 | gleichzeitige Anfragen je Modell (0 = unbegrenzt) |
| `temp_min` / `temp_standard` | – / 0.3 | Mindesttemperatur / Temperatur, wenn der Client keine schickt |
| `denken_aus` | false | „Denken aus“ erlaubt |
| `reasoning_effort` | – | Denktiefe erzwingen |

Rangfolge (spätere gewinnt): Standard → eingebaute Regel (lokale Qwen-Modelle von QuiteQue: `temp_min` 0.6,
`denken_aus`) → `verhalten_art` in `anbieter.json` (je Art: `lokal`, `quiteque`, `api_key`, `abo`) →
`verhalten` am Anbieter-Eintrag bzw. an einer `backends.json`-Quelle → `verhalten` am Modell-Eintrag
(auch `backends.json`) → Umgebung `OWL_*` (wie bisher, z. B. `OWL_PROXY_TIMEOUT`, `OWL_SLOT_LIMITS`).

```json
{"verhalten_art": {"lokal": {"timeout": 3600}},
 "anbieter": [{"id": "tor", "typ": "openai_kompatibel", "base_url": "http://127.0.0.1:8275/v1", "art": "lokal",
               "verhalten": {"slots": 2},
               "modelle": [{"id": "brilliance", "verhalten": {"temp_min": 0.6, "reasoning_effort": "low"}}]}]}
```

Nachsehen: `clau --anbieter verhalten <modell>` (Wert und Quelle je Feld). Das Gateway wendet schon an:
Wartezeit je Modell (vorher fest 300 s), Mindesttemperatur und Denktiefe. Pings, Wiederholungen und Slots
nutzt das Gateway ab dem Umzug des owl_proxy-Übersetzers (Schritt 3).

## Gateway (`clau_gateway.py`)

ThreadingHTTPServer auf `127.0.0.1:${CLAU_GATEWAY_PORT:-7377}` (bindet nur Loopback).

| Endpunkt | Bedeutung |
|----------|-----------|
| `GET /v1/models` | vereinigte Liste: `id`, `name`, `owned_by` (Anbieter), `context_window` |
| `POST /v1/chat/completions` | stream + nicht-stream; Upstream-Fehler mit Status + JSON durchgereicht |
| `POST /v1/images/generations` | Bild (Fähigkeit `bild`) |
| `POST /v1/audio/speech` | Sprachausgabe TTS (`tts`) |
| `POST /v1/audio/transcriptions` | Spracherkennung STT (`stt`) |
| `POST /v1/audio/translations` | Übersetzung STT (`stt`) |
| `POST /v1/embeddings` | Embeddings (`embeddings`) |
| `POST /v1/video/generations` | Video (`video`) |
| `GET /health` | `{status: ok, anbieter: n}` |

Optionaler lokaler Schutz: `CLAU_GATEWAY_TOKEN` (Header `Authorization: Bearer …`).

Steuerung:

```
clau --gateway start | stop | status     # Daemon (PID-Datei unter ${XDG_RUNTIME_DIR:-/tmp})
python3 clau_gateway.py run              # im Vordergrund (Tests/Handbetrieb)
```

## Medien (Phase 2)

Das Gateway leitet die OpenAI-Medien-Endpunkte weiter (Pfade aus `MEDIEN` in
`anbieter/basis.py`, jeweils mit `/v1`-Präfix). Der Request-Body wird **unverändert**
an den aufgelösten Anbieter gereicht — JSON bleibt JSON, multipart bleibt multipart
(inklusive `Content-Type` samt boundary). Die Antwort kommt 1:1 zurück: Status,
`Content-Type`, Bytes und `Content-Length`. Auch Upstream-Fehler (4xx/5xx) werden
mit ihrem Status durchgereicht, nicht verschluckt.

- **Modell-ID**: bei JSON aus `body["model"]`, bei multipart aus dem Formularfeld
  `model`. Wird die Auflösung einen anderen Upstream-Namen liefern, ersetzt das
  Gateway ihn bei JSON in `model`. Bei multipart wird nur ersetzt, wenn der neue
  Name **gleich lang** ist (sonst bliebe der multipart-Body ungültig) — andernfalls
  geht der Body unverändert durch und der Upstream sieht den Gateway-Namen.
- **Fähigkeit**: kann der aufgelöste Anbieter die Endpunkt-Fähigkeit nicht
  (`bild`/`tts`/`stt`/`embeddings`/`video`), antwortet das Gateway mit
  `400 {"error":{"message":"Anbieter X kann <fähigkeit> nicht"}}`.
- **Upload-Limit**: `CLAU_GATEWAY_MAX_UPLOAD` (Standard 100 MB) — größer wird mit
  `413` abgewiesen. Antwort-Limit auf Anbieterseite: 200 MB, Zeitlimit 600 s.

Beispiele gegen `127.0.0.1:7377` (ggf. mit `Authorization: Bearer …`):

```bash
# Bild (JSON)
curl -s http://127.0.0.1:7377/v1/images/generations \
  -H 'Content-Type: application/json' \
  -d '{"model":"qq","prompt":"eine Katze","n":1}'

# TTS (JSON → Audio-Bytes, z. B. mp3)
curl -s http://127.0.0.1:7377/v1/audio/speech \
  -H 'Content-Type: application/json' \
  -d '{"model":"qq","input":"Hallo","voice":"alloy"}' -o out.mp3

# STT (multipart: Datei + model)
curl -s http://127.0.0.1:7377/v1/audio/transcriptions \
  -F 'model=qq' -F 'file=@aufnahme.wav' -F 'language=de'

# Embeddings (JSON)
curl -s http://127.0.0.1:7377/v1/embeddings \
  -H 'Content-Type: application/json' \
  -d '{"model":"qq","input":"hallo welt"}'
```

## owl_proxy-Anbindung (umschaltbar, Standard AUS)

`CLAU_GATEWAY=1` → `owl_proxy` nutzt das Gateway statt QuiteQue/OWL_ROUTES als Ziel
(`OWL_BASE` wird auf `http://127.0.0.1:${CLAU_GATEWAY_PORT:-7377}/v1` gesetzt).
Ohne Schalter: unverändert.

## CLI

```
python3 -m anbieter liste              # angemeldete Anbieter mit Live-Status
python3 -m anbieter modelle            # vereinigte Modell-IDs
python3 -m anbieter pruefen [id]       # gesundheit() je Register-Anbieter
```

## Anbieter anmelden (Phase 3)

Anbieter werden aus dem Katalog (`anbieter/katalog.json`, 78 Einträge) oder als
Sonderfall angemeldet. Der API-Key wird per `getpass` eingegeben (kein Echo),
in `~/.config/clau/anbieter/<id>.key` gespeichert (Ordner 700, Datei 600, atomar)
und **nie** in `anbieter.json` oder in einer Ausgabe/Log.

```
clau --anbieter katalog [text]         # Katalog durchsuchen (id, Stil, Auth, nutzbar)
clau --anbieter anmelden <id>          # anmelden (API-Key per getpass)
clau --anbieter testen <id> [--modelle]  # gesundheit() + Modellanzahl; --modelle übernimmt 20
clau --anbieter entfernen <id> [--ja]  # Eintrag + Schlüsseldatei löschen
clau --anbieter liste                  # angemeldete Anbieter mit Live-Status
```

Typischer Ablauf:

```
$ clau --anbieter katalog groq
groq  Groq  openai  api_key  text,stream,tools  ja

$ clau --anbieter anmelden groq
API-Key für groq:            # getpass, nicht sichtbar
✓ groq angemeldet (https://api.groq.com/openai/v1).

$ clau --anbieter testen groq --modelle
groq: ok — 213 Modelle
213 Modelle übernommen.

$ clau --anbieter liste
groq  Groq  ok  213 Modelle
```

Regeln:

- **Nur `api_stil: openai`** ist jetzt sofort nutzbar (läuft über `OpenAIKompatibel`).
  `anthropic`/`google`/`eigen` werden abgelehnt: „API-Stil X noch nicht unterstützt".
- **Abo-Anmeldungen** (`abo_oauth`/`abo_cli`) laufen seit **Phase 4b** über
  `anmelden <id> --abo` (siehe Abschnitt „Abo-Anmeldung" unten).
- **Sonderfälle** (unabhängig vom Katalog): `qwenplan` (Basis aus `providers.py`,
  Warnung „nur interaktiv – nicht für Bot/Dienste verwenden"), `ollama`/`vllm`
  (lokal, Basis-URL wird abgefragt, Key optional).

## Abo-Anmeldung (Phase 4b)

Anbieter mit Abo-Login werden per OAuth angemeldet — ohne API-Key. Die
OAuth-Konstanten (Endpunkte, `client_id`, Scopes, Ablauf) stammen **ausschließlich**
aus OpenClaw (MIT-Lizenz, `extensions/*/…`); die Herkunft steht je Anbieter im
Kommentar in `anbieter/abo.py`. Drei Arten:

- **`geraet`** — RFC 8628 Device-Flow: clau zeigt Code + URL, der Nutzer meldet
  sich im Browser an, clau pollt den Token-Endpunkt (`interval`/`slow_down`/`expires_in`).
- **`pkce`** — Authorization-Code + PKCE (S256): clau zeigt die Autorisierungs-URL;
  der Rückruf kommt per lokalem Server auf `127.0.0.1` (Zufallsport) **oder** wird
  als komplette URL von Hand eingefügt (der Server hat keinen Browser). `state` wird geprüft.
- **`cli`** — Brücke über ein externes CLI (Anthropic → offizielles `claude`); die
  Anmeldung läuft dort selbst (`/login`), clau prüft nur und nutzt es als Brücke.
  Kein Token-Auslesen aus fremden Dateien.

Der Token wird in `~/.config/clau/anbieter/<id>.token` (Rechte 600) gespeichert und
bei Ablauf < 60 s automatisch aufgefrischt. **Token/Secrets tauchen nie in
Ausgaben, Logs oder Fehlermeldungen auf.** Zeitlimit: 30 s je Anfrage.

```
clau --anbieter anmelden <id> --abo   # Abo/OAuth (oder CLI-Brücke)
clau --anbieter abmelden <id>         # Token-Datei löschen
clau --anbieter testen <id>           # nutzt das (frische) Token
clau --anbieter liste                 # zeigt je Anbieter „abo" oder „key"
```

Bietet der Katalog für einen Anbieter **beides** (API-Key und Abo), wird ohne
`--abo` gefragt („API-Key oder Abo?"). Bekannte Hinweise (z. B. „Qwen Token Plan
nur interaktiv", „Google-Consumer-OAuth von Google eingestellt") werden nur als
Hinweistext beim Anmelden angezeigt — es wird nichts gesperrt.

**Keine Geheimnisse im Repo:** Client-Secrets stehen nicht im Code. Wo ein Anbieter eins braucht
(z. B. Google), kommt es aus der Umgebung bzw. `~/.config/clau/clau.conf`:
`CLAU_ABO_<ID>_CLIENT_ID` und `CLAU_ABO_<ID>_CLIENT_SECRET` (ID in Großbuchstaben, `-` → `_`),
etwa `CLAU_ABO_GOOGLE_CLIENT_ID`. Diese Werte überschreiben auch die Tabelle in `anbieter/abo.py`.

| Anbieter | Art | Hinweis |
|----------|-----|---------|
| github-copilot | geraet | Kein Refresh-Token — bei Ablauf neu anmelden. |
| xai | geraet | Endpunkte per Discovery. |
| radius | geraet | (Katalog sagt „pkce", OpenClaw-Code sagt device.) |
| opencode-go | geraet | JSON-Body. |
| minimax | geraet | Region „global"; für CN: account.minimaxi.com. |
| chutes | pkce | `client_id` ist hier nicht fest. |
| openrouter | pkce | Liefert einen API-Key statt eines OAuth-Tokens. |
| google | pkce | Consumer-OAuth von Google eingestellt; DPoP (ES256) nötig — evtl. nicht nutzbar. |
| openai | unbekannt | Endpunkte fehlen: Autorisierungs-URL/Codex-Device nicht eindeutig. |
| meta | unbekannt | Endpunkte fehlen (kein OpenClaw-Quelltext). |
| microsoft-foundry | unbekannt | Endpunkte fehlen (Entra/az, kein OpenClaw-Quelltext). |
| opencode | unbekannt | Endpunkte fehlen (eigene Zen-Console, nicht eingelesen). |
| anthropic | cli | Anmeldung über das offizielle claude-CLI (`/login`). |

## Phasenplan

- **Phase 1 (erledigt):** Grundgerüst + Text — Vertrag, generischer OpenAI-Anbieter,
  QuiteQue, Register mit Übernahme, Gateway, owl_proxy-Schalter, Tests.
- **Phase 2 (erledigt):** Medien (Bild/Audio/Video/Embeddings) — `medien()`, Gateway-Routen, Tests.
- **Phase 3 (erledigt):** Katalog aus OpenClaw + `clau --anbieter` (anmelden/testen/
  entfernen/liste/katalog) für OpenAI-kompatible Anbieter per API-Key.
- **Phase 4b (erledigt):** Abo-Anmeldungen (`abo_oauth`/`abo_cli`) — Device/PKCE/CLI,
  Token-Datei 600, Auto-Refresh, `--abo`/`abmelden`, Register nutzt frische Tokens.
- **Phase 4 (rest):** weitere API-Stile (`anthropic`/`google`/`eigen`).
