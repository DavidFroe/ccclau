"""Second Brain: roh → Wiki (Markdown) → (später) /ingest → ClawRAG.

Baustein 1 (Eingang) und 2 (Wiki-Compiler) sind fertig; 3-5 warten auf T-016/T-017.
"""

import os as _os


def ordner(teil):
    """Ordner eines Second Brain: CLAU_BRAIN_DIR/<teil> (z. B. ein eigenes Brain je Plugin),
    sonst brain/<teil> im Repo. teil: "raw" oder "wiki"."""
    basis = _os.environ.get("CLAU_BRAIN_DIR")
    if basis:
        return _os.path.join(_os.path.expanduser(basis), teil)
    return _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), teil)
