"""Verhalten je Anbieter/Modell: Wartezeiten, Wiederholungen, Slots, Temperatur, Denktiefe.

Bisher standen diese Werte fest im owl_proxy (für langsame lokale Modelle erprobt). Jetzt kommen sie aus
einer Stelle und gelten für jeden Weg (owl_proxy, Gateway, später Bot und pi).

Rangfolge (spätere gewinnt):
  1. STANDARD                      – genau die bisherigen owl_proxy-Werte, für alle gleich
  2. eingebaute Modellregeln       – lokale Qwen-Modelle von QuiteQue: Temperatur ≥ 0,6, „Denken aus“ möglich
  3. anbieter.json "verhalten_art" – je Art (lokal, quiteque, api_key, abo …)
  4. Anbieter-Eintrag "verhalten"  – anbieter.json-Eintrag oder backends.json-Quelle
  5. Modell-Eintrag "verhalten"    – einzelnes Modell (anbieter.json "modelle", backends.json-Eintrag)
  6. Umgebung OWL_*                – wie bisher: ausdrücklich gesetzt gilt für alle

Felder:
  timeout            Sekunden je Anfrage (auch bis zum ersten Token)           1800
  stream_idle        Sekunden Stille im laufenden Stream, dann gilt er als hängend (0 = aus)  300
  heartbeat          Sekunden zwischen Pings an den Client                      15
  stream_retries     Wiederholungen bei abgebrochenem Stream                    6
  ueberlast_retries  Wiederholungen bei Überlast (429/503, ~6 min)              10
  slots              gleichzeitige Anfragen je Modell (0 = unbegrenzt)          0
  temp_min           Mindesttemperatur (None = keine)                           None
  temp_standard      Temperatur, wenn der Client keine schickt (None = keine setzen)  0.3
  denken_aus         „Denken aus“ (enable_thinking=false) erlaubt               False
  reasoning_effort   Denktiefe erzwingen (low|medium|high|xhigh, leer = nein)   ""
"""
import os

STANDARD = {
    "timeout": 1800,
    "stream_idle": 300,
    "heartbeat": 15.0,
    "stream_retries": 6,
    "ueberlast_retries": 10,
    "slots": 0,
    "temp_min": None,
    "temp_standard": 0.3,
    "denken_aus": False,
    "reasoning_effort": "",
}

# Lokale Qwen-Modelle hinter QuiteQue (bisher QWEN_LOKAL im owl_proxy)
QWEN_LOKAL = {"120", "121", "122", "126", "129", "137", "139", "141", "142"}
QWEN_REGEL = {"temp_min": 0.6, "denken_aus": True}

_ZAHL = {"timeout": int, "stream_idle": int, "heartbeat": float, "stream_retries": int,
         "ueberlast_retries": int, "slots": int}
_UMGEBUNG = {"timeout": "OWL_PROXY_TIMEOUT", "stream_idle": "OWL_STREAM_IDLE", "heartbeat": "OWL_PROXY_HEARTBEAT",
             "stream_retries": "OWL_STREAM_RETRIES", "ueberlast_retries": "OWL_UEBERLAST_RETRIES",
             "reasoning_effort": "OWL_REASONING_EFFORT"}


def _bereinigt(d):
    """Nur bekannte Felder, Zahlen geprüft; Unbrauchbares fällt weg (nie eine Ausnahme)."""
    aus = {}
    for k, v in (d or {}).items():
        if k not in STANDARD:
            continue
        if k in _ZAHL:
            try:
                v = _ZAHL[k](v)
            except (TypeError, ValueError):
                continue
            if v < 0:
                continue
        elif k in ("temp_min", "temp_standard"):
            if v is not None:
                try:
                    v = float(v)
                except (TypeError, ValueError):
                    continue
        elif k == "denken_aus":
            v = bool(v)
        elif k == "reasoning_effort":
            v = str(v or "").strip()
            if v and v not in ("low", "medium", "high", "xhigh", "max"):
                continue
        aus[k] = v
    return aus


def _slots_aus_umgebung(modell):
    """OWL_SLOT_LIMITS="121=3,126=1" → Slots für dieses Modell oder None."""
    for teil in (os.environ.get("OWL_SLOT_LIMITS") or "").split(","):
        k, _, v = teil.strip().partition("=")
        if k.strip() == str(modell) and v.strip().isdigit():
            return int(v)
    return None


def zusammensetzen(modell, art="", art_conf=None, anbieter_conf=None, modell_conf=None, qq_modell=None):
    """Gemischtes Verhalten für ein Modell. qq_modell: QuiteQue-ID für die eingebauten Regeln.
    Liefert (werte, quellen) – quellen nennt je Feld, woher der Wert kommt."""
    werte, quellen = dict(STANDARD), {k: "standard" for k in STANDARD}

    def mischen(d, quelle):
        for k, v in _bereinigt(d).items():
            werte[k] = v
            quellen[k] = quelle

    if qq_modell is not None and str(qq_modell) in QWEN_LOKAL:
        mischen(QWEN_REGEL, "regel:qwen-lokal")
    mischen((art_conf or {}).get(art), "art:" + art if art else "art")
    mischen(anbieter_conf, "anbieter")
    mischen(modell_conf, "modell")
    umg = {}
    for k, var in _UMGEBUNG.items():
        if os.environ.get(var, "").strip():
            umg[k] = os.environ[var].strip()
    if werte["temp_min"] is not None and os.environ.get("OWL_QWEN_TEMP_MIN", "").strip():
        umg["temp_min"] = os.environ["OWL_QWEN_TEMP_MIN"].strip()   # wie bisher: nur wo eine Mindesttemperatur gilt
    s = _slots_aus_umgebung(modell)
    if s is not None:
        umg["slots"] = s
    mischen(umg, "umgebung")
    return werte, quellen


def anwenden(payload, werte):
    """Chat-Anfrage (OpenAI-Format) an das Verhalten anpassen – nur was der Client nicht selbst bestimmt hat,
    außer der Mindesttemperatur (Qwen lokal wird darunter unbrauchbar). Ändert payload, liefert es zurück."""
    t = payload.get("temperature")
    if werte.get("temp_min") is not None and (t is None or t < werte["temp_min"]):
        payload["temperature"] = werte["temp_min"]
    if werte.get("reasoning_effort") and "reasoning_effort" not in payload:
        payload["reasoning_effort"] = werte["reasoning_effort"]
    return payload
