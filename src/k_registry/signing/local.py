"""ES: Firmante LOCAL de pruebas: claves derivadas de una semilla PÚBLICA. Solo tests y desarrollo.

EN: LOCAL test signer: keys derived from a PUBLIC seed. Tests and development only.

ES: No escribe ni lee ficheros de clave. Todo lo firmado con él lo puede falsificar cualquiera
que lea el SDK: jamás se usa para publicar de verdad (eso es ``kms.py``, fase 2).
EN: It writes and reads no key files. Anything signed with it can be forged by anyone who reads
the SDK: it is never used to really publish (that is ``kms.py``, phase 2).
"""

from __future__ import annotations

from kordada_gear_sdk.registry.envelope import Signer as RoleSigner
from kordada_gear_sdk.registry.models import TrustRoot
from kordada_gear_sdk.registry.testing.signer import DEFAULT_SEED
from kordada_gear_sdk.registry.testing.signer import LocalSigner as SdkLocalSigner

from k_registry.signing.base import ROLES

WARNING = (
    "WARNING: signing with the PUBLIC test seed; the output is NOT trustworthy / "
    "AVISO: firmando con la semilla PÚBLICA de pruebas; el resultado NO es de fiar"
)


class LocalSigner:
    """ES: ``Signer`` de pruebas (semilla fija o la que se pase).

    EN: Test ``Signer`` (fixed seed or the one given)."""

    def __init__(self, seed: bytes = DEFAULT_SEED) -> None:
        self._sdk = SdkLocalSigner(seed)

    def for_role(self, role: str) -> RoleSigner:
        if role not in ROLES:
            raise ValueError(f"unknown role {role!r} / rol desconocido")
        return self._sdk.signer(role)

    def trust_root(self) -> TrustRoot:
        """ES: Raíz de confianza de pruebas que acepta lo firmado aquí.

        EN: Test trust root that accepts what is signed here."""
        return self._sdk.trust_root()

    @property
    def sdk(self) -> SdkLocalSigner:
        """ES: El firmante del SDK (para licencias de prueba). EN: The SDK signer (test licences)."""
        return self._sdk
