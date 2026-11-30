"""ES: El constructor produce paquetes que el SDK acepta; deltas, sequence y determinismo.

EN: The builder produces packages the SDK accepts; deltas, sequence and determinism.
"""

from __future__ import annotations

from datetime import timedelta

import pytest
from kordada_gear_sdk.registry.testing.fixtures import ENTITLEMENT, ITEM_ID
from kordada_gear_sdk.registry.verify import ChannelState, IndexState, verify_kgb
from support import T0

from k_registry.builder import build_index, build_kgb, load_source
from k_registry.builder.state import load_state
from k_registry.errors import BuildError, DeltaBaseError


def kgb(src, signer, state_dir, now, **kw):
    return build_kgb(
        load_source(src.root), "stable", signer=signer, state_dir=state_dir, now=now, **kw
    )


def verify(tmp_path, data, trust, now, *, seen=None, name="p.kgb", **kw):
    path = tmp_path / name
    path.write_bytes(data)
    state = ChannelState(IndexState(sequence_seen=seen)) if seen is not None else None
    return verify_kgb(
        path, trust=trust, now=now, staging=tmp_path / ("stg-" + name), state=state, **kw
    )


def test_full_kgb_is_accepted_by_the_sdk(tmp_path, make_source, signer, trust, now):
    src = make_source(versions=("1.4.0", "1.4.1"))
    built = kgb(src, signer, tmp_path / "st", T0)
    assert built.type == "full" and built.sequence == 1 and built.base_sequence is None
    res = verify(tmp_path, built.data, trust, now)
    assert res.ok, res.steps
    assert {r.version for r in res.releases} == {"1.4.0", "1.4.1"}
    assert res.index.items[0].latest == "1.4.1"
    assert res.bundle.customer_id == "customer-acme-test"


def test_delta_kgb_is_accepted_and_carries_only_new_versions(
    tmp_path, make_source, signer, trust, now
):
    src = make_source(versions=("1.4.0",))
    st = tmp_path / "st"
    first = kgb(src, signer, st, T0)
    src.add_version("1.4.1")
    delta = kgb(src, signer, st, T0 + timedelta(hours=1), delta_from=first.sequence)
    assert delta.type == "delta" and delta.sequence == 2 and delta.base_sequence == 1
    res = verify(tmp_path, delta.data, trust, now, seen=1)
    assert res.ok, res.steps
    assert {r.version for r in res.releases} == {"1.4.1"}
    paths = {f.path for f in res.bundle.files}
    assert not any("/1.4.0/" in p for p in paths)
    assert any("/1.4.1/" in p and p.endswith(".whl") for p in paths)
    assert "index/stable.json" in paths  # ES: el índice va completo / EN: index is complete
    # ES: el delta sobre una base distinta de la actual lo rechaza el verificador.
    # EN: a delta over a different current base is rejected by the verifier.
    wrong = verify(tmp_path, delta.data, trust, now, seen=5, name="w.kgb")
    assert not wrong.ok


def test_delta_with_unknown_base_is_rejected_and_consumes_no_sequence(
    tmp_path, make_source, signer
):
    src = make_source(versions=("1.4.0",))
    st = tmp_path / "st"
    kgb(src, signer, st, T0)
    src.add_version("1.4.1")
    for base in (7, 2, 0):  # ES: inexistente, la propia (nueva), nunca existió
        with pytest.raises(DeltaBaseError):
            kgb(src, signer, st, T0 + timedelta(hours=1), delta_from=base)
    # ES: los fallos no gastan sequence ni cambian el estado. EN: failures spend no sequence.
    assert load_state(st, "stable").sequence == 1
    ok = kgb(src, signer, st, T0 + timedelta(hours=1), delta_from=1)
    assert ok.sequence == 2


def test_delta_base_must_belong_to_the_channel(tmp_path, make_source, signer):
    src = make_source(versions=("1.4.0",))
    src.add_version("1.4.1", channels=("stable", "lts"))
    st = tmp_path / "st"
    build_index(load_source(src.root), "lts", signer=signer, state_dir=st, now=T0)
    build_index(load_source(src.root), "lts", signer=signer, state_dir=st, now=T0, sequence=10)
    kgb(src, signer, st, T0)  # ES: stable#1 / EN: stable#1
    # ES: 10 existió en lts, no en stable. EN: 10 existed in lts, not in stable.
    src.add_version("1.4.2")
    with pytest.raises(DeltaBaseError):
        kgb(src, signer, st, T0 + timedelta(hours=2), delta_from=10)


def test_sequence_grows_only_when_content_changes(tmp_path, make_source, signer):
    src = make_source(versions=("1.4.0",))
    st = tmp_path / "st"
    a = kgb(src, signer, st, T0)
    again = kgb(src, signer, st, T0 + timedelta(days=1))
    assert again.sequence == a.sequence == 1
    assert again.data == a.data  # ES: sin cambios, idéntico / EN: no changes, identical
    src.add_version("1.4.1")
    b = kgb(src, signer, st, T0 + timedelta(days=2))
    src.add_version("1.5.0", change_type="minor")
    c = kgb(src, signer, st, T0 + timedelta(days=3))
    assert (a.sequence, b.sequence, c.sequence) == (1, 2, 3)
    with pytest.raises(BuildError):
        kgb(src, signer, st, T0 + timedelta(days=4), sequence=3)  # ES: no puede bajar ni repetir
    assert load_state(st, "stable").published == (1, 2, 3)


def test_introduced_json_is_kept_for_deltas(tmp_path, make_source, signer):
    import json

    src = make_source(versions=("1.4.0",))
    st = tmp_path / "st"
    kgb(src, signer, st, T0)
    src.add_version("1.4.1")
    kgb(src, signer, st, T0 + timedelta(hours=1))
    data = json.loads((st / "stable" / "introduced.json").read_text())
    assert data == {f"{ITEM_ID}/1.4.0": 1, f"{ITEM_ID}/1.4.1": 2}


def test_result_is_deterministic(tmp_path, make_source, signer):
    src = make_source(versions=("1.4.0", "1.4.1"))
    one = kgb(src, signer, tmp_path / "a", T0)
    two = kgb(src, signer, tmp_path / "b", T0)
    assert one.data == two.data and one.sha256 == two.sha256 and one.name == two.name
    d1 = kgb(src, signer, tmp_path / "a", T0, delta_from=None)
    assert d1.data == one.data
    ia = build_index(
        load_source(src.root), "stable", signer=signer, state_dir=tmp_path / "c", now=T0
    )
    ib = build_index(
        load_source(src.root), "stable", signer=signer, state_dir=tmp_path / "d", now=T0
    )
    assert ia.files == ib.files


def test_unsigned_release_is_signed_and_signed_one_is_kept(
    tmp_path, make_source, signer, trust, now
):
    src = make_source(versions=("1.4.0",))
    folder = src.add_version("1.4.1", signed=True)
    pre_signed = (folder / "release.json.sig").read_bytes()
    built = kgb(src, signer, tmp_path / "st", T0)
    res = verify(tmp_path, built.data, trust, now)
    assert res.ok, res.steps  # ES: ambas firmas son del rol metadata / EN: both metadata-signed
    kept = (res.staging / "items" / ITEM_ID / "1.4.1" / "release.json.sig").read_bytes()
    assert kept == pre_signed


def test_withdrawn_versions_come_from_the_advisories(tmp_path, make_source, signer, trust, now):
    src = make_source(versions=("1.4.0", "1.4.1"))
    src.write_advisories(
        {
            "withdrawn": [
                {
                    "item_id": ITEM_ID,
                    "version": "1.4.1",
                    "reason": {"es": "Retirada de prueba.", "en": "Test withdrawal."},
                }
            ]
        }
    )
    built = kgb(src, signer, tmp_path / "st", T0)
    res = verify(tmp_path, built.data, trust, now)
    assert res.ok, res.steps
    item = res.index.items[0]
    assert item.withdrawn == ["1.4.1"] and item.latest == "1.4.0"
    assert (ITEM_ID, "1.4.1") in res.withdrawn


def test_channel_filter_and_entitlements(tmp_path, make_source, signer):
    src = make_source(versions=("1.4.0",))
    src.add_version("1.4.1", channels=("stable", "lts"))
    out = build_index(
        load_source(src.root), "lts", signer=signer, state_dir=tmp_path / "st", now=T0
    )
    assert [p for p in out.files if p.endswith("release.json")] == [
        f"items/{ITEM_ID}/1.4.1/release.json"
    ]
    # ES: sin licencia hay que decir a quién va el índice. EN: with no licence, say who it is for.
    bare = make_source(licence=False, name="bare")
    with pytest.raises(BuildError):
        build_index(
            load_source(bare.root), "stable", signer=signer, state_dir=tmp_path / "s2", now=T0
        )
    ok = build_index(
        load_source(bare.root),
        "stable",
        signer=signer,
        state_dir=tmp_path / "s2",
        now=T0,
        entitlements=(ENTITLEMENT,),
    )
    assert ok.sequence == 1
    with pytest.raises(BuildError):  # ES: un .kgb además necesita cliente / EN: and a customer
        kgb(bare, signer, tmp_path / "s3", T0, entitlements=(ENTITLEMENT,))


def test_tampered_kgb_fails_verification(tmp_path, make_source, signer, trust, now):
    src = make_source()
    built = kgb(src, signer, tmp_path / "st", T0)
    assert verify(tmp_path, built.data, trust, now).ok
    i = len(built.data) // 2
    bad = built.data[:i] + bytes([built.data[i] ^ 1]) + built.data[i + 1 :]
    assert not verify(tmp_path, bad, trust, now, name="bad.kgb").ok
    assert not verify(tmp_path, built.data[:-3], trust, now, name="cut.kgb").ok


def test_artifact_not_matching_its_release_is_rejected(tmp_path, make_source, signer):
    src = make_source(versions=("1.4.0",))
    wheel = next((src.root / "items").rglob("*.whl"))
    wheel.write_bytes(wheel.read_bytes() + b"x")
    with pytest.raises(BuildError):
        load_source(src.root)
    _ = signer, T0


def test_unknown_item_in_catalog_and_stray_files_are_rejected(tmp_path, make_source):
    src = make_source(versions=("1.4.0",))
    (next((src.root / "items").iterdir()) / "1.4.0" / "evil.sh").write_text("x")
    with pytest.raises(BuildError):
        load_source(src.root)
    other = tmp_path / "o"
    src2 = type(src)(other, src.signer)
    src2.add_version("1.4.0")
    src2.write_json("catalog.json", {"items": {}})
    with pytest.raises(BuildError):
        load_source(other)


def test_licence_must_cover_the_channel(tmp_path, make_source, signer):
    src = make_source()
    src.write_licence(channels=("lts",))
    with pytest.raises(BuildError):
        kgb(src, signer, tmp_path / "st", T0)
