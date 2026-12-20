"""Abgleich mit dem privaten Daten-Repo (docs/PROJEKTE.md, Abschnitt abgleich.py).

Nur dieses Modul ruft git auf. Geschoben wird ausschliesslich in eine private Gegenstelle;
ein True der Prüfung gilt eine Stunde (Zwischenspeicher im .git-Ordner). Nichts geht
verloren: offene Änderungen des Nutzers werden zuerst als eigener Commit gesichert, ein
misslungener Rebase wird abgebrochen, es gibt nie `reset --hard` und nie `--force`.
"""
import contextlib
import os
import re
import shutil
import subprocess
import time
import urllib.error
import urllib.request

from clau_plattform import lock as sperre_auf
from clau_plattform import unlock as sperre_zu

from . import Fehler, clau_conf, daten_ordner, schreiben

SPERRDATEI = "clau.lock"      # liegt im .git-Ordner, damit sie nie mit committet wird
PRIVAT_DATEI = "clau-privat"  # Zwischenspeicher, gilt nur für ein True
PRIVAT_GILTIG = 3600          # Sekunden
ZEITLIMIT = 120               # Sekunden je git-Befehl
NETZ_ZEITLIMIT = 45           # Sekunden für fetch und push
VERSUCHE = 3                  # höchstens drei Anläufe beim Schieben
IDENTITAET = ("clau", "clau@localhost")
COMMIT_BEFEHLE = ("commit", "rebase", "merge")   # diese brauchen eine Identität

GRUNDGERUEST = {
    ".gitattributes": (
        "# Überall gleiche Zeilenenden\n"
        "* text=auto eol=lf\n"
        "# Listen: beide Seiten behalten, damit zwei Rechner gleichzeitig anhängen können\n"
        "kalender.md merge=union\n"
        "aufgaben.md merge=union\n"
        "wuensche.md merge=union\n"
        "projekte/*/verlauf.md merge=union\n"
        "projekte/*/entscheidungen.md merge=union\n"
    ),
    "kalender.md": "# Kalender\n",
    "aufgaben.md": "# Aufgaben\n",
    "wuensche.md": "# Wünsche\n",
    "lage.md": "# Lage\n",
    "vorgaben.md": "# Vorgaben\n",
    "projekte/.gitkeep": "",
}

_GITHUB = re.compile(r"(?:https?://|ssh://|git@)github\.com[:/]([^/]+)/([^/]+?)(?:\.git)?/?$")


# ---------------------------------------------------------------- git

def git_ordner():
    return os.path.join(daten_ordner(), ".git")


def _umgebung():
    """git ohne Rückfragen, ohne Editoren und ohne Reste einer anderen git-Umgebung."""
    um = dict(os.environ)
    for name in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_OBJECT_DIRECTORY", "GIT_NAMESPACE"):
        um.pop(name, None)
    um["GIT_TERMINAL_PROMPT"] = "0"
    um["GIT_SSH_COMMAND"] = "ssh -oBatchMode=yes -oConnectTimeout=10"
    um["GIT_EDITOR"] = "true"
    um["GIT_MERGE_AUTOEDIT"] = "no"
    return um


def _cwd():
    """git läuft im Datenordner; beim ersten Klon ist der noch nicht da, dann im nächsten Elternordner."""
    ordner = daten_ordner()
    while not os.path.isdir(ordner):
        eltern = os.path.dirname(ordner)
        if eltern == ordner:
            break
        ordner = eltern
    return ordner


def _git_raw(*args, timeout=ZEITLIMIT):
    befehl = ["git", "-c", "commit.gpgsign=false"] + list(args)
    try:
        r = subprocess.run(befehl, cwd=_cwd(), env=_umgebung(), capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=timeout)
    except subprocess.TimeoutExpired:
        raise Fehler("git hat zu lange gedauert (%d Sekunden). Der Vorgang wurde abgebrochen." % timeout)
    except OSError as e:
        raise Fehler("git ist nicht verfügbar: %s" % e)
    return r.returncode, r.stdout, r.stderr


def _identitaet_da():
    """Fehlt user.name oder user.email, setzt git nur für diesen Aufruf clau/clau@localhost."""
    for schlussel in ("user.name", "user.email"):
        rc, ausgabe, _ = _git_raw("config", "--get", schlussel)
        if rc != 0 or not ausgabe.strip():
            return False
    return True


def git(*args, timeout=ZEITLIMIT):
    """git im Datenordner. Gibt (rc, ausgabe, fehlerausgabe) zurück; wirft bei Zeitablauf oder fehlendem git."""
    args = list(args)
    if args and args[0] in COMMIT_BEFEHLE and not _identitaet_da():
        args = ["-c", "user.name=%s" % IDENTITAET[0], "-c", "user.email=%s" % IDENTITAET[1]] + args
    return _git_raw(*args, timeout=timeout)


def _kurz(text):
    return " ".join((text or "").split())[-300:]


def _stand(rev):
    rc, ausgabe, _ = git("rev-parse", "--verify", "--quiet", rev)
    return ausgabe.strip() if rc == 0 and ausgabe.strip() else ""


def _head_da():
    return bool(_stand("HEAD"))


def _remote_url():
    rc, ausgabe, _ = git("remote", "get-url", "origin")
    return ausgabe.strip() if rc == 0 and ausgabe.strip() else ""


def _upstream():
    rc, ausgabe, _ = git("rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{u}")
    upstream = ausgabe.strip() if rc == 0 and ausgabe.strip() and ausgabe.strip() != "@{u}" else ""
    return upstream if upstream and _stand("%s^{commit}" % upstream) else ""


def _hinten():
    """Hat die Gegenstelle Commits, die hier fehlen?"""
    rc, _, _ = git("merge-base", "--is-ancestor", "@{u}", "HEAD")
    return rc != 0


def _zweig():
    """Name des eigenen Zweigs; geht auch, wenn der HEAD noch unborn ist."""
    upstream = _upstream()
    if upstream:
        return upstream.split("/", 1)[1]
    rc, ausgabe, _ = git("symbolic-ref", "--short", "HEAD")
    return ausgabe.strip() if rc == 0 and ausgabe.strip() else "main"


def _ist_eingerichtet():
    return os.path.isdir(git_ordner())


def _pruefe_eingerichtet():
    if not _ist_eingerichtet():
        raise Fehler("Das Daten-Repo ist nicht eingerichtet. Erst clau --projekte einrichten <url> verwenden.")


# ---------------------------------------------------------------- Sperre

@contextlib.contextmanager
def _sperre():
    """Eine Änderung nach der anderen. Die Datei liegt im .git-Ordner und wird nie committet."""
    _pruefe_eingerichtet()
    datei = open(os.path.join(git_ordner(), SPERRDATEI), "a+")
    try:
        sperre_auf(datei)
        yield
    finally:
        sperre_zu(datei)
        datei.close()


# ---------------------------------------------------------------- einrichten

def einrichten(url):
    """Klont das Daten-Repo. Leere Gegenstelle: Grundgerüst anlegen, committen, schieben."""
    if not isinstance(url, str) or not url.strip():
        raise Fehler("Keine Adresse für das Daten-Repo angegeben.")
    url = url.strip()
    ziel = daten_ordner()
    if _ist_eingerichtet():
        if _remote_url() == url:
            return url
        raise Fehler("Der Ordner %s enthält schon ein Daten-Repo mit anderer Adresse." % ziel)
    if os.path.exists(ziel):
        if os.path.isdir(ziel) and not os.listdir(ziel):
            os.rmdir(ziel)
        else:
            raise Fehler("Der Ordner %s existiert schon und enthält andere Dateien. Nichts angefasst." % ziel)
    if ist_privat(url) is False:
        raise Fehler("Das Repo ist öffentlich. Erst auf GitHub auf „Private“ stellen, dann noch einmal.")
    rc, _, fehler = git("clone", "--", url, ziel)
    if rc != 0:
        raise Fehler("Klonen von %s ist fehlgeschlagen: %s" % (url, _kurz(fehler)))
    if not _stand("origin/HEAD") and not _upstream():
        _grundgeruest()
        with _sperre():
            status = _schieben()
        if status not in ("ok", "pruefung_offen"):
            raise Fehler("Das Grundgerüst liegt lokal, ließ sich aber nicht schieben (%s)." % status)
    return url


def _grundgeruest():
    for teil, inhalt in GRUNDGERUEST.items():
        schreiben(os.path.join(daten_ordner(), teil), inhalt)
    rc, _, fehler = git("add", "-A")
    if rc != 0:
        raise Fehler("Grundgerüst konnte nicht vorgemerkt werden: %s" % _kurz(fehler))
    rc, _, fehler = git("commit", "-q", "--no-verify", "-m", "Grundgerüst für die clau-Daten")
    if rc != 0:
        raise Fehler("Grundgerüst konnte nicht committet werden: %s" % _kurz(fehler))


# ---------------------------------------------------------------- holen

def holen():
    """fetch und rebase auf die Gegenstelle: ok, offline, konflikt oder ohne_remote."""
    with _sperre():
        _sichere_aenderungen("Offene Änderungen vor clau")
        return _holen()


def _netz(*args):
    """git-Befehl mit Netz: True bei Erfolg. Ein Zeitablauf zählt wie eine fehlende Verbindung."""
    try:
        return git(*args, timeout=NETZ_ZEITLIMIT)[0] == 0
    except Fehler:
        return False


def _holen():
    if not _remote_url():
        return "ohne_remote"
    if not _netz("fetch", "origin"):
        return "offline"
    if not _upstream() or not _hinten():
        return "ok"
    if not _head_da():
        rc, _, _ = git("merge", "--ff-only", "@{u}")
        return "ok" if rc == 0 else "konflikt"
    rc, _, _ = git("rebase", "@{u}")
    if rc == 0:
        return "ok"
    _rebase_abbrechen()
    return "konflikt"


def _rebase_laeuft():
    return any(os.path.isdir(os.path.join(git_ordner(), name)) for name in ("rebase-merge", "rebase-apply"))


def _rebase_abbrechen():
    """Kein offener Rebase-Zustand, aber auch nichts wegwerfen, was nicht vom Rebase stammt."""
    if not _rebase_laeuft():
        return
    git("rebase", "--abort")
    if _rebase_laeuft():
        git("rebase", "--quit")
    if _rebase_laeuft():
        for name in ("rebase-merge", "rebase-apply"):
            shutil.rmtree(os.path.join(git_ordner(), name), ignore_errors=True)


# ---------------------------------------------------------------- ändern

def aendern(funktion, nachricht):
    """Sperre, holen, funktion() ausführen, committen, schieben. Gibt (ergebnis, status) zurück."""
    if not callable(funktion):
        raise Fehler("Änderung erwartet eine Funktion.")
    with _sperre():
        _sichere_aenderungen("Offene Änderungen vor clau")
        status = _holen()
        try:
            ergebnis = funktion()
        except BaseException:
            _funktion_zuruecknehmen()
            raise
        if not _sichere_aenderungen(nachricht or "Änderung") and status == "ok" and not _nicht_geschoben():
            return ergebnis, "unveraendert"
        # Konflikt oder kein Netz: Die Änderung ist lokal gesichert und wird später geschoben.
        return ergebnis, status if status in ("konflikt", "offline") else _schieben()


def _sichere_aenderungen(nachricht):
    """Was der Nutzer schon geändert hat, landet zuerst in einem eigenen Commit."""
    if not _geaenderte_dateien():
        return False
    rc, _, fehler = git("add", "-A")
    if rc != 0:
        raise Fehler("Änderungen konnten nicht vorgemerkt werden: %s" % _kurz(fehler))
    rc, _, fehler = git("commit", "-q", "--no-verify", "-m", nachricht)
    if rc != 0:
        raise Fehler("Änderungen konnten nicht gesichert werden: %s" % _kurz(fehler))
    return True


def _geaenderte_dateien():
    rc, ausgabe, fehler = git("status", "--porcelain=v1", "-z", "--untracked-files=all", "--no-renames")
    if rc != 0:
        raise Fehler("Arbeitsordner konnte nicht gelesen werden: %s" % _kurz(fehler))
    return [teil for teil in ausgabe.split("\0") if teil.strip()]


def _funktion_zuruecknehmen():
    """Nur die halben Änderungen der Funktion wegnehmen, alles andere bleibt, wie es ist."""
    for teil in _geaenderte_dateien():
        pfad = os.path.join(daten_ordner(), teil[3:])
        rc, inhalt, _ = git("show", "HEAD:%s" % teil[3:].replace(os.sep, "/"))
        if rc == 0:
            schreiben(pfad, inhalt)
        elif os.path.exists(pfad):
            os.unlink(pfad)


# ---------------------------------------------------------------- schieben

def schieben():
    """Erst prüfen, ob die Gegenstelle privat ist, dann schieben. Nie --force."""
    with _sperre():
        return _schieben()


def _schieben():
    if not _remote_url():
        return "ohne_remote"
    privat = ist_privat(_remote_url())
    if privat is None:
        return "pruefung_offen"
    if privat is False:
        return "nicht_privat"
    ref = "HEAD:refs/heads/%s" % _zweig()
    for _ in range(VERSUCHE):
        if _netz("push", "--no-verify", "-u", "origin", ref):
            return "ok"
        vorher = _stand("@{u}")
        status = _holen()
        if status != "ok":
            return status
        if _stand("@{u}") == vorher:
            return "konflikt"         # Gegenstelle lehnt ab, obwohl sie nichts Neues hat
    return "konflikt"


# ---------------------------------------------------------------- ist die Gegenstelle privat?

def _antwort_abholen(url):
    """HTTP-Antwortcode; None, wenn nichts feststellbar ist (Netzfehler, Zeitablauf)."""
    anfrage = urllib.request.Request(url, headers={"User-Agent": "ccclau", "Accept": "application/vnd.github+json"})
    try:
        with urllib.request.urlopen(anfrage, timeout=15) as antwort:
            return getattr(antwort, "status", None) or antwort.getcode()
    except urllib.error.HTTPError as e:
        return e.code
    except Exception:
        return None


def ist_privat(url):
    """True = privat, False = öffentlich, None = nicht feststellbar. Ein True gilt eine Stunde."""
    if not isinstance(url, str) or not url.strip():
        return None
    url = url.strip()
    if _lokal(url):
        return True
    github = _GITHUB.search(url)
    if github:
        if _privat_gelesen(url):
            return True
        code = _antwort_abholen("https://api.github.com/repos/%s/%s" % (github.group(1), github.group(2)))
        if code == 200:
            return False
        if code == 404:
            _privat_gemerkt(url)
            return True
        return None
    if clau_conf.get("CLAU_DATEN_PRIVAT_OK") == "1":
        return True
    return None


def _lokal(url):
    if url.startswith("file://"):
        return True
    if "://" in url or url.startswith("git@"):
        return False
    return os.path.isdir(os.path.expanduser(url))


def _privat_gelesen(url):
    """Gilt das gemerkte True noch und gehört es zu genau dieser Adresse?"""
    try:
        if time.time() - os.path.getmtime(os.path.join(git_ordner(), PRIVAT_DATEI)) > PRIVAT_GILTIG:
            return False
        with open(os.path.join(git_ordner(), PRIVAT_DATEI), encoding="utf-8") as f:
            wert, _, gemerkt = f.read().strip().partition(" ")
        return wert == "ja" and gemerkt == url
    except OSError:
        return False


def _privat_gemerkt(url):
    with contextlib.suppress(OSError):
        with open(os.path.join(git_ordner(), PRIVAT_DATEI), "w", encoding="utf-8") as f:
            f.write("ja %s" % url)


# ---------------------------------------------------------------- Zustand

def zustand():
    """Was der Nutzer sehen darf: eingerichtet, Ordner, Adresse, privat, offene Commits, letzter Stand."""
    eingerichtet = _ist_eingerichtet()
    url = _remote_url() if eingerichtet else ""
    privat = None
    if url:
        privat = True if _lokal(url) or _privat_gelesen(url) else None
    return {"eingerichtet": eingerichtet,
            "ordner": daten_ordner(),
            "url": url,
            "privat": privat,
            "nicht_geschoben": _nicht_geschoben() if eingerichtet else 0,
            "letzter_stand": _letzter_stand() if eingerichtet else ""}


def _nicht_geschoben():
    quelle = "@{u}..HEAD" if _upstream() else "HEAD"
    rc, ausgabe, _ = git("rev-list", "--count", quelle)
    if rc != 0:
        rc, ausgabe, _ = git("rev-list", "--count", "HEAD")
    return int(ausgabe.strip()) if rc == 0 and ausgabe.strip().isdigit() else 0


def _letzter_stand():
    rc, ausgabe, _ = git("log", "-1", "--format=%cI")
    return ausgabe.strip() if rc == 0 else ""
