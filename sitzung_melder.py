#!/usr/bin/env python3
"""Meldungen des Sitzungsdienstes an den Nutzer: Telegram, im Namen des Bots (kein Umweg über das Modell des Bots).

Stufen (rollen.json, subagent/debug; jede Stufe enthält die höheren):
  0  alles, was der Harness ausgibt (Werkzeugaufrufe, Ergebnisse, Text)
  1  die Zwischenmeldung bei jedem Denkschritt (Text des Assistenten)
  2  wenn ein Punkt des Plans erledigt ist (PLAN.md, Tagebuch)
  3  nur der Endbericht (und Rückfragen, Fehler)
Dazu die Statusmeldung (rollen.json, nanobot/statusmeldung, Minuten): läuft eine Sitzung, kommt „ich bin seit …
an …, bin noch dran“.
Meldungen werden gesammelt und höchstens alle paar Sekunden als eine Nachricht gesendet.
"""
import json
import os
import queue
import threading
import time
import urllib.parse
import urllib.request

FRONT = os.path.join(os.path.expanduser("~"), ".local", "share", "clau", "front")
SAMMEL_SEKUNDEN = 4
MAX_ZEICHEN = 3500


def empfaenger():
    """[(token, chat_id)] aller Bots mit Telegram, an die erlaubten Direktchats (nur Zahlen-IDs)."""
    aus = []
    try:
        namen = sorted(os.listdir(FRONT))
    except OSError:
        return aus
    for n in namen:
        try:
            with open(os.path.join(FRONT, n, "config.json"), encoding="utf-8") as f:
                tg = (json.load(f).get("channels") or {}).get("telegram") or {}
        except (OSError, ValueError):
            continue
        tok = (tg.get("token") or "").strip()
        if not tg.get("enabled") or not tok:
            continue
        for i in tg.get("allowFrom") or []:
            i = str(i).split("|")[0].strip()
            if i.lstrip("-").isdigit():
                aus.append((tok, i))
    return aus


def _senden(text):
    for tok, chat in empfaenger():
        try:
            daten = urllib.parse.urlencode({"chat_id": chat, "text": text[:4000]}).encode()
            urllib.request.urlopen(urllib.request.Request(
                "https://api.telegram.org/bot%s/sendMessage" % tok, data=daten), timeout=20).read()
        except Exception:
            pass          # Token und Fehlertext nie ausgeben


class Melder:
    def __init__(self, senden=_senden, sammel_s=SAMMEL_SEKUNDEN):
        self._senden = senden
        self._sammel_s = sammel_s
        self._q = queue.Queue()
        self._t = threading.Thread(target=self._lauf, daemon=True)
        self._t.start()

    def melden(self, text):
        text = (text or "").strip()
        if text:
            self._q.put(text)

    def _lauf(self):
        while True:
            teile = [self._q.get()]
            ende = time.time() + self._sammel_s
            while time.time() < ende:
                try:
                    teile.append(self._q.get(timeout=max(0.05, ende - time.time())))
                except queue.Empty:
                    break
            block = ""
            for t in teile:
                if block and len(block) + len(t) + 2 > MAX_ZEICHEN:
                    self._senden(block)
                    block = ""
                block = (block + "\n\n" + t).strip()[:MAX_ZEICHEN]
            if block:
                self._senden(block)


def dauer_text(sekunden):
    m = int(sekunden // 60)
    if m < 1:
        return "wenigen Sekunden"
    if m < 60:
        return "%d Min" % m
    return "%d Std %02d Min" % (m // 60, m % 60)


def kurz(v, n=160):
    v = " ".join(str(v).split())
    return v if len(v) <= n else v[:n - 1] + "…"


def ereignis_texte(ev):
    """Zerlegt ein stream-json-Ereignis in [(stufe, art, text)] – art: denken | text | werkzeug | ergebnis | ende.
    Stufe 0 = nur bei „alles“, 1 = ab Denkschritt-Meldungen, 3 = Endbericht."""
    aus = []
    typ = ev.get("type")
    msg = ev.get("message") if isinstance(ev.get("message"), dict) else {}
    inhalt = msg.get("content")
    if typ == "assistant" and isinstance(inhalt, list):
        for b in inhalt:
            if not isinstance(b, dict):
                continue
            if b.get("type") == "thinking" and b.get("thinking"):
                aus.append((0, "denken", kurz(b["thinking"], 400)))
            elif b.get("type") == "text" and (b.get("text") or "").strip():
                aus.append((1, "text", kurz(b["text"], 700)))
            elif b.get("type") == "tool_use":
                aus.append((0, "werkzeug", "%s %s" % (b.get("name", "?"), kurz(json.dumps(b.get("input"), ensure_ascii=False), 140))))
    elif typ == "user" and isinstance(inhalt, list):
        for b in inhalt:
            if isinstance(b, dict) and b.get("type") == "tool_result":
                c = b.get("content")
                if isinstance(c, list):
                    c = " ".join(x.get("text", "") for x in c if isinstance(x, dict))
                aus.append((0, "ergebnis", kurz(c or "", 200)))
    elif typ == "result" and ev.get("result"):
        aus.append((3, "ende", str(ev["result"]).strip()[:3000]))
    return aus


def plan_haken(text):
    """(erledigt, gesamt) aus einer Markdown-Checkliste."""
    erl = ges = 0
    for z in (text or "").splitlines():
        z = z.strip().lower()
        if z.startswith(("- [x]", "* [x]")):
            erl += 1
            ges += 1
        elif z.startswith(("- [ ]", "* [ ]")):
            ges += 1
    return erl, ges
