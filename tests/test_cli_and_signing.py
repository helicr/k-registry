"""ES: CLI y firmantes. EN: CLI and signers."""

from __future__ import annotations

from pathlib import Path

import pytest
from kordada_gear_sdk.registry.verify import ChannelState, IndexState, verify_kgb

from k_registry import cli
from k_registry.signing.kms import KmsSigner
from k_registry.signing.local import LocalSigner

NOW_ARG = "2026-11-29T22:00:00+00:00"


def run(*args) -> int:
    return cli.main([str(a) for a in args])


def test_cli_bundle_build_full_and_delta(tmp_path, make_source, trust, now, capsys):
    src = make_source(versions=("1.4.0",))
    out = tmp_path / "out"
    base = ["--channel", "stable", "--from", src.root, "--out", out, "--now", NOW_ARG]
    assert run("bundle", "build", *base, "--test-signer") == 0
    src.add_version("1.4.1")
    base2 = [
        "--channel",
        "stable",
        "--from",
        src.root,
        "--out",
        out,
        "--now",
        "2026-11-29T23:00:00Z",
    ]
    assert run("bundle", "build", *base2, "--delta-from", 1, "--test-signer") == 0
    files = sorted(p.name for p in out.glob("*.kgb"))
    assert files == [
        "kordada-gear-customer-acme-test-stable-20261129-delta-1.kgb",
        "kordada-gear-customer-acme-test-stable-20261129.kgb",
    ]
    full = verify_kgb(out / files[1], trust=trust, now=now, staging=tmp_path / "s1")
    delta = verify_kgb(
        out / files[0],
        trust=trust,
        now=now,
        staging=tmp_path / "s2",
        state=ChannelState(IndexState(sequence_seen=1)),
    )
    # ES: el completo es la sequence 1 y el delta la 2. EN: the full one is #1, the delta #2.
    assert full.ok and full.bundle.sequence == 1
    assert delta.ok and delta.bundle.sequence == 2 and delta.bundle.base_sequence == 1
    assert "sequence=" in capsys.readouterr().out
    assert (out / "state" / "stable" / "introduced.json").is_file()


def test_cli_index_build_writes_signed_metadata(tmp_path, make_source):
    src = make_source()
    out = tmp_path / "idx"
    assert (
        run("index", "build", "--from", src.root, "--out", out, "--now", NOW_ARG, "--test-signer")
        == 0
    )
    for rel in ("index/stable.json", "index/stable.json.sig", "advisories/advisories.json.sig"):
        assert (out / rel).is_file()


def test_cli_requires_a_signer_and_reports_errors(tmp_path, make_source, capsys):
    src = make_source()
    out = tmp_path / "o"
    assert run("bundle", "build", "--from", src.root, "--out", out) == 2
    assert "KMS" in capsys.readouterr().err
    bad = ["--from", src.root, "--out", out, "--now", NOW_ARG, "--test-signer"]
    assert run("bundle", "build", *bad, "--delta-from", 9) == 1
    assert "error:" in capsys.readouterr().err
    assert not list(out.glob("*.kgb"))


def test_local_signer_roles():
    s = LocalSigner()
    assert s.for_role("metadata").keyid != s.for_role("bundle").keyid
    assert s.for_role("metadata").sign(b"x") == s.for_role("metadata").sign(b"x")
    with pytest.raises(ValueError):
        s.for_role("licence")  # ES: el constructor no firma licencias / EN: builder signs none


def test_kms_is_a_skeleton_without_gcp_calls():
    with pytest.raises(NotImplementedError):
        KmsSigner({"metadata": "projects/p/locations/l/keyRings/r/cryptoKeys/k"}).for_role("bundle")
    import k_registry.signing.kms as kms

    assert "google" not in Path(kms.__file__).read_text(encoding="utf-8").replace("Cloud KMS", "")
