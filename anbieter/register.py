"""Register: lädt alle Anbieter und löst Modell-IDs auf.

Quellen (in dieser Reihenfolge):
  1. QuiteQue — immer dabei, wenn eine Adresse gesetzt ist (numerische IDs).
  2. anbieter.json — explizit konfigurierte OpenAI-kompatible Anbieter.
  3. Übernahme: vorhandene providers.json + backends.json (gleiche Modell-IDs
     wie heute, z. B. or-kimi-k3, d136) — wird eingelesen, nichts gelöscht.

Schlüssel kommen NUR aus Schlüsseldateien (Rechte 600) oder Umgebungsvariablen,
nie aus anbieter.json. Bei falschen Rechten wird gewarnt (self.warnungen).

Auflösung Modell-ID → (Anbieter, Upstream-Modellname):
  exakte ID  →  Präfix <anbieter-id>:<modell>  →  QuiteQue (unverändert).
"""
import json
import os
import stat
import sys

import clau_conf

from . import abo as abo_mod
from . import verhalten as verhalten_mod
from .basis import Anbieter
from .openai_kompatibel import OpenAIKompatibel
from .quiteque import QuiteQue


def _abo_resolver(aid):
    """Liefert den frischen Abo-Bearer (mit Auto-Refresh); leer bei Fehler."""
    try:
        return abo_mod.bearer(abo_mod.token_laden(aid))
    except abo_mod.AboFehler:
        return ""


def pfad_anbieter():
    return os.environ.get("CLAU_ANBIETER_FILE") or os.path.join(
        os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config"),
        "clau", "anbieter.json")


def _rechte_600(pfad):
    try:
        return stat.S_IMODE(os.stat(pfad).st_mode) == 0o600
    except OSError:
        return False


def _schluessel(eintrag, warnungen):
    """Key aus Schlüsseldatei (600) oder Umgebungsvariable. Niemals aus der Datei selbst."""
    if eintrag.get("schluessel_env"):
        return os.environ.get(eintrag["schluessel_env"], "")
    pfad = eintrag.get("schluessel_datei")
    if not pfad:
        return ""
    pfad = os.path.expanduser(pfad)
    if not os.path.exists(pfad):
        warnungen.append(f"{eintrag.get('id')}: Schlüsseldatei fehlt: {pfad}")
        return ""
    if not _rechte_600(pfad):
        warnungen.append(f"{eintrag.get('id')}: Schlüsseldatei nicht 600: {pfad}")
    with open(pfad, encoding="utf-8") as f:
        return f.read().strip()


class Register:
    def __init__(self, anbieter_pfad=None, ubernahme=True):
        self.pfad = anbieter_pfad or pfad_anbieter()
        self.warnungen = []
        self.anbieter = {}          # id -> Anbieter
        self.qq = None              # QuiteQue-Anbieter (oder None)
        self._map = {}              # exakte Modell-ID -> (Anbieter, Upstream-Name)
        self._modell_verhalten = {}  # exakte Modell-ID -> "verhalten" des Modell-Eintrags
        self.verhalten_art = {}     # anbieter.json "verhalten_art": {art: {...}}
        self._laden_quiteque()
        self._laden_anbieter_json()
        if ubernahme:
            self._ubernahme()

    # ── Quelle 1: QuiteQue ───────────────────────────────────────────────
    def _laden_quiteque(self):
        if clau_conf.qq_url() == clau_conf.PLATZHALTER_QQ:
            return
        self.qq = QuiteQue()
        self.anbieter[self.qq.id] = self.qq

    # ── Quelle 2: anbieter.json ──────────────────────────────────────────
    def _laden_anbieter_json(self):
        if not os.path.exists(self.pfad):
            return
        if not _rechte_600(self.pfad):
            self.warnungen.append(f"anbieter.json nicht 600: {self.pfad}")
        try:
            with open(self.pfad, encoding="utf-8") as f:
                roh = json.load(f)
        except (OSError, ValueError) as e:
            self.warnungen.append(f"anbieter.json nicht lesbar: {e}")
            return
        if isinstance(roh.get("verhalten_art"), dict):
            self.verhalten_art = roh["verhalten_art"]
        for eintrag in roh.get("anbieter", []):
            if eintrag.get("typ") != "openai_kompatibel" or not eintrag.get("base_url"):
                self.warnungen.append(f"Eintrag übersprungen (typ/base_url): {eintrag.get('id')}")
                continue
            if eintrag.get("id") in self.anbieter:
                self.warnungen.append(f"Anbieter-ID doppelt, übersprungen: {eintrag.get('id')}")
                continue
            art = eintrag.get("art", "api_key")
            a = OpenAIKompatibel(
                id=eintrag["id"], name=eintrag.get("name") or eintrag["id"],
                base_url=eintrag["base_url"],
                key=_schluessel(eintrag, self.warnungen),
                extra_headers=eintrag.get("header"),
                max_tokens=eintrag.get("max_tokens", 0),
                ctx=eintrag.get("ctx", 128000),
                modelle=eintrag.get("modelle", []),
                art=art,
                faehigkeiten=tuple(eintrag.get("faehigkeiten") or ("text", "stream")),
                verhalten=eintrag.get("verhalten") if isinstance(eintrag.get("verhalten"), dict) else None,
                key_resolver=(_abo_resolver(eintrag["id"]) if art == "abo" else None))
            self.anbieter[a.id] = a
            self._kartei(a)

    # ── Quelle 3: Übernahme providers.json + backends.json ───────────────
    def _ubernahme(self):
        try:
            import backends
            eintraege = backends.load()
        except Exception as e:
            self.warnungen.append(f"Übernahme providers/backends fehlgeschlagen: {e!r}")
            return
        # nach (url, key) gruppieren → ein Anbieter pro Endpunkt
        gruppen = {}
        for key, ent in eintraege.items():
            gruppen.setdefault((ent["url"], ent.get("api_key", "")), []).append((key, ent))
        for (url, key), liste in gruppen.items():
            extern = next((e[1].get("extern") for e in liste if e[1].get("extern")), None)
            aid = extern or "direkt"
            if aid in self.anbieter:
                aid = f"{aid}-{url.rstrip('/').rsplit('/', 1)[-1] or 'x'}"
            a = OpenAIKompatibel(
                id=aid, name=aid, base_url=url, key=key,
                modelle=[{"id": k, "model": e["model"], "name": e.get("name") or e["model"],
                          "ctx": e.get("ctx", 0),
                          **({"verhalten": e["verhalten"]} if isinstance(e.get("verhalten"), dict) else {})}
                         for k, e in liste],
                art="lokal" if "127.0.0.1" in url or "localhost" in url else "api_key")
            self.anbieter[a.id] = a
            self._kartei(a)

    def _kartei(self, a):
        """Exakte IDs eines Anbieters in die globale Kartei (bestehende bleiben)."""
        for m in a.modelle():
            up = m.get("model") or m["id"]
            if m["id"] not in self._map and isinstance(m.get("verhalten"), dict):
                self._modell_verhalten[m["id"]] = m["verhalten"]
            self._map.setdefault(m["id"], (a, up))

    # ── öffentliche API ──────────────────────────────────────────────────
    def auflösen(self, modell):
        """Modell-ID → (Anbieter, Upstream-Modellname)."""
        if modell in self._map:
            return self._map[modell]
        if ":" in modell:
            pid, rest = modell.split(":", 1)
            if pid in self.anbieter:
                return (self.anbieter[pid], rest)
        if self.qq is not None:
            return (self.qq, modell)
        raise KeyError(f"Modell nicht auflösbar: {modell!r} (kein QuiteQue konfiguriert?)")

    def verhalten(self, modell):
        """Verhalten (Wartezeiten, Wiederholungen, Temperatur …) für eine Modell-ID.
        Liefert (werte, quellen, anbieter_id); unbekanntes Modell → Standard + Umgebung."""
        try:
            a, up = self.auflösen(modell)
        except KeyError:
            werte, quellen = verhalten_mod.zusammensetzen(modell)
            return werte, quellen, ""
        qq_modell = None
        if a is self.qq:
            qq_modell = up if up.isdigit() else (modell.split(":", 1)[1] if modell.startswith("qq:") else up)
        werte, quellen = verhalten_mod.zusammensetzen(
            modell, art=a.art, art_conf=self.verhalten_art,
            anbieter_conf=getattr(a, "verhalten_conf", None),
            modell_conf=self._modell_verhalten.get(modell), qq_modell=qq_modell)
        return werte, quellen, a.id

    def modelle(self):
        """Vereinte Liste für /v1/models: {id, name, owned_by, context_window}."""
        out = []
        gesehen = set()
        for a in self.anbieter.values():
            for m in a.modelle():
                if m["id"] in gesehen:
                    continue
                gesehen.add(m["id"])
                out.append({"id": m["id"], "name": m.get("name") or m["id"],
                            "owned_by": a.id, "context_window": m.get("ctx", 0)})
        return out

    def __iter__(self):
        return iter(self.anbieter.values())

    def __len__(self):
        return len(self.anbieter)
