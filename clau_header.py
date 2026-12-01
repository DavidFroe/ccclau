"""Freie Eingaben (Sitzungs-, Projekt-, Benutzernamen) sicher machen — die EINE Stelle dafür.

    header_wert(v)          sicherer HTTP-Header-Wert (reines ASCII, eine Zeile, höchstens 80 Zeichen)
    anzeigename(v)          sicherer Anzeigename (gültiges UTF-8, Umlaute bleiben, eine Zeile)
    aktivitaets_header()    die X-…-Header aus OWL_HDR_*

    python3 clau_header.py header <wert>...    je Wert eine Zeile
    python3 clau_header.py name <wert>         eine Zeile (leer, wenn nichts übrig bleibt)
"""
import os
import sys
import unicodedata

MAX_LAENGE = 80
UNBENANNT = "unbenannt"
UMLAUTE = {"ä": "ae", "ö": "oe", "ü": "ue", "Ä": "Ae", "Ö": "Oe", "Ü": "Ue", "ß": "ss", "ẞ": "SS"}
# diese Header verlangt QuiteQue; sie werden immer geschickt
PFLICHT = ("X-Agent-Tool", "X-Request-Context", "X-Project")
AKTIVITAET = (("OWL_HDR_AGENT_TOOL", "X-Agent-Tool"), ("OWL_HDR_REQUEST_CONTEXT", "X-Request-Context"),
              ("OWL_HDR_PROJECT", "X-Project"), ("OWL_HDR_USER", "X-User"))


def reparieren(wert):
    """Gültiger Text: Bytes aus Umgebung/Argumenten, die kein UTF-8 sind, werden zu U+FFFD."""
    if wert is None:
        return ""
    if isinstance(wert, bytes):
        return wert.decode("utf-8", "replace")
    wert = str(wert)
    try:
        roh = os.fsencode(wert)             # holt die Original-Bytes aus Surrogaten (\udcc3) zurück
    except UnicodeError:                    # einzelne Surrogate aus JSON, Windows
        roh = wert.encode("utf-8", "surrogatepass")
    return roh.decode("utf-8", "replace")


def header_wert(wert, leer=UNBENANNT):
    text = unicodedata.normalize("NFC", reparieren(wert))
    teile = []
    for z in text:
        if unicodedata.category(z) in ("Cc", "Cf", "Zl", "Zp"):     # Steuerzeichen, CR, LF, Tab, NUL
            continue
        z = UMLAUTE.get(z, z)
        teile.append(z if all(" " <= c <= "~" for c in z) else "?")
    return "".join(teile).strip()[:MAX_LAENGE].strip() or leer


def anzeigename(wert):
    text = unicodedata.normalize("NFC", reparieren(wert))
    teile = []
    for z in text:
        art = unicodedata.category(z)
        if z in "\t\r\n" or art in ("Zl", "Zp"):
            teile.append(" ")
        elif art not in ("Cc", "Cs"):
            teile.append(z)
    return " ".join("".join(teile).split())[:MAX_LAENGE].strip()


def aktivitaets_header(env=None):
    env = os.environ if env is None else env
    headers = {}
    for var, name in AKTIVITAET:
        if env.get(var) or name in PFLICHT:
            headers[name] = header_wert(env.get(var))
    return headers


def ungueltiger_header(headers):
    """Name des ersten Headers, der sich nicht senden lässt, sonst None."""
    for name, wert in headers.items():
        w = str(wert)
        try:
            w.encode("latin-1")
        except UnicodeError:
            return name
        if "\r" in w or "\n" in w or "\0" in w or w != w.lstrip():
            return name
    return None


if __name__ == "__main__":
    if len(sys.argv) > 2 and sys.argv[1] == "header":
        print("\n".join(header_wert(v) for v in sys.argv[2:]))
    elif len(sys.argv) == 3 and sys.argv[1] == "name":
        sys.stdout.buffer.write((anzeigename(sys.argv[2]) + "\n").encode("utf-8"))
    else:
        sys.exit("Aufruf: clau_header.py header <wert>... | name <wert>")
