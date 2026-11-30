"""ES: Firmantes del registro (interfaz inyectable, local de pruebas y esqueleto KMS).

EN: Registry signers (injectable interface, local test signer and KMS skeleton).
"""

from k_registry.signing.base import ROLES, RoleSigner, Signer

__all__ = ["ROLES", "RoleSigner", "Signer"]
