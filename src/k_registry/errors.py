"""ES: Errores del constructor, con mensaje bilingüe.

EN: Builder errors, with a bilingual message.
"""

from __future__ import annotations


class BuildError(ValueError):
    """ES: Entrada o estado que impide construir. EN: Input or state that prevents building."""


class DeltaBaseError(BuildError):
    """ES: La base de un delta no existió para ese canal.

    EN: The base of a delta never existed for that channel."""
