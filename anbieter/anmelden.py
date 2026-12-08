"""Anbieter anmelden (CLI-Logik, nur Standardbibliothek).

Schlüssel werden per getpass eingegeben (nie Echo, nie in Ausgabe/Log) und in
~/.config/clau/anbieter/<id>.key gespeichert (Ordner 700, Datei 600, atomar).
Der Eintrag selbst (base_url, Pfad zur Schlüsseldatei, Modelle) liegt in
~/.config/clau/anbieter.json (600) — der Schlüssel nie dort.

Abo-Anmeldungen (abo_oauth/abo_cli) laufen über anbieter/abo.py (OAuth) bzw.
abo_cli.py (CLI-Brücke) — `anmelden <id> --abo`, `abmelden <id>`.
Sonderfälle (unabhängig vom Katalog): qwenplan, ollama, vllm.
"""
import getpass
import json
import os
import sys
import urllib.error
import urllib.request

from . import abo as abo_mod
from . import abo_cli
from . import katalog as katalog_mod
from .openai_kompatibel import MODELL_PFAD, OpenAIKompatibel

ABO_HINWEIS = "Keine API-Key-Anmeldung für diesen Anbieter — bitte mit --abo anmelden."
QWENPLAN_WARNUNG = "nur interaktiv – nicht für Bot/Dienste verwenden"


# ── Pfade ────────────────────────────────────────────────────────────────
def config_dir():
    return os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config")


def anbieter_pfad():
    return os.environ.get("CLAU_ANBIETER_FILE") or os.path.join(config_dir(), "clau", "anbieter.json")


def schluessel_verzeichnis():
    return os.path.join(config_dir(), "clau", "anbieter")


def schluessel_pfad(id):
    return os.path.join(schluessel_verzeichnis(), id + ".key")


def _qwenplan_url():
    import providers
    return providers.ANBIETER["qwenplan"]["url"]


# Sonderfälle: feste Einträge, unabhängig vom Katalog.
# base_url None → abfragen (lokal). schluessel_plicht False → Key optional.
SPECIAL = {
    "qwenplan": {"name": "Qwen Token Plan (Alibaba-Abo)", "base_url": None,
                 "art": "api_key", "hinweis": QWENPLAN_WARNUNG, "schluessel_plicht": True},
    "ollama":   {"name": "Ollama (lokal)", "base_url": None,
                 "art": "lokal", "hinweis": "", "schluessel_plicht": False},
    "vllm":     {"name": "vLLM (lokal)", "base_url": None,
                 "art": "lokal", "hinweis": "", "schluessel_plicht": False},
}


def definition(id):
    """Anmelde-Definition für eine id (Sonderfall oder Katalog) oder None.

    dict: {id, name, base_url, art, hinweis, schluessel_plicht}
    """
    if id in SPECIAL:
        d = dict(SPECIAL[id])
        d["id"] = id
        if id == "qwenplan":
            d["base_url"] = _qwenplan_url()
        return d
    e = katalog_mod.eintrag(id)
    if not e:
        return None
    return {"id": id, "name": e.get("name") or id, "base_url": e.get("base_url"),
            "art": "api_key", "hinweis": "", "schluessel_plicht": True}


def _abo_eintraege(id):
    """Alle Abo-Auth-Einträge (abo_oauth/abo_cli) eines Katalog-Anbieters."""
    e = katalog_mod.eintrag(id)
    if not e:
        return []
    return [a for a in (e.get("auth") or []) if a.get("art") in ("abo_oauth", "abo_cli")]


def abo_faehig(id):
    """True, wenn der Katalog eine Abo-Anmeldung (OAuth oder CLI) anbietet."""
    return bool(_abo_eintraege(id))


def abo_art(id):
    """Die Abo-Art aus abo.ABO für eine id (oder None)."""
    e = abo_mod.eintrag(id)
    return e.get("art") if e else None


# ── anbieter.json ────────────────────────────────────────────────────────
def _json_laden():
    pfad = anbieter_pfad()
    if os.path.exists(pfad):
        try:
            with open(pfad, encoding="utf-8") as f:
                roh = json.load(f)
            if isinstance(roh, dict) and isinstance(roh.get("anbieter"), list):
                return roh
        except (OSError, ValueError):
            pass
    return {"anbieter": []}


def _geschuetzt_oeffnen(pfad):
    """Datei von Anfang an mit Rechten 600 anlegen (kein Zeitfenster mit offenen Rechten)."""
    try:
        os.unlink(pfad)
    except FileNotFoundError:
        pass
    fd = os.open(pfad, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    return os.fdopen(fd, "w", encoding="utf-8")


def _json_speichern(roh):
    pfad = anbieter_pfad()
    os.makedirs(os.path.dirname(pfad), exist_ok=True)
    tmp = pfad + ".tmp"
    with _geschuetzt_oeffnen(tmp) as f:
        json.dump(roh, f, ensure_ascii=False, indent=2)
    os.replace(tmp, pfad)


def _key_laden(eintrag):
    """Schlüssel aus Umgebungsvariable oder Schlüsseldatei (nie aus der Datei selbst)."""
    if eintrag.get("schluessel_env"):
        return os.environ.get(eintrag["schluessel_env"], "")
    pfad = eintrag.get("schluessel_datei")
    if not pfad:
        return ""
    pfad = os.path.expanduser(pfad)
    if not os.path.exists(pfad):
        return ""
    with open(pfad, encoding="utf-8") as f:
        return f.read().strip()


def _schluessel_speichern(id, schluessel):
    verz = schluessel_verzeichnis()
    os.makedirs(verz, exist_ok=True)
    os.chmod(verz, 0o700)
    pfad = schluessel_pfad(id)
    tmp = pfad + ".tmp"
    with _geschuetzt_oeffnen(tmp) as f:
        f.write(schluessel)
    os.replace(tmp, pfad)
    return pfad


def _anbieter_objekt(eintrag):
    art = eintrag.get("art", "api_key")
    if art in ("abo", "cli"):
        try:
            key = abo_mod.bearer(abo_mod.token_laden(eintrag["id"]))
        except abo_mod.AboFehler:
            key = ""
    else:
        key = _key_laden(eintrag)
    return OpenAIKompatibel(
        id=eintrag["id"], name=eintrag.get("name") or eintrag["id"],
        base_url=eintrag["base_url"], key=key,
        extra_headers=eintrag.get("header"), max_tokens=eintrag.get("max_tokens", 0),
        ctx=eintrag.get("ctx", 128000), modelle=eintrag.get("modelle", []),
        art=art)


def _modelle_live(obj):
    req = urllib.request.Request(obj.base_url + MODELL_PFAD, headers=obj._header(), method="GET")
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            data = json.loads(r.read().decode("utf-8"))
    except (urllib.error.URLError, OSError, ValueError):
        return []
    return [{"id": str(m.get("id")), "name": m.get("name") or str(m.get("id")),
             "ctx": int(m.get("context_window") or obj.ctx)}
            for m in (data.get("data") or []) if m.get("id")]


# ── Befehle ──────────────────────────────────────────────────────────────
def _anmelden_abo(id, defn, eingabe, ausgabe):
    """Abo-Anmeldung: OAuth-Flow (geraet/pkce) oder CLI-Brücke (cli)."""
    e_abo = abo_mod.eintrag(id)
    art = e_abo.get("art") if e_abo else None

    if art == "cli":
        abo_cli.pruefen(e_abo.get("programm", "claude"), ausgabe)
        roh = _json_laden()
        roh["anbieter"] = [x for x in roh["anbieter"] if x.get("id") != id]
        roh["anbieter"].append({
            "id": id, "typ": "openai_kompatibel", "name": defn["name"],
            "base_url": defn["base_url"], "schluessel_datei": None,
            "art": "cli", "modelle": [],
        })
        _json_speichern(roh)
        ausgabe(f"✓ {id} angemeldet (CLI-Brücke).")
        return 0

    if art in ("geraet", "pkce"):
        cfg = {k: v for k, v in e_abo.items() if k not in ("art", "hinweis")}
        if e_abo.get("hinweis"):
            ausgabe(f"Hinweis: {e_abo['hinweis']}")
        try:
            if art == "geraet":
                rec = abo_mod.geraetecode(cfg, ausgabe=ausgabe)
            else:
                rec = abo_mod.pkce(cfg, ausgabe=ausgabe, eingabe=eingabe)
        except abo_mod.AboFehler as ex:
            ausgabe(str(ex), file=sys.stderr)
            return 1
        abo_mod.token_speichern(id, rec)
        roh = _json_laden()
        roh["anbieter"] = [x for x in roh["anbieter"] if x.get("id") != id]
        roh["anbieter"].append({
            "id": id, "typ": "openai_kompatibel", "name": defn["name"],
            "base_url": defn["base_url"], "schluessel_datei": None,
            "art": "abo", "modelle": [],
        })
        _json_speichern(roh)
        ausgabe(f"✓ {id} per Abo angemeldet.")
        return 0

    ausgabe(f"{id}: {e_abo.get('hinweis', 'Endpunkte fehlen')}", file=sys.stderr)
    return 1


def anmelden(id, schluessel=None, basis=None, abo=False, eingabe=input, ausgabe=print):
    """Anbieter anmelden: API-Key (wie bisher) oder per Abo (--abo)."""
    defn = definition(id)
    if defn is None:
        ausgabe(f"Unbekannter Anbieter: {id} (siehe 'katalog').", file=sys.stderr)
        return 1

    if abo:
        if not abo_faehig(id):
            ausgabe(f"{id} bietet keine Abo-Anmeldung an.", file=sys.stderr)
            return 1
        return _anmelden_abo(id, defn, eingabe, ausgabe)

    if id not in SPECIAL:
        nutz, grund = katalog_mod.nutzbar(id)
        if not nutz:
            ausgabe(f"{id}: {grund}", file=sys.stderr)
            return 1
        if not katalog_mod.api_key_faehig(id):
            ausgabe(ABO_HINWEIS if abo_faehig(id) else "Keine API-Key-Anmeldung möglich.",
                    file=sys.stderr)
            return 1
        if abo_faehig(id):
            ant = eingabe(f"{id}: API-Key oder Abo? (key/abo, Enter=key) ").strip().lower()
            if ant in ("abo", "a"):
                return _anmelden_abo(id, defn, eingabe, ausgabe)

    base = (basis or defn["base_url"] or "").strip()
    if not base:
        base = eingabe(f"Basis-URL für {id} (z. B. http://127.0.0.1:11434/v1): ").strip()
    if not base:
        ausgabe("Keine Basis-URL angegeben.", file=sys.stderr)
        return 1

    if schluessel is None:
        frage = f"API-Key für {id}: " if defn["schluessel_plicht"] \
            else f"API-Key für {id} (optional, Enter = leer): "
        schluessel = getpass.getpass(frage)

    key_pfad = schluessel_pfad(id)
    if schluessel:
        _schluessel_speichern(id, schluessel)
        eintrag_key = key_pfad
    else:
        try:
            os.remove(key_pfad)
        except OSError:
            pass
        eintrag_key = None

    roh = _json_laden()
    roh["anbieter"] = [e for e in roh["anbieter"] if e.get("id") != id]
    roh["anbieter"].append({
        "id": id, "typ": "openai_kompatibel", "name": defn["name"],
        "base_url": base, "schluessel_datei": eintrag_key,
        "art": defn["art"], "modelle": [],
    })
    _json_speichern(roh)

    ausgabe(f"✓ {id} angemeldet ({base}).")
    if defn.get("hinweis"):
        ausgabe(f"Warnung: {defn['hinweis']}")
    return 0


def testen(id, modelle=False, ausgabe=print):
    """gesundheit() + Modellanzahl; mit modelle=True die ersten 20 übernehmen."""
    roh = _json_laden()
    e = next((x for x in roh["anbieter"] if x.get("id") == id), None)
    if e is None:
        ausgabe(f"{id} ist nicht angemeldet.", file=sys.stderr)
        return 1
    g = _anbieter_objekt(e).gesundheit()
    status = g.get("status")
    ausgabe(f"{id}: {status} — {g.get('detail', '')}")
    if status != "ok":
        return 1
    if modelle:
        live = _modelle_live(_anbieter_objekt(e))[:20]
        e["modelle"] = live
        _json_speichern(roh)
        ausgabe(f"{len(live)} Modelle übernommen.")
    return 0


def entfernen(id, ja=False, eingabe=input, ausgabe=print):
    """Eintrag + Schlüsseldatei löschen (vorher bestätigen, --ja überspringt)."""
    roh = _json_laden()
    e = next((x for x in roh["anbieter"] if x.get("id") == id), None)
    if e is None:
        ausgabe(f"{id} ist nicht angemeldet.", file=sys.stderr)
        return 1
    if not ja:
        ant = eingabe(f"{id} wirklich entfernen (ja/nein)? ")
        if ant.strip().lower() not in ("ja", "y", "yes"):
            ausgabe("Abgebrochen.")
            return 1
    roh["anbieter"] = [x for x in roh["anbieter"] if x.get("id") != id]
    _json_speichern(roh)
    pfad = e.get("schluessel_datei")
    if pfad and os.path.exists(os.path.expanduser(pfad)):
        os.remove(os.path.expanduser(pfad))
    ausgabe(f"✓ {id} entfernt.")
    return 0


def abmelden(id, ausgabe=print):
    """Abo-Abmeldung: nur die Token-Datei löschen (Eintrag bleibt)."""
    if abo_mod.token_loeschen(id):
        ausgabe(f"✓ {id} abgemeldet (Token entfernt).")
        return 0
    ausgabe(f"{id} war nicht per Abo angemeldet.", file=sys.stderr)
    return 1


def liste(ausgabe=print):
    """Angemeldete Anbieter mit Live-Status und Auth-Art (key/abo)."""
    roh = _json_laden()
    # QuiteQue kommt aus der clau-Konfiguration (OWL_BASE_URL) und braucht keine Anmeldung
    try:
        import clau_conf
        qq = clau_conf.qq_url()
        if qq and qq != getattr(clau_conf, "PLATZHALTER_QQ", ""):
            ausgabe(f"quiteque\tQuiteQue (aus clau.conf)\t-\t{qq}")
    except Exception:
        pass
    if not roh["anbieter"]:
        ausgabe("Keine weiteren angemeldeten Anbieter (clau --anbieter anmelden <id>).")
        return 0
    for e in roh["anbieter"]:
        art = e.get("art", "api_key")
        auth = "abo" if art in ("abo", "cli") else "key"
        g = _anbieter_objekt(e).gesundheit()
        ausgabe(f"{e['id']}\t{e.get('name', '')}\t{auth}\t{g.get('status')}\t{g.get('detail', '')}")
    return 0


def katalog_suche(suchtext="", ausgabe=print):
    """Katalog durchsuchen: id, name, Stil, Auth-Arten, Fähigkeiten, nutzbar."""
    such = suchtext.lower()
    for e in katalog_mod.laden():
        if such and such not in (e.get("id", "") + " " + e.get("name", "")).lower():
            continue
        nutz, _ = katalog_mod.nutzbar(e.get("id"))
        auth = ",".join(sorted({a.get("art", "") for a in (e.get("auth") or [])}))
        ausgabe(f"{e.get('id')}\t{e.get('name', '')}\t{e.get('api_stil')}\t{auth}"
                f"\t{','.join(e.get('faehigkeiten', []))}\t{'ja' if nutz else 'nein'}")
    return 0
