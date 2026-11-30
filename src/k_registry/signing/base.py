"""ES: Interfaz ``Signer``: entrega un firmante por rol de clave.

EN: ``Signer`` interface: hands out one signer per key role.

ES: El constructor nunca conoce claves: pide ``signer.for_role("metadata")`` (índice, avisos y
``release.json``) o ``signer.for_role("bundle")`` (``bundle.json``). Cada firmante devuelto cumple
el protocolo del SDK (``keyid`` y ``sign(mensaje) -> bytes`` Ed25519).
EN: The builder never knows keys: it asks for ``signer.for_role("metadata")`` (index, advisories
and ``release.json``) or ``signer.for_role("bundle")`` (``bundle.json``). Each returned signer
satisfies the SDK protocol (``keyid`` and Ed25519 ``sign(message) -> bytes``).
"""

from __future__ import annotations

from typing import Protocol

from kordada_gear_sdk.registry.envelope import Signer as RoleSigner

# ES: roles que firma el constructor (``licence`` y ``root`` no: otra herramienta).
# EN: roles the builder signs (``licence`` and ``root`` do not: another tool).
ROLES = ("metadata", "bundle")


class Signer(Protocol):
    """ES: Cualquier proveedor de firma (local, KMS). EN: Any signing provider (local, KMS)."""

    def for_role(self, role: str) -> RoleSigner:
        """ES: Firmante del rol (``metadata`` o ``bundle``). EN: Signer of the role."""
        ...


__all__ = ["ROLES", "RoleSigner", "Signer"]
