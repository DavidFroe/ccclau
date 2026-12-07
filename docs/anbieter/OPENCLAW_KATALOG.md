# OpenClaw-Anbieter-Katalog (Analyse)

Quellenbasis: `/root/openclaw-src/` (MIT-Lizenz) — `docs/providers/*.md`,
`extensions/<anbieter>/openclaw.plugin.json`, `docs/auth-credential-semantics.md`.
Maschinenlesbare Version: [`anbieter/katalog.json`](../../anbieter/katalog.json).
Nur Fakten aus den OpenClaw-Quellen; Unklares als `null`. Keine Schlüssel/Secrets.

---

## 1. Übersicht

78 Anbieter (LLM, Bild, Sprache, Video, Embedding; ohne Chat-Kanäle).
API-Stil: `openai` (OpenAI-kompatibel), `anthropic`, `google`, `eigen` (eigene API/lokal).
Fähigkeiten-Vokabular: `text, stream, tools, bild, tts, stt, video, embeddings, rerank`.

| Anbieter | API-Stil | Auth | Fähigkeiten |
|---|---|---|---|
| Abliteration | openai | api_key | text, stream, tools |
| Alibaba (Wan) | eigen | api_key | video |
| Anthropic | anthropic | api_key, abo_cli | text, stream, tools |
| Arcee AI | eigen | api_key | text, stream, tools |
| Baseten | openai | api_key | text, stream, tools |
| Bifrost | eigen | api_key | text, stream, tools |
| BytePlus | openai | api_key | text, stream, tools, video |
| Celeris | eigen | api_key | text (Decision) |
| Cerebras | openai | api_key | text, stream, tools |
| Chutes | openai | api_key, abo_oauth | text, stream, tools |
| ClawRouter | openai | api_key | text, stream, tools, bild, tts, embeddings |
| Cloudflare AI Gateway | eigen | api_key | text, stream, tools |
| Cohere | openai | api_key | text, stream, tools |
| ComfyUI (Comfy Cloud) | eigen | api_key | bild, video |
| Copilot Proxy (VS Code) | eigen | – (lokal) | text, stream, tools |
| Deepgram | eigen | api_key | stt |
| DeepInfra | openai | api_key | text, stream, tools, bild, tts, video, embeddings |
| DeepSeek | openai | api_key | text, stream, tools |
| ElevenLabs | eigen | api_key | tts, stt |
| fal.ai | eigen | api_key | bild, video |
| Fastino | eigen | api_key | text (Decision) |
| Featherless AI | openai | api_key | text, stream, tools |
| Fireworks | openai | api_key | text, stream, tools |
| Fish Audio | eigen | api_key | tts |
| GitHub Copilot | openai | abo_oauth (device) | text, stream, tools, embeddings |
| GMI Cloud | openai | api_key | text, stream, tools |
| Google (Gemini/AI Studio) | google | api_key, abo_oauth | text, stream, tools, bild, tts, video, embeddings |
| Groq | openai | api_key | text, stream, tools |
| Hugging Face | openai | api_key | text, stream, tools |
| InWorld | eigen | api_key | tts |
| Kie AI | eigen | api_key | video |
| Kilo Gateway | openai | api_key | text, stream, tools |
| Kimi Code (Moonshot) | anthropic | api_key | text, stream, tools |
| Levanto Sage | eigen | api_key | text (Decision) |
| Liquid AI | eigen | api_key | text (Decision) |
| LiteLLM | eigen | api_key | text, bild |
| llama.cpp (lokal) | eigen | api_key (opt.) | text, stream, tools, embeddings |
| llmman | eigen | api_key | text |
| LM Studio (lokal) | eigen | api_key (opt.) | text, embeddings |
| LongCat | openai | api_key | text, stream, tools |
| Meta | openai | api_key, abo_oauth (device) | text, stream, tools |
| Microsoft Foundry (Azure) | eigen | api_key, abo_oauth | text, bild |
| MiniMax | eigen | api_key, abo_oauth (device) | text, bild, tts, video |
| Mistral | openai | api_key | text, stream, tools, embeddings, stt |
| Moonshot AI | openai | api_key | text, stream, tools |
| Nace | eigen | api_key | text (Decision) |
| NovitaAI | openai | api_key | text, stream, tools, video |
| NVIDIA | openai | api_key | text, stream, tools |
| Ollama (lokal/Cloud) | eigen | api_key (Cloud) | text, stream, tools, embeddings |
| oMLX (lokal) | eigen | api_key (opt.) | embeddings |
| OpenAI | openai | api_key, abo_oauth (device+pkce) | text, stream, tools, bild, tts, stt, embeddings |
| OpenCode Zen | openai | api_key, abo_oauth (pkce) | text, stream, tools |
| OpenCode Go | openai | api_key, abo_oauth (pkce) | text, stream, tools |
| OpenRouter | openai | api_key, abo_oauth (pkce) | text, stream, tools, bild, tts, video |
| Parallel | eigen | api_key | (Web-Suche) |
| Particle | openai | api_key | text, stream, tools |
| Perplexity | eigen | api_key | (Web-Suche) |
| PixVerse | eigen | api_key | video |
| Qianfan (Baidu) | openai | api_key | text, stream, tools, embeddings |
| Qwen Cloud (DashScope) | openai | api_key | text, stream, tools, video |
| Radius | eigen | api_key, abo_oauth (pkce) | text, stream, tools |
| Requesty | openai | api_key | text, stream, tools |
| Runway | eigen | api_key | video |
| SenseAudio | eigen | api_key | (Media-Understanding) |
| SGLang (lokal) | eigen | api_key (opt.) | text, stream, tools |
| StepFun | openai | api_key | text, stream, tools |
| Synthetic | eigen | api_key | text |
| Tencent (TokenHub/Plan) | openai | api_key | text, stream, tools |
| Together AI | openai | api_key | text, stream, tools, video |
| Venice | openai | api_key | text, stream, tools |
| Vercel AI Gateway | anthropic | api_key | text, stream, tools |
| vLLM (lokal) | eigen | api_key (opt.) | text |
| Volcano Engine (Doubao) | openai | api_key | text, stream, tools, tts |
| Voyage | eigen | api_key | embeddings |
| Vydra | eigen | api_key | bild, tts, video |
| xAI | openai | api_key, abo_oauth (device) | text, stream, tools, bild, tts, stt, video |
| Xiaomi MiMo | openai | api_key | text, stream, tools, tts |
| Z.AI | openai | api_key | text, stream, tools, video |

> „Decision"- und „Media-Understanding"-Fähigkeiten von OpenClaw sind nicht im
> ccclau-Vokabular und daher nicht als eigene Fähigkeiten abgebildet (im Feld in Klammern
> vermerkt). Music-Generation ist ebenfalls nicht im Vokabular.

---

## 2. Abo-Anmeldungen (OAuth / CLI / Abo)

OpenClaw bindet eine Reihe von Anbietern nicht nur per API-Key, sondern über
**Abonnement-Login** an. Technisch drei Muster:

### 2.1 Device-Code (RFC 8628)
Der Nutzer sieht einen Code + URL, bestätigt im Browser, OpenClaw pollt den
Token. Entsteht ein lokales OAuth-Token (Access + Refresh), gespeichert im
geschützten Credential-Store (nicht im Klartext-Profil, dort nur `tokenRef`).

- **OpenAI Codex** — `chatgpt.com/backend-api/codex/responses`; ChatGPT-Abonnement
  (Plus/Pro) statt API-Key. OpenAI unterstützt Abo-OAuth explizit für externe Tools.
- **GitHub Copilot** — Device-Login (Individual) bzw. `device-enterprise`
  (Data-Residency/Enterprise). Modellverfügbarkeit hängt vom GitHub-Plan ab.
- **Meta (Muse Code)** — Device-Code.
- **MiniMax** — Device-Code (Global/CN, Coding Plan).
- **xAI (Grok)** — Device-Code.

### 2.2 Browser / PKCE (Authorization Code + PKCE)
OpenClaw startet einen lokalen Callback, der Nutzer loggt im Browser ein,
der Token wird per PKCE ausgetauscht.

- **OpenAI „Sign in with ChatGPT" (SIWC)** — neben Codex ein zweiter Abo-Weg.
- **Google „Sign in with Google (AI Ultra)"** — ⚠️ Consumer-Gemini-CLI-Login mit
  Google wurde am **2026-06-18 eingestellt**; Antigravity-OAuth ist für
  Drittanbieter untersagt. OpenClaw empfiehlt für Abo-Kontext API-Key oder Vertex.
- **OpenRouter, OpenCode Zen, OpenCode Go, Radius, Chutes** — Browser-Sign-in.
- **Microsoft Foundry** — Entra ID / `az login` (PKCE).

### 2.3 CLI / bestehendes Abo-Token
- **Anthropic** — `abo_cli`: nutzt das lokale Claude-CLI-Anmeldetoken
  (`ANTHROPIC_OAUTH_TOKEN`), d. h. ein bestehendes Claude-Abonnement.
- **Claude Max API Proxy** (Community) — wrappt `claude -p` als lokalen
  OpenAI-kompatiblen Proxy. OpenClaw warnt: drittanbieter-Proxy um ein Abo,
  Nutzungsbedingungen/Risiko liegen beim Nutzer (kein offizieller API-Pfad).

### Was OpenClaw zu Bedingungen/Risiken schreibt
- **Qwen Token Plan**: „Use Token Plan only for interactive OpenClaw sessions.
  Do not select it for cron jobs, unattended scripts, or application backends.
  Alibaba states that non-interactive use can suspend the subscription or revoke
  its API key." → Abo-Tokens dürfen nicht für nicht-interaktive/Backend-Nutzung.
- **Google**: Consumer-CLI-Login eingestellt, Antigravity-OAuth für Dritte verboten
  (siehe 2.2).
- **Claude Max Proxy**: Community-Lösung, kein offizieller Pfad, AGB-Risiko beim Nutzer.
- **GitHub Copilot**: Token nur im lokalen Secret Store, im Profil nur `tokenRef`.

**Gemeinsames Muster:** Abo-Anbindung erzeugt lokale, refreshbare OAuth-Credentials
(teilweise mit DPoC/RFC 9449 Device-Key, `refreshExpiresAt`), die getrennt vom
Klartext-Profil liegen. Viele Abo-Pläne (Qwen Token Plan, Coding-Pläne) sind
**nur für interaktive Nutzung** gedacht — für Cron/Backend ist ein API-Key
vorgesehen.

---

## 3. Empfehlung für ccclau (erste 10–15 Anbieter)

Kriterien: OpenAI-kompatibel, verbreitet, Medienfähigkeiten, Abo-Möglichkeit mit
klarer Erlaubnis.

| # | Anbieter | Begründung |
|---|---|---|
| 1 | **OpenAI** | Referenz-API, OpenAI-kompatibel, alle Medien (bild/tts/stt/embeddings), Abo-OAuth (Codex/SIWC) mit expliziter Erlaubnis für externe Tools. |
| 2 | **Anthropic** | Erstklassige Text/Tools, `anthropic`-Stil, CLI-Abo-Anbindung (bestehendes Claude-Abonnement). |
| 3 | **Google (Gemini)** | Breit, `google`-Stil, viele Medien; Abo via API-Key/Vertex (Consumer-OAuth eingestellt). |
| 4 | **DeepSeek** | OpenAI-kompatibel, verbreitet, günstig, text/stream/tools. |
| 5 | **Mistral** | OpenAI-kompatibel, text/tools/embeddings/stt, Europa. |
| 6 | **Groq** | OpenAI-kompatibel, schnell, verbreitet. |
| 7 | **OpenRouter** | OpenAI-kompatibler Router über viele Modelle + Medien; Abo-PKCE; gute Abdeckung. |
| 8 | **DeepInfra** | OpenAI-kompatibel, breite Medien (bild/tts/video/embeddings). |
| 9 | **Together AI** | OpenAI-kompatibel, text/tools/video. |
| 10 | **xAI** | OpenAI-kompatibel, Medien (bild/tts/stt/video), Abo-Device-Code. |
| 11 | **MiniMax** | Medien (bild/tts/video), Abo-Device-Code (Coding Plan). |
| 12 | **Qwen Cloud (DashScope)** | OpenAI-kompatibel, text/tools/video; Abo (Coding/Standard/Token Plan) — Achtung: nur interaktiv. |
| 13 | **GitHub Copilot** | Abo-Device-Login, OpenAI-kompatibel, embeddings; für Nutzer mit GitHub-Plan. |
| 14 | **Ollama** (lokal) | Lokale Inferenz, OpenAI-kompatibel, embeddings; kein Cloud-Key nötig. |
| 15 | **fal.ai** (Medien) | Bild/Video-Generation, ergänzt die Text-Anbieter um Medien. |

**Kernprinzip:** Die ersten 10–15 decken (a) die drei großen API-Stile
(openai/anthropic/google), (b) OpenAI-kompatible Router für Breite, (c) eine
Medien-Quelle (bild/tts/video) und (d) mindestens eine Abo-Option mit klarer
Erlaubnis (OpenAI Codex/SIWC, GitHub Copilot) sowie einen lokalen Pfad (Ollama) ab.

---

## 4. Wie OpenClaw Anbieter intern abstrahiert — was ccclau übernehmen sollte

### OpenClaw-Modell
Jeder Anbieter ist eine **Extension/Plugin** in `extensions/<anbieter>/` mit:
- `openclaw.plugin.json` (Manifest) — deklarativ:
  - `id`, `categories` (`models`/`media`/`voice`/`web`/`memory`),
  - `providers[]` + `providerNames` (id → Anzeigename),
  - `modelCatalog.providers.<id>`: `baseUrl`, `api` (Stil), `models[]`,
  - `setup.providers[].envVars`,
  - `providerAuthChoices[]` (Auth-Methode, `appGuidedAuth`),
  - `contracts` (welche Fähigkeiten: imageGeneration, speech, video, embedding,
    webSearch, usage, …).
- Capability-Code neben dem Manifest (die eigentliche API-Anbindung).

Der `api`-Wert (`openai-responses`, `openai-completions`, `anthropic-messages`,
`google-generative-ai`, `ollama`, `null`) bestimmt, welcher Client-Adapter genutzt wird.
Credentials (api_key/token/oauth) liegen getrennt im Credential-Store, im Profil nur Referenz.

### Was ccclau übernehmen sollte (Ideen, kein Code)
1. **Ein Katalog statt Code je Anbieter**: deklarative Beschreibungen
   (id, api_stil, base_url, Auth, Fähigkeiten, Modelle) — genau wie das Manifest.
   Das ist im Wesentlichen schon `anbieter/katalog.json`. Neue Anbieter = neuer
   Eintrag, kein neuer Code, solange `api_stil` bekannt ist.
2. **Adapter pro API-Stil, nicht pro Anbieter**: vier Adapter (openai/anthropic/google/eigen)
   reichen für die meisten; `eigen` braucht einen kleinen Provider-spezifischen Hook.
3. **Auth als eigene Schicht**: `api_key` (Env/Header), `abo_oauth`
   (device_code/pkce, refreshbar, getrennter Store + `tokenRef`), `abo_cli`
   (bestehendes CLI-Token), `lokal` (ohne Key), `quiteque` (eigene).
   Abo-Tokens nie im Klartext-Profil, nur Referenz.
4. **Fähigkeiten als Vokabular-Tag** am Anbieter (text/stream/tools/bild/tts/stt/
   video/embeddings/rerank) — erlaubt Routing („wer kann tts?") und verhindert,
   dass OpenClaw-spezifische Kategorien (decision, media-understanding) ungeprüft
   übernommen werden.
5. **AGB-/Nutzungshinweise mitspeichern** (wie Qwen „nur interaktiv", Google
   „Consumer-OAuth eingestellt") — wichtig, damit ccclau Abo-Pläne nicht für
   Cron/Backend einsetzt, wo der Anbieter es verbietet.
6. **`/models`-Endpunkt als Optional**: nur bei OpenAI-kompatiblen Anbietern
   automatisch abrufbar; sonst `null`.
