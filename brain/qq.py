#!/usr/bin/env python3
"""Sehr kleiner QuiteQue-Chat-Client für den Second Brain (Baustein 2).

Sendet die fünf Pflicht-Header (X-OwlTrail-User, X-User, X-Agent-Tool,
X-Request-Context, X-Project) — sonst antwortet QuiteQue mit 400. Muster:
cc_compact.py / clau_header.py. Die Adresse kommt aus clau.conf (OWL_BASE_URL).
"""
import json
import urllib.error
import urllib.request

import clau_conf
import clau_header


def chat(text, system="Du bist ein präziser Assistent.", model=None, timeout=180,
         request_context="brain-compile", project="brain", user=None):
    """Eine Chat-Anfrage an QuiteQue. Liefert den Antworttext (String).

    model: numerische QuiteQue-ID (z. B. "120"); Standard aus CLAU_BRAIN_MODEL.
    """
    base = clau_conf.qq_url()
    model = model or clau_conf.get("CLAU_BRAIN_MODEL", "120", "BRAIN_MODEL")
    payload = {
        "model": str(model),
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": text},
        ],
        "temperature": 0.3,
        "stream": False,
    }
    headers = {
        "Content-Type": "application/json",
        "X-OwlTrail-User": clau_header.header_wert(user or clau_conf.get("CLAU_QQ_USER", "ccclau"), "ccclau"),
        "X-User": clau_header.header_wert(user or clau_conf.get("CLAU_QQ_USER", "ccclau"), "ccclau"),
        "X-Agent-Tool": clau_header.header_wert("brain", "brain"),
        "X-Request-Context": clau_header.header_wert(request_context, "brain-compile"),
        "X-Project": clau_header.header_wert(project, "brain"),
    }
    req = urllib.request.Request(f"{base}/v1/chat/completions", data=json.dumps(payload).encode("utf-8"),
                                 headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            data = json.load(r)
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"QuiteQue HTTP {e.code} bei /v1/chat/completions: {e.read().decode('utf-8', 'replace')[:300]}")
    except urllib.error.URLError as e:
        raise RuntimeError(f"QuiteQue nicht erreichbar ({base}): {e.reason}")
    try:
        return data["choices"][0]["message"]["content"] or ""
    except (KeyError, IndexError, TypeError) as e:
        raise RuntimeError(f"QuiteQue-Antwort ohne Inhalt (Feld fehlt): {str(data)[:300]}") from e
