"""ES: Orden de versiones SemVer 2.0 (precedencia), sin dependencias.

EN: SemVer 2.0 version ordering (precedence), dependency-free.
"""

from __future__ import annotations

import re

_RE = re.compile(
    r"^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)(?:-([0-9A-Za-z.-]+))?(?:\+[0-9A-Za-z.-]+)?$"
)


def sort_key(version: str) -> tuple:
    """ES: Clave de ordenación: mayor es más nuevo; una prerrelease va antes que su versión.

    EN: Sort key: higher is newer; a pre-release sorts before its release."""
    m = _RE.match(version)
    if m is None:
        raise ValueError(f"not a SemVer version / no es una versión SemVer: {version!r}")
    core = (int(m.group(1)), int(m.group(2)), int(m.group(3)))
    pre = m.group(4)
    if pre is None:
        return (*core, 1, ())
    ids = tuple((0, int(x), "") if x.isdigit() else (1, 0, x) for x in pre.split("."))
    return (*core, 0, ids)
