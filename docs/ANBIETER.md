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
- `medien(endpunkt, body, content_type)` — Platzhalter, wirft `NotImplementedError` (Phase 2).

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

## Gateway (`clau_gateway.py`)

ThreadingHTTPServer auf `127.0.0.1:${CLAU_GATEWAY_PORT:-7377}` (bindet nur Loopback).

| Endpunkt | Bedeutung |
|----------|-----------|
| `GET /v1/models` | vereinigte Liste: `id`, `name`, `owned_by` (Anbieter), `context_window` |
| `POST /v1/chat/completions` | stream + nicht-stream; Upstream-Fehler mit Status + JSON durchgereicht |
| `GET /health` | `{status: ok, anbieter: n}` |

Optionaler lokaler Schutz: `CLAU_GATEWAY_TOKEN` (Header `Authorization: Bearer …`).

Steuerung:

```
clau --gateway start | stop | status     # Daemon (PID-Datei unter ${XDG_RUNTIME_DIR:-/tmp})
python3 clau_gateway.py run              # im Vordergrund (Tests/Handbetrieb)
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
- **Abo-Anmeldungen** (`abo_oauth`/`abo_cli`, z. B. GitHub Copilot) folgen in
  **Phase 4b** — bis dahin: „Abo-Anmeldung folgt in Phase 4b; bitte API-Key verwenden."
- **Sonderfälle** (unabhängig vom Katalog): `qwenplan` (Basis aus `providers.py`,
  Warnung „nur interaktiv – nicht für Bot/Dienste verwenden"), `ollama`/`vllm`
  (lokal, Basis-URL wird abgefragt, Key optional).

## Phasenplan

- **Phase 1:** Grundgerüst — Vertrag, generischer OpenAI-Anbieter, QuiteQue,
  Register mit Übernahme, Gateway, owl_proxy-Schalter, Tests.
- **Phase 2:** Medien (Bild/Audio/Video/Embeddings) — `medien()` wird implementiert.
- **Phase 3 (hier):** Katalog aus OpenClaw + `clau --anbieter` (anmelden/testen/
  entfernen/liste/katalog) für OpenAI-kompatible Anbieter per API-Key.
- **Phase 4:** Abo-Anmeldungen (`abo_oauth`/`abo_cli`) — **4b**; weitere API-Stile
  (`anthropic`/`google`/`eigen`).
