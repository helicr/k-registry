"""ES: Construcción del índice firmado, los avisos y los ``.kgb`` (completo y delta).

EN: Building of the signed index, the advisories and the ``.kgb`` files (full and delta).

ES: Todo es determinista: mismas entradas, mismo estado y mismo ``now`` dan los mismos bytes
(las firmas Ed25519 son deterministas). Si el contenido del canal no cambió desde la última
construcción, se reutilizan ``sequence`` y ``generated_at`` (el resultado es idéntico y el cliente
lo ve como «ya importado»); si cambió, ``sequence`` sube. El estado se guarda en último lugar.
EN: Everything is deterministic: same inputs, same state and same ``now`` give the same bytes
(Ed25519 signatures are deterministic). If the channel content did not change since the last
build, ``sequence`` and ``generated_at`` are reused (identical output; the client sees it as
"already imported"); if it changed, ``sequence`` grows. State is saved last.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

from kordada_gear_sdk.registry import kgb_format as fmt
from kordada_gear_sdk.registry.canonical import canonical_bytes
from kordada_gear_sdk.registry.envelope import (
    PAYLOAD_TYPE_ADVISORIES,
    PAYLOAD_TYPE_INDEX,
    PAYLOAD_TYPE_RELEASE,
    sign_payload,
)
from kordada_gear_sdk.registry.kgb_write import KgbWriteError, build_bundle, bundle_filename
from kordada_gear_sdk.registry.models import (
    Advisories,
    Audience,
    Index,
    IndexItem,
    IndexVersion,
    entitlements_digest,
)
from pydantic import ValidationError

from k_registry.builder.semver import sort_key
from k_registry.builder.source import Source, SourceRelease, read_licence_claims
from k_registry.builder.state import ChannelState, fmt_time, load_state, save_state
from k_registry.errors import BuildError, DeltaBaseError
from k_registry.signing.base import Signer

INDEX_EXPIRES_DAYS = 14  # ES: índice en línea (decisión 6) / EN: online index (decision 6)
BUNDLE_EXPIRES_DAYS = 90  # ES: índice dentro de un .kgb / EN: index inside a .kgb


@dataclass(frozen=True)
class ChannelPlan:
    """ES: Qué se publica y con qué ``sequence``. EN: What is published and with which sequence."""

    channel: str
    sequence: int
    generated_at: datetime
    releases: tuple[SourceRelease, ...]
    state: ChannelState  # ES: estado resultante (aún sin guardar) / EN: resulting, unsaved state
    changed: bool


@dataclass(frozen=True)
class IndexBuild:
    channel: str
    sequence: int
    files: dict[str, bytes]  # ES: ruta de paquete -> bytes / EN: package path -> bytes


@dataclass(frozen=True)
class KgbBuild:
    name: str
    data: bytes
    sha256: str
    channel: str
    sequence: int
    type: str
    base_sequence: int | None
    customer_id: str


def normalise_now(now: datetime) -> datetime:
    if now.tzinfo is None:
        raise BuildError("now must carry a timezone / now necesita zona horaria")
    return now.astimezone(UTC).replace(microsecond=0)


def plan_channel(
    source: Source,
    channel: str,
    state: ChannelState,
    *,
    now: datetime,
    sequence: int | None = None,
) -> ChannelPlan:
    """ES: Decide ``sequence``, ``generated_at`` y las altas (``introduced``) del canal.

    EN: Decides the channel ``sequence``, ``generated_at`` and the introductions."""
    now = normalise_now(now)
    releases = tuple(r for r in source.releases if channel in r.release.channels)
    if not releases:
        raise BuildError(f"no release in channel {channel!r} / ninguna release en el canal")
    digest = hashlib.sha256(
        canonical_bytes(
            {
                "channel": channel,
                "releases": sorted([r.release.id, r.release.version, r.sha256] for r in releases),
                "advisories": source.advisories,
            }
        )
    ).hexdigest()
    unchanged = state.content_digest == digest and state.generated_at is not None
    if sequence is not None and sequence <= state.sequence:
        raise BuildError(
            f"sequence {sequence} must be > {state.sequence} / la sequence debe ser mayor"
        )
    if unchanged and sequence is None:
        assert state.generated_at is not None  # noqa: S101
        return ChannelPlan(channel, state.sequence, state.generated_at, releases, state, False)

    seq = sequence if sequence is not None else state.sequence + 1
    introduced = dict(state.introduced)
    published_at = dict(state.published_at)
    for r in releases:
        key = f"{r.release.id}/{r.release.version}"
        if key not in introduced:
            introduced[key] = seq
            published_at[key] = fmt_time(now)
    after = ChannelState(
        channel=channel,
        sequence=seq,
        published=(*state.published, seq),
        content_digest=digest,
        generated_at=now,
        introduced=introduced,
        published_at=published_at,
    )
    return ChannelPlan(channel, seq, now, releases, after, True)


def resolve_audience(
    source: Source,
    channel: str,
    *,
    customer_id: str | None,
    entitlements: tuple[str, ...] | None,
) -> tuple[str | None, tuple[str, ...]]:
    """ES: Cliente y entitlements, de los argumentos o de la licencia del paquete.

    EN: Customer and entitlements, from the arguments or the package licence."""
    claims = read_licence_claims(source.licence) if source.licence else None
    if claims is not None:
        if channel not in claims.channels:
            raise BuildError(f"channel {channel!r} not in the licence / canal fuera de la licencia")
        if customer_id is not None and customer_id != claims.sub:
            raise BuildError("--customer differs from the licence / difiere de la licencia")
        if entitlements is not None and set(entitlements) != set(claims.entitlements):
            raise BuildError("--entitlements differ from the licence / difieren de la licencia")
        customer_id = claims.sub
        entitlements = tuple(claims.entitlements)
    if entitlements is None:
        raise BuildError(
            "entitlements needed (no licence in the folder) / faltan los entitlements "
            "(no hay licencia en la carpeta)"
        )
    return customer_id, tuple(sorted(set(entitlements)))


def _meta_sign(signer: Signer, payload_type: str, payload: bytes) -> bytes:
    return sign_payload(payload_type, payload, [signer.for_role("metadata")]).to_canonical()


def _build_advisories(source: Source, plan: ChannelPlan, expires_days: int) -> Advisories:
    try:
        return Advisories.model_validate(
            {
                "schema": "kordada.gear.advisories/v1",
                "generated_at": plan.generated_at,
                "sequence": plan.sequence,
                "expires_at": plan.generated_at + timedelta(days=expires_days),
                **source.advisories,
            }
        )
    except ValidationError as exc:
        raise BuildError(f"invalid advisories.json: {exc}"[:600]) from exc


def _build_index(
    source: Source,
    plan: ChannelPlan,
    adv: Advisories,
    entitlements: tuple[str, ...],
    expires_days: int,
) -> Index:
    withdrawn = {(w.item_id, w.version) for w in adv.withdrawn}
    by_id: dict[str, list[SourceRelease]] = {}
    for r in plan.releases:
        if source.catalog[r.release.id] in entitlements:
            by_id.setdefault(r.release.id, []).append(r)
    if not by_id:
        raise BuildError(
            "no item matches the entitlements in this channel / ningún elemento encaja con "
            "los entitlements en este canal"
        )
    items: list[IndexItem] = []
    for item_id in sorted(by_id):
        rels = sorted(by_id[item_id], key=lambda r: sort_key(r.release.version), reverse=True)
        kinds = {r.release.kind for r in rels}
        if len(kinds) != 1:
            raise BuildError(f"{item_id}: versions with different kind / kind distinto")
        versions = [r.release.version for r in rels]
        retired = [v for v in versions if (item_id, v) in withdrawn]
        live = [v for v in versions if v not in retired]
        if not live:
            raise BuildError(f"{item_id}: every version is withdrawn / todas retiradas")
        newest = rels[0].release
        items.append(
            IndexItem(
                id=item_id,
                kind=newest.kind,
                label=newest.label,
                latest=live[0],
                versions=[
                    IndexVersion(
                        version=r.release.version,
                        release_sha256=r.sha256,
                        change_type=r.release.change_type,
                        published_at=datetime.fromisoformat(
                            plan.state.published_at[f"{item_id}/{r.release.version}"]
                        ),
                    )
                    for r in rels
                ],
                withdrawn=retired,
                entitlement=source.catalog[item_id],
            )
        )
    return Index(
        schema="kordada.gear.index/v1",  # type: ignore[call-arg]
        channel=plan.channel,  # type: ignore[arg-type]
        generated_at=plan.generated_at,
        sequence=plan.sequence,
        expires_at=plan.generated_at + timedelta(days=expires_days),
        clock_floor=plan.generated_at,
        audience=Audience(entitlements_digest=entitlements_digest(entitlements)),
        items=items,
    )


def _signed_metadata(
    source: Source,
    plan: ChannelPlan,
    signer: Signer,
    entitlements: tuple[str, ...],
    expires_days: int,
) -> dict[str, bytes]:
    """ES: Índice, avisos y releases firmados (sin artefactos). EN: signed, without artifacts."""
    adv = _build_advisories(source, plan, expires_days)
    index = _build_index(source, plan, adv, entitlements, expires_days)
    out: dict[str, bytes] = {}
    for path, model, ptype in (
        (fmt.index_path(plan.channel), index, PAYLOAD_TYPE_INDEX),
        (fmt.ADVISORIES_PATH, adv, PAYLOAD_TYPE_ADVISORIES),
    ):
        payload = model.to_canonical()
        out[path] = payload
        out[path + ".sig"] = _meta_sign(signer, ptype, payload)
    listed = {(i.id, v.version) for i in index.items for v in i.versions}
    for r in plan.releases:
        if (r.release.id, r.release.version) not in listed:
            continue
        base = fmt.item_dir(r.release.id, r.release.version)
        out[f"{base}/{fmt.RELEASE_NAME}"] = r.release_bytes
        out[f"{base}/{fmt.RELEASE_SIG_NAME}"] = r.sig_bytes or _meta_sign(
            signer, PAYLOAD_TYPE_RELEASE, r.release_bytes
        )
    return out


def build_index(
    source: Source,
    channel: str,
    *,
    signer: Signer,
    state_dir: Path | str,
    now: datetime,
    customer_id: str | None = None,
    entitlements: tuple[str, ...] | None = None,
    expires_days: int = INDEX_EXPIRES_DAYS,
    sequence: int | None = None,
    persist: bool = True,
) -> IndexBuild:
    """ES: Índice del canal firmado (rol ``metadata``), avisos y ``release.json`` firmados.

    EN: Signed channel index (``metadata`` role), advisories and signed ``release.json``."""
    state = load_state(state_dir, channel)
    plan = plan_channel(source, channel, state, now=now, sequence=sequence)
    _, ents = resolve_audience(source, channel, customer_id=customer_id, entitlements=entitlements)
    files = _signed_metadata(source, plan, signer, ents, expires_days)
    if persist and plan.changed:
        save_state(state_dir, plan.state)
    return IndexBuild(channel, plan.sequence, files)


def check_delta_base(plan: ChannelPlan, base: int) -> None:
    """ES: La base debe ser una ``sequence`` ya publicada de ESTE canal y anterior a la actual.

    EN: The base must be an already published ``sequence`` of THIS channel, older than current."""
    if base not in plan.state.published:
        raise DeltaBaseError(
            f"base {base} never existed in channel {plan.channel!r} (published: "
            f"{list(plan.state.published)}); build a full bundle / la base {base} no existió en "
            f"el canal; construye un paquete completo"
        )
    if base >= plan.sequence:
        raise DeltaBaseError(
            f"base {base} must be < sequence {plan.sequence} / la base debe ser < sequence"
        )


def build_kgb(
    source: Source,
    channel: str,
    *,
    signer: Signer,
    state_dir: Path | str,
    now: datetime,
    customer_id: str | None = None,
    entitlements: tuple[str, ...] | None = None,
    delta_from: int | None = None,
    expires_days: int = BUNDLE_EXPIRES_DAYS,
    include_oci: bool = True,
    level: int = fmt.ZSTD_DEFAULT_LEVEL,
    sequence: int | None = None,
    persist: bool = True,
) -> KgbBuild:
    """ES: ``.kgb`` completo o delta, con ``bundle.json`` firmado con el rol ``bundle``.

    EN: Full or delta ``.kgb``, with ``bundle.json`` signed with the ``bundle`` role."""
    state = load_state(state_dir, channel)
    plan = plan_channel(source, channel, state, now=now, sequence=sequence)
    customer, ents = resolve_audience(
        source, channel, customer_id=customer_id, entitlements=entitlements
    )
    if customer is None:
        raise BuildError("customer needed (no licence in the folder) / falta el cliente")
    if delta_from is not None:
        check_delta_base(plan, delta_from)

    files = _signed_metadata(source, plan, signer, ents, expires_days)
    listed_items = {k.rsplit("/", 1)[0] for k in files if k.endswith("/" + fmt.RELEASE_NAME)}
    for r in plan.releases:
        base = fmt.item_dir(r.release.id, r.release.version)
        if base in listed_items:
            files.update(r.files)
    if source.licence is not None:
        files[fmt.LICENCE_PATH] = source.licence
    if include_oci:
        files.update(source.oci)

    try:
        data = build_bundle(
            files,
            customer_id=customer,
            signer=signer.for_role("bundle"),
            type="delta" if delta_from is not None else "full",
            base_sequence=delta_from,
            introduced=plan.state.introduced_map(),
            include_oci=include_oci,
            level=level,
        )
    except KgbWriteError as exc:
        raise BuildError(str(exc)) from exc
    if persist and plan.changed:
        save_state(state_dir, plan.state)
    return KgbBuild(
        name=bundle_filename(customer, channel, plan.generated_at, delta_from),
        data=data,
        sha256=hashlib.sha256(data).hexdigest(),
        channel=channel,
        sequence=plan.sequence,
        type="delta" if delta_from is not None else "full",
        base_sequence=delta_from,
        customer_id=customer,
    )


def write_files(out: Path | str, files: dict[str, bytes]) -> None:
    """ES: Escribe ruta -> bytes bajo ``out``. EN: Writes path -> bytes under ``out``."""
    out = Path(out)
    for rel, data in sorted(files.items()):
        target = out / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
