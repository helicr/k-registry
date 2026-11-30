"""ES: Fixtures comunes: carpetas de releases de prueba, firmante y confianza locales, sin red.

EN: Shared fixtures: test releases folders, local signer and trust, no network.

ES: Las claves salen de la semilla PÚBLICA del SDK; no hay ficheros de clave.
EN: Keys come from the SDK PUBLIC seed; there are no key files.
"""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

pytest.importorskip("cryptography")
pytest.importorskip("zstandard")

from kordada_gear_sdk.registry.envelope import PAYLOAD_TYPE_RELEASE  # noqa: E402
from kordada_gear_sdk.registry.models import (  # noqa: E402
    LicenceClaims,
    Release,
    WheelArtifact,
)
from kordada_gear_sdk.registry.models.common import RegLabel  # noqa: E402
from kordada_gear_sdk.registry.testing.fixtures import (  # noqa: E402
    ENTITLEMENT,
    ITEM_ID,
    NOW,
    make_wheel,
)
from kordada_gear_sdk.registry.trust import TrustState  # noqa: E402
from support import CUSTOMER  # noqa: E402

from k_registry.signing.local import LocalSigner  # noqa: E402


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    """ES: Ningún test abre sockets. EN: No test opens sockets."""
    import socket

    def boom(*_a, **_k):
        raise AssertionError("network access in test / acceso a red en un test")

    for name in ("connect", "connect_ex", "bind", "sendto"):
        monkeypatch.setattr(socket.socket, name, boom)
    for name in ("getaddrinfo", "create_connection", "gethostbyname"):
        monkeypatch.setattr(socket, name, boom)


@pytest.fixture(scope="session")
def signer() -> LocalSigner:
    return LocalSigner()


@pytest.fixture(scope="session")
def trust(signer) -> TrustState:
    return TrustState.from_root(signer.trust_root())


@pytest.fixture(scope="session")
def now() -> datetime:
    return NOW


def _release(version: str, wheel: bytes, channels: list[str], change_type: str) -> Release:
    return Release(
        schema="kordada.gear.release/v1",  # type: ignore[call-arg]
        id=ITEM_ID,
        kind="mcp",
        version=version,
        channels=channels,  # type: ignore[arg-type]
        label=RegLabel.same("BigQuery"),
        notes={"es": f"Versión {version} de prueba.", "en": f"Test version {version}."},  # type: ignore[arg-type]
        change_type=change_type,  # type: ignore[arg-type]
        security={"advisory": None, "severity": None},  # type: ignore[arg-type]
        requires={"studio": ">=0.9,<2", "python": ">=3.12", "depends": []},  # type: ignore[arg-type]
        permissions={"tiers": ["read"], "gcp_scopes": [], "network": []},  # type: ignore[arg-type]
        risk="low",
        artifacts=[
            WheelArtifact(
                type="wheel",
                name=f"kordada_mcp_gcp_bigquery-{version}-py3-none-any.whl",
                sha256=hashlib.sha256(wheel).hexdigest(),
                size=len(wheel),
            )
        ],
    )


class SourceFolder:
    """ES: Carpeta de releases de prueba con métodos para crecerla. EN: Growable test folder."""

    def __init__(self, root: Path, signer: LocalSigner, *, licence: bool = True) -> None:
        self.root = root
        self.signer = signer
        root.mkdir(parents=True, exist_ok=True)
        self.write_json("catalog.json", {"items": {ITEM_ID: {"entitlement": ENTITLEMENT}}})
        if licence:
            self.write_licence()

    def write_json(self, rel: str, obj: object) -> None:
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(obj, indent=2), encoding="utf-8")

    def write_licence(self, *, channels: tuple[str, ...] = ("stable", "lts")) -> None:
        iat = int(datetime(2026, 11, 1, tzinfo=UTC).timestamp())
        claims = LicenceClaims(
            iss="kordada-test-issuer",
            sub=CUSTOMER,
            jti="lic-0001",
            iat=iat,
            nbf=iat,
            exp=int(datetime(2027, 11, 1, tzinfo=UTC).timestamp()),
            plan="enterprise",
            entitlements=[ENTITLEMENT],
            channels=list(channels),  # type: ignore[arg-type]
            max_installations=3,
            customer_name="Acme Test",
        )
        token = self.signer.sdk.licence_token(claims.to_obj())
        path = self.root / "licence" / "kordada-licence.jwt"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(token, encoding="ascii")

    def add_version(
        self,
        version: str,
        *,
        channels: tuple[str, ...] = ("stable",),
        change_type: str = "patch",
        signed: bool = False,
        pretty: bool = True,
    ) -> Path:
        wheel = make_wheel(version)
        folder = self.root / "items" / ITEM_ID / version
        folder.mkdir(parents=True, exist_ok=True)
        (folder / f"kordada_mcp_gcp_bigquery-{version}-py3-none-any.whl").write_bytes(wheel)
        rel = _release(version, wheel, list(channels), change_type)
        if signed:
            payload = rel.to_canonical()
            (folder / "release.json").write_bytes(payload)
            env = self.signer.sdk.sign_envelope(PAYLOAD_TYPE_RELEASE, payload, ["metadata"])
            (folder / "release.json.sig").write_bytes(env.to_canonical())
        else:
            # ES: formato legible (no canónico): el constructor lo canonicaliza y lo firma.
            # EN: readable (non-canonical) format: the builder canonicalises and signs it.
            obj = rel.to_obj()
            (folder / "release.json").write_text(
                json.dumps(obj, indent=2 if pretty else None), encoding="utf-8"
            )
        return folder

    def write_advisories(self, obj: dict) -> None:
        self.write_json("advisories.json", obj)


@pytest.fixture
def make_source(tmp_path, signer):
    def factory(
        *, licence: bool = True, versions: tuple[str, ...] = ("1.4.0",), name: str = "releases"
    ) -> SourceFolder:
        src = SourceFolder(tmp_path / name, signer, licence=licence)
        for v in versions:
            src.add_version(v)
        return src

    return factory
