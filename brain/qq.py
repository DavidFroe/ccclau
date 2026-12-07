#!/usr/bin/env python3
"""Sehr kleiner QuiteQue-Chat-Client für den Second Brain (Baustein 2).

Sendet die fünf Pflicht-Header (X-OwlTrail-User, X-User, X-Agent-Tool,
X-Request-Context, X-Project) — sonst antwortet QuiteQue mit 400. Muster:
cc_compact.py / clau_header.py. Die Adresse kommt aus clau.conf (OWL_BASE_URL).
"""
import json
import socket
import urllib.error
import urllib.request

import clau_conf
import clau_header


class TimeoutFehler(RuntimeError):
    """QuiteQue-Antwort kam nicht innerhalb der Frist (kann wiederholt werden)."""


class FuenfzigerFehler(RuntimeError):
    """Serverfehler (HTTP 5xx) bei QuiteQue (kann wiederholt werden)."""


def _header_basis(user=None, request_context="brain-compile", project="brain"):
    """Die fünf Pflicht-Header (X-OwlTrail-User, X-User, X-Agent-Tool, X-Request-Context, X-Project)."""
    benutzer = user or clau_conf.get("CLAU_QQ_USER", "ccclau")
    return {
        "Content-Type": "application/json",
        "X-OwlTrail-User": clau_header.header_wert(benutzer, "ccclau"),
        "X-User": clau_header.header_wert(benutzer, "ccclau"),
        "X-Agent-Tool": clau_header.header_wert("brain", "brain"),
        "X-Request-Context": clau_header.header_wert(request_context, "brain-compile"),
        "X-Project": clau_header.header_wert(project, "brain"),
    }


def _chat_einmal(base, payload, headers, timeout):
    """Ein einziger Chat-Aufruf. Wirft TimeoutFehler / FuenfzigerFehler bei wiederholbaren Fehlern."""
    req = urllib.request.Request(f"{base}/v1/chat/completions", data=json.dumps(payload).encode("utf-8"),
                                 headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            data = json.load(r)
    except (socket.timeout, TimeoutError) as e:
        raise TimeoutFehler(f"QuiteQue-Timeout nach {timeout}s: {e}") from e
    except urllib.error.HTTPError as e:
        if 500 <= e.code < 600:
            raise FuenfzigerFehler(f"QuiteQue HTTP {e.code} (Serverfehler) bei /v1/chat/completions: "
                                   f"{e.read().decode('utf-8', 'replace')[:300]}") from e
        raise RuntimeError(f"QuiteQue HTTP {e.code} bei /v1/chat/completions: "
                           f"{e.read().decode('utf-8', 'replace')[:300]}") from e
    except urllib.error.URLError as e:
        raise RuntimeError(f"QuiteQue nicht erreichbar ({base}): {e.reason}") from e
    try:
        return data["choices"][0]["message"]["content"] or ""
    except (KeyError, IndexError, TypeError) as e:
        raise RuntimeError(f"QuiteQue-Antwort ohne Inhalt (Feld fehlt): {str(data)[:300]}") from e


def chat(text, system="Du bist ein präziser Assistent.", model=None, timeout=None,
         request_context="brain-compile", project="brain", user=None):
    """Eine Chat-Anfrage an QuiteQue. Liefert den Antworttext (String).

    model: numerische QuiteQue-ID (z. B. "120"); Standard aus CLAU_BRAIN_MODEL.
    timeout: Sekunden; Standard aus CLAU_BRAIN_TIMEOUT (300). Bei Timeout oder HTTP 5xx
    wird genau ein Wiederholungsversuch unternommen; danach klarer Fehler statt Absturz.
    """
    base = clau_conf.qq_url()
    model = model or clau_conf.get("CLAU_BRAIN_MODEL", "120", "BRAIN_MODEL")
    if timeout is None:
        timeout = float(clau_conf.get("CLAU_BRAIN_TIMEOUT", "300", "BRAIN_TIMEOUT"))
    payload = {
        "model": str(model),
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": text},
        ],
        "temperature": 0.3,
        "stream": False,
    }
    headers = _header_basis(user=user, request_context=request_context, project=project)
    try:
        return _chat_einmal(base, payload, headers, timeout)
    except (TimeoutFehler, FuenfzigerFehler) as e:
        # genau ein Wiederholungsversuch bei wiederholbaren Fehlern
        return _chat_einmal(base, payload, headers, timeout)


def embeddings(texte, model=None, timeout=180, request_context="brain-embed", project="brain", user=None):
    """Embeddings über QuiteQue /v1/embeddings (bge-m3, 1024 Dim.).

    texte: ein String oder eine Liste von Strings. Liefert eine Liste von Vektoren (List[float]).
    """
    if isinstance(texte, str):
        texte = [texte]
    base = clau_conf.qq_url()
    model = model or clau_conf.get("CLAU_BRAIN_EMBED_MODEL", "bge-m3", "BRAIN_EMBED_MODEL")
    payload = {"model": str(model), "input": [str(t) for t in texte]}
    headers = _header_basis(user=user, request_context=request_context, project=project)
    req = urllib.request.Request(f"{base}/v1/embeddings", data=json.dumps(payload).encode("utf-8"),
                                 headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            data = json.load(r)
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"QuiteQue HTTP {e.code} bei /v1/embeddings: {e.read().decode('utf-8', 'replace')[:300]}")
    except urllib.error.URLError as e:
        raise RuntimeError(f"QuiteQue nicht erreichbar ({base}): {e.reason}")
    try:
        daten = sorted(data["data"], key=lambda x: x["index"])
        return [d["embedding"] for d in daten]
    except (KeyError, TypeError) as e:
        raise RuntimeError(f"QuiteQue-Embedding-Antwort ohne Inhalt (Feld fehlt): {str(data)[:300]}") from e
