"""ES: Estado por canal: ``sequence`` creciente, ``introduced.json`` y fechas de alta.

EN: Per-channel state: growing ``sequence``, ``introduced.json`` and introduction dates.

ES: Vive en ``<state_dir>/<canal>/``: ``state.json`` (secuencia, secuencias publicadas, huella del
contenido, ``generated_at`` y ``published_at`` por versión) e ``introduced.json`` (mismo formato
que el escritor del SDK: ``{"<id>/<versión>": sequence}``). Se escribe en último lugar y de forma
atómica, así un fallo a medias no consume una ``sequence``.
EN: It lives in ``<state_dir>/<channel>/``: ``state.json`` (sequence, published sequences,
content fingerprint, ``generated_at`` and per-version ``published_at``) and ``introduced.json``
(same format as the SDK writer: ``{"<id>/<version>": sequence}``). It is written last and
atomically, so a half failure does not consume a ``sequence``.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from pathlib import Path

from kordada_gear_sdk.registry.canonical import CanonicalError, canonical_bytes, loads_strict

from k_registry.errors import BuildError

STATE_NAME = "state.json"
INTRODUCED_NAME = "introduced.json"


def fmt_time(value: datetime) -> str:
    """ES: Fecha UTC en segundos con «Z». EN: UTC date in seconds with "Z"."""
    return value.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


@dataclass(frozen=True)
class ChannelState:
    channel: str
    sequence: int = 0  # ES: 0 = canal nuevo / EN: 0 = new channel
    published: tuple[int, ...] = ()
    content_digest: str | None = None
    generated_at: datetime | None = None
    introduced: dict[str, int] = field(default_factory=dict)  # "id/versión" -> sequence
    published_at: dict[str, str] = field(default_factory=dict)  # "id/versión" -> fecha / date

    def introduced_map(self) -> dict[tuple[str, str], int]:
        """ES: Formato del escritor del SDK. EN: SDK writer format."""
        out: dict[tuple[str, str], int] = {}
        for key, seq in self.introduced.items():
            item, _, ver = key.rpartition("/")
            out[(item, ver)] = seq
        return out

    def with_(self, **changes: object) -> ChannelState:
        return replace(self, **changes)  # type: ignore[arg-type]


def _channel_dir(state_dir: Path, channel: str) -> Path:
    return Path(state_dir) / channel


def load_state(state_dir: Path | str, channel: str) -> ChannelState:
    path = _channel_dir(Path(state_dir), channel) / STATE_NAME
    if not path.is_file():
        return ChannelState(channel)
    try:
        raw = loads_strict(path.read_bytes())
        return ChannelState(
            channel=raw["channel"],
            sequence=int(raw["sequence"]),
            published=tuple(int(x) for x in raw["published"]),
            content_digest=raw["content_digest"],
            generated_at=datetime.fromisoformat(raw["generated_at"]),
            introduced={str(k): int(v) for k, v in raw["introduced"].items()},
            published_at={str(k): str(v) for k, v in raw["published_at"].items()},
        )
    except (OSError, CanonicalError, KeyError, TypeError, ValueError) as exc:
        raise BuildError(f"corrupt state {path} / estado dañado: {exc}"[:300]) from exc


def _atomic_write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_bytes(data)
    os.replace(tmp, path)


def save_state(state_dir: Path | str, state: ChannelState) -> None:
    folder = _channel_dir(Path(state_dir), state.channel)
    assert state.generated_at is not None  # noqa: S101 - ES: solo se guarda tras construir
    body = {
        "channel": state.channel,
        "sequence": state.sequence,
        "published": list(state.published),
        "content_digest": state.content_digest,
        "generated_at": fmt_time(state.generated_at),
        "introduced": state.introduced,
        "published_at": state.published_at,
    }
    _atomic_write(folder / INTRODUCED_NAME, canonical_bytes(state.introduced) + b"\n")
    _atomic_write(folder / STATE_NAME, canonical_bytes(body) + b"\n")
