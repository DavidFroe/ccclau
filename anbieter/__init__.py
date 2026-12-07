"""Anbieter-Schicht: Modell-Anbieter direkt anbinden (Phase 1: Vertrag + Text).

Das Gateway (clau_gateway.py) und die CLI sprechen mit Register/Anbieter,
nicht mit konkreten APIs. QuiteQue ist dabei nur ein Anbieter unter vielen.
"""
from .basis import Anbieter
from .openai_kompatibel import NetzFehler, OpenAIKompatibel, UpstreamFehler
from .register import Register
from .quiteque import QuiteQue

__all__ = ["Anbieter", "OpenAIKompatibel", "QuiteQue", "Register",
           "UpstreamFehler", "NetzFehler"]
