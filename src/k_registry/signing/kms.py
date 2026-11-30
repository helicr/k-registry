"""ES: Esqueleto del firmante KMS (FASE 2). Sin llamadas reales y sin dependencias de GCP.

EN: KMS signer skeleton (PHASE 2). No real calls and no GCP dependencies.

ES: Diseño previsto (ADR 0017, D14): una clave Ed25519 por rol (``metadata``, ``bundle``) en
Cloud KMS, y la cuenta de servicio de publicación con ``roles/cloudkms.signerVerifier`` solo sobre
esas claves (nunca sobre la de licencias). ``for_role`` devolverá un objeto con ``keyid`` (el
``derive_key_id`` de la clave pública) y ``sign(mensaje)`` que llamará a ``asymmetricSign``.
Queda pendiente confirmar que KMS ofrece Ed25519 con el nivel de protección deseado; si no, el
formato de firma cambiaría (alternativa ES256).
EN: Planned design (ADR 0017, D14): one Ed25519 key per role (``metadata``, ``bundle``) in Cloud
KMS, with the publishing service account holding ``roles/cloudkms.signerVerifier`` only on those
keys (never on the licence key). ``for_role`` will return an object with ``keyid`` (the
``derive_key_id`` of the public key) and ``sign(message)`` calling ``asymmetricSign``. Still to
confirm: that KMS offers Ed25519 at the desired protection level; otherwise the signature format
would change (ES256 alternative).
"""

from __future__ import annotations

from collections.abc import Mapping

from kordada_gear_sdk.registry.envelope import Signer as RoleSigner


class KmsSigner:
    """ES: Esqueleto: guarda los nombres de clave y no hace nada más.

    EN: Skeleton: keeps the key names and does nothing else."""

    def __init__(self, key_versions: Mapping[str, str]) -> None:
        # ES: rol -> nombre de recurso de la versión de clave. EN: role -> key version resource name.
        self._key_versions = dict(key_versions)

    def for_role(self, role: str) -> RoleSigner:
        raise NotImplementedError(
            "KMS signing is phase 2 (not implemented) / la firma con KMS es de la fase 2 "
            "(no implementada)"
        )
