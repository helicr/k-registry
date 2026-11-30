"""ES: Lectura de la carpeta de releases (la entrada del constructor).

EN: Reading of the releases folder (the builder input).

ES: Disposición / EN: Layout::

    <carpeta>/
      catalog.json                      {"items": {"<id>": {"entitlement": "<entitlement>"}}}
      advisories.json                   opcional: {"advisories": [], "withdrawn": [], "keys": {}}
      licence/kordada-licence.jwt       opcional: licencia que viaja en el paquete
      items/<id>/<versión>/release.json [+ release.json.sig] y los artefactos que lista
      oci/...                           opcional: imágenes en formato oci-layout

ES: ``release.json`` sin ``.sig`` se firma al construir (rol ``metadata``); con ``.sig`` se respeta
tal cual (debe estar en forma canónica y ser la carga de su sobre).
EN: A ``release.json`` without ``.sig`` is signed at build time (``metadata`` role); with a
``.sig`` it is kept as is (it must be canonical and be the payload of its envelope).
"""

from __future__ import annotations

import base64
import binascii
import hashlib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from kordada_gear_sdk.registry import kgb_format as fmt
from kordada_gear_sdk.registry.canonical import CanonicalError, loads_strict, parse_model
from kordada_gear_sdk.registry.envelope import PAYLOAD_TYPE_RELEASE, Envelope
from kordada_gear_sdk.registry.models import LicenceClaims, Release
from kordada_gear_sdk.registry.models.common import Entitlement
from kordada_gear_sdk.registry.models.release import OciArtifact
from pydantic import TypeAdapter, ValidationError

from k_registry.errors import BuildError

CATALOG_NAME = "catalog.json"
ADVISORIES_NAME = "advisories.json"
_ADVISORY_SOURCE_KEYS = {"advisories", "withdrawn", "keys"}
_ENTITLEMENT = TypeAdapter(Entitlement)


@dataclass(frozen=True)
class SourceRelease:
    """ES: Una versión de un elemento. EN: One version of an item."""

    release: Release
    release_bytes: bytes  # ES: lo que se publica / EN: what is published
    sig_bytes: bytes | None  # ES: ``None`` = firmar al construir / EN: ``None`` = sign at build
    files: dict[str, bytes]  # ES: resto de ficheros de la versión (ruta de paquete) / EN: others

    @property
    def sha256(self) -> str:
        return hashlib.sha256(self.release_bytes).hexdigest()


@dataclass(frozen=True)
class Source:
    releases: tuple[SourceRelease, ...]
    catalog: dict[str, str]  # ES: id -> entitlement / EN: id -> entitlement
    advisories: dict[str, Any]
    licence: bytes | None = None
    oci: dict[str, bytes] = field(default_factory=dict)


def read_licence_claims(token: bytes) -> LicenceClaims:
    """ES: Claims de la licencia SIN verificar la firma (solo para nombrar y filtrar).

    EN: Licence claims WITHOUT verifying the signature (only to name and filter)."""
    try:
        body = token.decode("ascii").strip().split(".")[1]
        raw = base64.urlsafe_b64decode(body + "=" * (-len(body) % 4))
        return LicenceClaims.model_validate(loads_strict(raw))
    except (IndexError, ValueError, binascii.Error, CanonicalError, ValidationError) as exc:
        raise BuildError(f"unreadable licence / licencia ilegible: {exc}"[:300]) from exc


def _read_json(path: Path) -> Any:
    try:
        return loads_strict(path.read_bytes())
    except (OSError, CanonicalError) as exc:
        raise BuildError(f"cannot read {path.name} / no se puede leer {path.name}: {exc}") from exc


def _load_catalog(folder: Path) -> dict[str, str]:
    path = folder / CATALOG_NAME
    if not path.is_file():
        raise BuildError(f"missing {CATALOG_NAME} / falta {CATALOG_NAME}")
    obj = _read_json(path)
    items = obj.get("items") if isinstance(obj, dict) else None
    if not isinstance(items, dict) or set(obj) != {"items"}:
        raise BuildError(f'{CATALOG_NAME} must be {{"items": {{...}}}} / formato no válido')
    out: dict[str, str] = {}
    for item_id, entry in items.items():
        if not isinstance(entry, dict) or set(entry) != {"entitlement"}:
            raise BuildError(f"{CATALOG_NAME}: bad entry for {item_id} / entrada no válida")
        try:
            out[item_id] = _ENTITLEMENT.validate_python(entry["entitlement"])
        except ValidationError as exc:
            raise BuildError(f"{CATALOG_NAME}: bad entitlement for {item_id}") from exc
    return out


def _load_advisories(folder: Path) -> dict[str, Any]:
    path = folder / ADVISORIES_NAME
    if not path.is_file():
        return {"advisories": [], "withdrawn": [], "keys": {"rotations": [], "revoked": []}}
    obj = _read_json(path)
    if not isinstance(obj, dict) or not set(obj) <= _ADVISORY_SOURCE_KEYS:
        raise BuildError(
            f"{ADVISORIES_NAME}: only {sorted(_ADVISORY_SOURCE_KEYS)} allowed (dates and sequence "
            f"are set by the builder) / solo se admiten esas claves (fechas y sequence las pone "
            f"el constructor)"
        )
    obj.setdefault("advisories", [])
    obj.setdefault("withdrawn", [])
    obj.setdefault("keys", {"rotations": [], "revoked": []})
    return obj


def _load_release(item_dir: Path, item_id: str, version: str) -> SourceRelease:
    rel_path = item_dir / fmt.RELEASE_NAME
    if not rel_path.is_file():
        raise BuildError(f"missing release.json in {item_id}/{version} / falta release.json")
    raw = rel_path.read_bytes()
    try:
        release = Release.model_validate(loads_strict(raw))
    except (CanonicalError, ValidationError) as exc:
        raise BuildError(f"{item_id}@{version}: invalid release.json: {exc}"[:400]) from exc
    if (release.id, release.version) != (item_id, version):
        raise BuildError(
            f"{item_id}/{version}: release.json says {release.id}@{release.version} / "
            f"no coincide con la carpeta"
        )
    sig_path = item_dir / fmt.RELEASE_SIG_NAME
    sig_bytes: bytes | None = None
    if sig_path.is_file():
        sig_bytes = sig_path.read_bytes()
        try:
            parse_model(Release, raw)  # ES: debe ser canónico / EN: must be canonical
            env = Envelope.model_validate(loads_strict(sig_bytes))
            if env.payload_type != PAYLOAD_TYPE_RELEASE or env.payload_bytes() != raw:
                raise BuildError("signature does not cover release.json / la firma no cubre")
        except (CanonicalError, ValidationError, ValueError) as exc:
            raise BuildError(f"{item_id}@{version}: bad signed release: {exc}"[:400]) from exc
    else:
        raw = release.to_canonical()

    base = fmt.item_dir(item_id, version)
    files: dict[str, bytes] = {}
    for p in sorted(item_dir.iterdir()):
        if p.is_symlink() or not p.is_file():
            raise BuildError(f"only regular files allowed: {p.name} / solo ficheros regulares")
        if p.name in (fmt.RELEASE_NAME, fmt.RELEASE_SIG_NAME):
            continue
        path = f"{base}/{p.name}"
        if not fmt.is_allowed_path(path):
            raise BuildError(f"file not allowed in a package: {path} / fichero no permitido")
        files[path] = p.read_bytes()
    for art in release.artifacts:
        if isinstance(art, OciArtifact):
            continue
        data = files.get(f"{base}/{art.name}")
        if data is None:
            raise BuildError(f"{item_id}@{version}: missing artifact {art.name} / falta")
        if len(data) != art.size or hashlib.sha256(data).hexdigest() != art.sha256:
            raise BuildError(f"{item_id}@{version}: artifact {art.name} does not match release")
    return SourceRelease(release, raw, sig_bytes, files)


def load_source(folder: Path | str) -> Source:
    """ES: Lee y valida la carpeta de releases. EN: Reads and validates the releases folder."""
    folder = Path(folder)
    if not folder.is_dir():
        raise BuildError(f"not a folder: {folder} / no es una carpeta")
    catalog = _load_catalog(folder)
    items_root = folder / fmt.DIR_ITEMS
    releases: list[SourceRelease] = []
    if items_root.is_dir():
        for id_dir in sorted(p for p in items_root.iterdir() if p.is_dir()):
            for ver_dir in sorted(p for p in id_dir.iterdir() if p.is_dir()):
                releases.append(_load_release(ver_dir, id_dir.name, ver_dir.name))
    if not releases:
        raise BuildError("no releases under items/ / no hay releases en items/")
    unknown = {r.release.id for r in releases} - set(catalog)
    if unknown:
        raise BuildError(f"{CATALOG_NAME} lacks entitlement for {sorted(unknown)} / falta")

    licence_path = folder / fmt.LICENCE_PATH
    licence = licence_path.read_bytes().strip() if licence_path.is_file() else None
    oci: dict[str, bytes] = {}
    oci_root = folder / fmt.DIR_OCI
    if oci_root.is_dir():
        for p in sorted(oci_root.rglob("*")):
            if p.is_symlink():
                raise BuildError(f"symlink not allowed: {p.name} / enlace no permitido")
            if p.is_file():
                oci[p.relative_to(folder).as_posix()] = p.read_bytes()
    return Source(tuple(releases), catalog, _load_advisories(folder), licence, oci)
