"""ES: CLI ``k-registry``: ``bundle build`` e ``index build``.

EN: ``k-registry`` CLI: ``bundle build`` and ``index build``.

ES: Uso / EN: Usage::

    k-registry bundle build --channel stable --from <releases> --out <dir> \\
        [--delta-from N] --test-signer
    k-registry index build --channel stable --from <releases> --out <dir> --test-signer

ES: Sin ``--test-signer`` no hay firmante: el de KMS es de la fase 2.
EN: Without ``--test-signer`` there is no signer: the KMS one is phase 2.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path

from kordada_gear_sdk.registry import kgb_format as fmt
from pydantic import ValidationError

from k_registry import __version__
from k_registry.builder import (
    BUNDLE_EXPIRES_DAYS,
    INDEX_EXPIRES_DAYS,
    build_index,
    build_kgb,
    load_source,
    write_files,
)
from k_registry.errors import BuildError


def _parse_now(text: str) -> datetime:
    try:
        value = datetime.fromisoformat(text)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"not an ISO date / no es una fecha ISO: {text}") from exc
    if value.tzinfo is None:
        raise argparse.ArgumentTypeError("the date needs a timezone / la fecha necesita zona")
    return value


def _common(p: argparse.ArgumentParser, *, expires_default: int) -> None:
    p.add_argument("--channel", default="stable", choices=["stable", "beta", "lts"])
    p.add_argument("--from", dest="src", type=Path, required=True, help="releases folder")
    p.add_argument("--out", type=Path, required=True, help="output folder")
    p.add_argument("--state-dir", type=Path, default=None, help="default: <out>/state")
    p.add_argument("--customer", default=None, help="customer id (default: licence sub)")
    p.add_argument("--entitlements", default=None, help="comma separated (default: licence)")
    p.add_argument("--now", type=_parse_now, default=None, help="ISO date with zone (tests)")
    p.add_argument("--expires-days", type=int, default=expires_default)
    p.add_argument("--sequence", type=int, default=None, help="force a higher sequence")
    p.add_argument("--test-signer", action="store_true", help="sign with the PUBLIC test seed")


def _parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="k-registry", description="K-Gear registry builder")
    ap.add_argument("--version", action="version", version=f"k-registry {__version__}")
    top = ap.add_subparsers(dest="group", required=True)

    bundle = top.add_parser("bundle", help=".kgb bundles / paquetes .kgb").add_subparsers(
        dest="cmd", required=True
    )
    b = bundle.add_parser("build", help="build a full or delta .kgb / construye un .kgb")
    _common(b, expires_default=BUNDLE_EXPIRES_DAYS)
    b.add_argument("--delta-from", type=int, default=None, metavar="N", help="base sequence")
    b.add_argument("--no-oci", action="store_true", help="exclude oci/")
    b.add_argument("--level", type=int, default=fmt.ZSTD_DEFAULT_LEVEL, help="zstd level")

    index = top.add_parser("index", help="signed index / índice firmado").add_subparsers(
        dest="cmd", required=True
    )
    i = index.add_parser("build", help="build index, advisories and releases / construye")
    _common(i, expires_default=INDEX_EXPIRES_DAYS)
    return ap


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    if not args.test_signer:
        print(
            "error: only --test-signer exists for now; the KMS signer is phase 2 / "
            "por ahora solo existe --test-signer; el firmante KMS es de la fase 2",
            file=sys.stderr,
        )
        return 2
    from k_registry.signing.local import WARNING, LocalSigner

    print(WARNING, file=sys.stderr)
    ents = tuple(e for e in args.entitlements.split(",") if e) if args.entitlements else None
    now = args.now or datetime.now(UTC)
    state_dir = args.state_dir or args.out / "state"
    common = {
        "signer": LocalSigner(),
        "state_dir": state_dir,
        "now": now,
        "customer_id": args.customer,
        "entitlements": ents,
        "expires_days": args.expires_days,
        "sequence": args.sequence,
    }
    try:
        source = load_source(args.src)
        if args.group == "bundle":
            built = build_kgb(
                source,
                args.channel,
                delta_from=args.delta_from,
                include_oci=not args.no_oci,
                level=args.level,
                **common,
            )
            args.out.mkdir(parents=True, exist_ok=True)
            target = args.out / built.name
            target.write_bytes(built.data)
            print(
                f"{target} type={built.type} sequence={built.sequence} "
                f"sha256={built.sha256} bytes={len(built.data)}"
            )
        else:
            result = build_index(source, args.channel, **common)
            write_files(args.out, result.files)
            print(
                f"{args.out} channel={result.channel} sequence={result.sequence} "
                f"files={len(result.files)}"
            )
    except (BuildError, ValidationError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
