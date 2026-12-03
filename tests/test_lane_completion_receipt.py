"""#1006: a delivery counts for close only with a durable completion receipt.

A signed delivery file can exist before its publication checkpoint has finished, so the file alone does not prove
that the delivery completed. A new delivery writes a version-4 file that says a receipt is required and, once its
last check has passed, a signed receipt in the hidden `lane-deliveries/.completion/` folder. Close accepts a
version-4 file only with a valid receipt and holds every older file (version 3, 2 or none) for a fresh delivery.
"""

from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path

import pytest

from agenttalk import cli, lanes
from agenttalk.store import Store
from test_lanes import _commit, _repo, _run_raw
from test_lane_record_identity import _assign, _damage, _deliver_l1, _l1_work, _rows, _write_rows

RECEIPT_NAME = re.compile(r"\.[0-9a-f]{32}\.receipt")


@pytest.fixture
def lanes2(tmp_path):
    """Lanes l1 and l2 with a checkout each; l1 has one commit to deliver. Returns (root, store)."""
    root, base = _repo(tmp_path)
    _assign(root, base, "l1", "src/core/one")
    _assign(root, base, "l2", "src/core/two")
    store = Store(root)
    rows = lanes.load_lanes(store)["lanes"]
    _l1_work(Path(rows["l1"]["worktree_path"]))
    l2 = Path(rows["l2"]["worktree_path"])
    (l2 / "src" / "core" / "two").mkdir(parents=True)
    _commit(l2, "src/core/two/x.py", "l2 work\n")
    return root, store


def _deliveries(store: Store) -> Path:
    return store.dir / lanes.DELIVERIES_DIRNAME


def _finals(store: Store, lane_id: str = "l1") -> list[Path]:
    return sorted(_deliveries(store).glob(f"{lane_id}-*.json"))


def _final(store: Store, lane_id: str = "l1") -> Path:
    finals = _finals(store, lane_id)
    assert len(finals) == 1, finals
    return finals[0]


def _receipts(store: Store) -> list[Path]:
    folder = _deliveries(store) / ".completion"
    return sorted(folder.iterdir()) if folder.is_dir() else []


def _key(store: Store) -> Path:
    return _deliveries(store) / lanes.INTEGRITY_KEY_FILENAME


def _eval(store: Store, path: Path) -> dict:
    return cli._close_worktree_eval(store, {"lane_delivery_artifact": str(path)})


def _close_check(root: Path, path: Path, capsys, close_id: str = "r1") -> tuple[int, dict]:
    head = json.loads(path.read_text(encoding="utf-8"))["delivered_head"]
    assert (
        _run_raw(
            [
                "close",
                "open",
                "--id",
                close_id,
                "--from",
                "lead",
                "--scope",
                "release",
                "--revision",
                head,
                "--lane-artifact",
                str(path),
            ],
            root,
        )
        == 0
    )
    capsys.readouterr()
    code = _run_raw(["close", "check", "--id", close_id, "--json"], root)
    return code, json.loads(capsys.readouterr().out)


def _resign(store: Store, path: Path, *, drop: tuple = (), **changes) -> None:
    """Rewrite a final with `changes`, signed again with the store's key (valid evidence, other bytes)."""
    data = json.loads(path.read_text(encoding="utf-8"))
    for key in drop:
        data.pop(key, None)
    data.update(changes)
    data["integrity_token"] = lanes.compute_integrity_token(store, data)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8")


def _swap_final(store: Store) -> None:
    _resign(store, _final(store), delivered_at="2001-01-01T00:00:00Z")


_V3_ONLY = ("artifact_state", "transaction_id", "lane_instance_id", "lane_generation", "release_class")


def _as_version(store: Store, path: Path, version: int | None) -> None:
    data = json.loads(path.read_text(encoding="utf-8"))
    if version == 3:
        _resign(store, path, drop=("completion_protocol",), integrity_version=3)
    elif version == 2:
        snapshot = dict(data["evaluation_snapshot"], evaluation_version=lanes.LEGACY_EVALUATION_VERSION)
        _resign(store, path, drop=("completion_protocol", *_V3_ONLY), integrity_version=2, evaluation_snapshot=snapshot)
    else:
        _resign(store, path, drop=("completion_protocol", "integrity_version", "evaluation_snapshot", *_V3_ONLY))


# ------------------------------------------------------------------ the new format and the receipt it gets


def test_1006_a_new_delivery_writes_v4_evidence_with_the_signed_receipt_intent_and_a_receipt(lanes2, monkeypatch):
    root, store = lanes2
    prepared = []
    real = lanes.write_prepared_delivery_artifact

    def keep_prepared(*args, **kwargs):
        record = real(*args, **kwargs)
        prepared.append(json.loads(Path(record["prepared_artifact"]).read_text(encoding="utf-8")))
        return record

    monkeypatch.setattr(lanes, "write_prepared_delivery_artifact", keep_prepared)
    assert _deliver_l1(root) == 0
    final = json.loads(_final(store).read_text(encoding="utf-8"))
    for data in (prepared[0], final):
        assert data["integrity_version"] == 4
        assert data["completion_protocol"] == "receipt-v1"
    assert len(_receipts(store)) == 1
    assert _eval(store, _final(store))["status"] == "verified"


def test_1006_receipts_are_hidden_from_every_reader_of_finals(lanes2):
    """P3-4: the folder and the file name both start with a dot, and the name is not *.json."""
    root, store = lanes2
    assert _deliver_l1(root) == 0
    receipts = _receipts(store)
    assert len(receipts) == 1 and RECEIPT_NAME.fullmatch(receipts[0].name), receipts
    assert sorted(_deliveries(store).glob("*.json")) == [_final(store)]  # the roster expertise reader's glob
    visible = [p.name for p in _deliveries(store).rglob("*") if p.is_file() and p.name[0] != "."]
    assert visible == [_final(store).name]  # tests/test_lane_cross_store_cleanup.py's listing
    assert not list(_deliveries(store).rglob("*.json.*"))


def test_1006_an_advisory_delivery_gets_the_same_v4_final_and_receipt(tmp_path):
    """P3-3: one code path; a non-release lane's delivery is completed the same way."""
    root, base = _repo(tmp_path)
    _assign(root, base, "a1", "src/core", worktree=False)
    _commit(root, "src/core/a.py", "advisory work\n")
    store = Store(root)
    assert _run_raw(["lane", "deliver", "--id", "a1", "--from", "dev"], root) == 0
    data = json.loads(_final(store, "a1").read_text(encoding="utf-8"))
    assert (data["integrity_version"], data["release_class"]) == (4, False)
    assert len(_receipts(store)) == 1


# ------------------------------------------------------------------ "completed" = the last check passed AND the receipt


def _fail_first_live_check(monkeypatch, after=None):
    real = lanes.validate_delivery_artifact
    state = {"calls": 0}

    def check(*args, **kwargs):
        if kwargs.get("require_live_marker"):
            state["calls"] += 1
            if after is None and state["calls"] == 1:
                raise lanes.LaneError("injected: the last check failed")
            data = real(*args, **kwargs)
            if after is not None and state["calls"] == 1:
                after()
            return data
        return real(*args, **kwargs)

    monkeypatch.setattr(lanes, "validate_delivery_artifact", check)
    return state


def test_1006_a_failed_last_check_leaves_no_receipt_and_close_holds_until_the_retry(lanes2, monkeypatch, capsys):
    root, store = lanes2
    state = _fail_first_live_check(monkeypatch)
    assert _deliver_l1(root) == 2
    assert state["calls"] == 1
    assert _receipts(store) == []
    assert _eval(store, _final(store))["status"] == "unverified"
    monkeypatch.undo()
    assert _deliver_l1(root) == 0  # the same command again: the publish_pending=false retry path
    assert len(_receipts(store)) == 1
    assert _eval(store, _final(store))["status"] == "verified"


@pytest.mark.parametrize("change", ["copy", "removed"])
def test_1006_a_row_changed_before_the_completion_recheck_gets_no_receipt(lanes2, monkeypatch, capsys, change):
    """A reset (the row removed) or a copied row after the last check but before the locked recheck."""
    root, store = lanes2

    def change_row():
        if change == "copy":
            _damage(store, "copy")
        else:
            data = _rows(store)
            del data["lanes"]["l1"]
            _write_rows(store, data)

    _fail_first_live_check(monkeypatch, after=change_row)
    assert _deliver_l1(root) == 2
    assert _receipts(store) == []
    result = _eval(store, _final(store))
    assert result["status"] == "unverified" and "completion receipt" in result["reason"], result


@pytest.mark.parametrize("change", ["copy", "removed"])
def test_1006_a_row_changed_after_the_completion_recheck_keeps_its_receipt(lanes2, monkeypatch, capsys, change):
    """The receipt records a checkpoint already observed; a later lane change never undoes it."""
    root, store = lanes2
    real = getattr(lanes, "write_completion_receipt", None)
    called = []

    def change_then_write(*args, **kwargs):
        called.append(True)
        if change == "copy":
            _damage(store, "copy")
        else:
            data = _rows(store)
            del data["lanes"]["l1"]
            _write_rows(store, data)
        return real(*args, **kwargs)

    monkeypatch.setattr(lanes, "write_completion_receipt", change_then_write, raising=False)
    _deliver_l1(root)
    assert called and len(_receipts(store)) == 1
    assert _eval(store, _final(store))["status"] == "verified"


def test_1006_a_final_swapped_after_the_recheck_gets_no_receipt(lanes2, monkeypatch, capsys):
    """P3-1: the digest is taken at the locked recheck and compared at publication."""
    root, store = lanes2
    real = getattr(lanes, "write_completion_receipt", None)

    def swap_then_write(*args, **kwargs):
        _swap_final(store)
        return real(*args, **kwargs)

    monkeypatch.setattr(lanes, "write_completion_receipt", swap_then_write, raising=False)
    assert _deliver_l1(root) == 2
    assert _receipts(store) == []
    assert _eval(store, _final(store))["status"] == "unverified"


def test_1006_a_receipt_that_cannot_be_written_fails_the_delivery_and_skips_cleanup(lanes2, monkeypatch, capsys):
    """P3-5: `lane deliver` exits 2, the checkout stays (cleanup pending), close holds; the same command finishes."""
    from agenttalk import store as store_mod

    root, store = lanes2
    checkout = Path(lanes.load_lanes(store)["lanes"]["l1"]["worktree_path"])
    real = store_mod._publish_text_no_replace

    def refuse_receipts(path, *args, **kwargs):
        if Path(path).parent.name == ".completion":
            raise OSError("injected: disk full")
        return real(path, *args, **kwargs)

    monkeypatch.setattr(store_mod, "_publish_text_no_replace", refuse_receipts)
    capsys.readouterr()
    assert _deliver_l1(root) == 2
    err = capsys.readouterr().err
    assert "completion receipt" in err and "retry the same command" in err, err
    assert checkout.is_dir()
    assert lanes.load_lanes(store)["lanes"]["l1"]["cleanup_pending"] is True
    assert _receipts(store) == []
    assert _eval(store, _final(store))["status"] == "unverified"
    monkeypatch.undo()
    assert _deliver_l1(root) == 0
    assert not checkout.exists()
    assert len(_receipts(store)) == 1
    assert _eval(store, _final(store))["status"] == "verified"


def test_1006_an_existing_receipt_is_verified_never_replaced(lanes2, capsys):
    root, store = lanes2
    assert _deliver_l1(root) == 0
    receipts = _receipts(store)
    assert len(receipts) == 1
    good = receipts[0].read_bytes()
    assert _deliver_l1(root) == 0  # a retry of a finished delivery accepts its own receipt
    assert receipts[0].read_bytes() == good
    bad = json.loads(good)
    bad["completed_at"] = "2001-01-01T00:00:00Z"
    receipts[0].write_text(json.dumps(bad), encoding="utf-8")
    tampered = receipts[0].read_bytes()
    capsys.readouterr()
    assert _deliver_l1(root) == 2
    assert "was not replaced" in capsys.readouterr().err
    assert receipts[0].read_bytes() == tampered
    assert _eval(store, _final(store))["status"] == "unverified"


def test_1006_the_receipt_is_published_holding_only_the_transaction_lock(lanes2, monkeypatch):
    """P2-B: transaction (80) is held; the acceptance (110) and config (130) locks are already released."""
    from agenttalk import lock_order

    root, store = lanes2
    real = getattr(lanes, "write_completion_receipt", None)
    seen = []

    def spy(*args, **kwargs):
        held = getattr(lock_order._local, "held", {}) or {}
        seen.append(sorted(rank for stack in held.values() for rank, _name in stack))
        return real(*args, **kwargs)

    monkeypatch.setattr(lanes, "write_completion_receipt", spy, raising=False)
    assert _deliver_l1(root) == 0
    assert seen == [[80]]


# ------------------------------------------------------------------ what the close reader accepts


def _break_receipt(store: Store, root: Path, kind: str) -> None:
    receipts = _receipts(store)
    receipt = receipts[0] if receipts else None
    if kind == "missing":
        if receipt is not None:
            receipt.unlink()
    elif kind == "partial":
        if receipt is not None:
            text = receipt.read_bytes()
            receipt.write_bytes(text[: len(text) // 2])
    elif kind == "damaged":
        if receipt is not None:
            data = json.loads(receipt.read_text(encoding="utf-8"))
            data["lane_generation"] = int(data["lane_generation"]) + 1
            receipt.write_text(json.dumps(data), encoding="utf-8")
    elif kind == "another-delivery":
        assert _run_raw(["lane", "deliver", "--id", "l2", "--from", "dev"], root) == 0
        other = [p for p in _receipts(store) if p != receipt]
        if receipt is not None and other:
            receipt.write_bytes(other[0].read_bytes())
    elif kind == "forged":  # another delivery's signed receipt, its fields rewritten to describe this one
        assert _run_raw(["lane", "deliver", "--id", "l2", "--from", "dev"], root) == 0
        other = [p for p in _receipts(store) if p != receipt]
        if receipt is not None and other:
            own = json.loads(receipt.read_text(encoding="utf-8"))
            forged = json.loads(other[0].read_text(encoding="utf-8"))
            forged.update({k: v for k, v in own.items() if k not in ("receipt_mac", "completed_at")})
            receipt.write_text(json.dumps(forged), encoding="utf-8")
    elif kind == "another-store":
        _key(store).write_text("ab" * 32, encoding="utf-8")  # another store's key: the final re-signed with it
        _resign(store, _final(store))
    elif kind == "final-bytes":
        _swap_final(store)


HOLD_REASONS = {
    "missing": "has no completion receipt",
    "partial": "the completion receipt is not in a supported format",
    "damaged": "completion receipt",
    "another-delivery": "the completion receipt describes another delivery",
    "forged": "the completion receipt is damaged",
    "another-store": "the completion receipt belongs to another store",
    "final-bytes": "the delivery file changed after its completion receipt was written",
}


@pytest.mark.parametrize("kind", list(HOLD_REASONS))
def test_1006_close_holds_a_final_whose_receipt_is_missing_or_wrong(lanes2, capsys, kind):
    root, store = lanes2
    assert _deliver_l1(root) == 0
    _break_receipt(store, root, kind)
    result = _eval(store, _final(store))
    assert result["status"] == "unverified", result
    assert HOLD_REASONS[kind] in result["reason"], result


def _pending_marker(store: Store, path: Path) -> dict:
    """The row's later marker that says this same delivery is still pending (a row restored or rewritten later)."""
    row = lanes.load_lanes(store)["lanes"]["l1"]
    return {
        "transaction_id": row["delivery_transaction_id"],
        "lane_id": "l1",
        "lane_instance_id": row["instance_id"],
        "lane_generation": row["generation"],
        "head_sha": row["delivered_head"],
        "committed_artifact": str(path),
        "prepared_artifact": row.get("prepared_artifact"),
    }


def test_1006_a_later_pending_marker_does_not_undo_a_verified_receipt(lanes2, capsys):
    """Proven completion stays proven: close reads the final and its receipt, not the mutable lane row."""
    root, store = lanes2
    assert _deliver_l1(root) == 0
    path = _final(store)
    data = _rows(store)
    data["lanes"]["l1"]["publish_pending"] = _pending_marker(store, path)
    _write_rows(store, data)
    assert _eval(store, path)["status"] == "verified"
    code, result = _close_check(root, path, capsys)
    assert result["worktree_isolation"]["status"] == "verified", result


@pytest.mark.parametrize("where", ["whole-receipt", "inside-a-field"])
def test_1006_a_deeply_nested_receipt_is_a_hold_never_a_crash(lanes2, capsys, where):
    """30,000 levels (60 KB, under the size limit) make the JSON decoder raise RecursionError on 3.14; on 3.10 about
    1,000 levels already do. The reader bounds nesting before it decodes, so every version gives the same HOLD."""
    root, store = lanes2
    assert _deliver_l1(root) == 0
    [receipt] = _receipts(store)
    deep = "[" * 30000 + "]" * 30000
    if where == "whole-receipt":
        receipt.write_text(deep, encoding="utf-8")
    else:
        text = receipt.read_text(encoding="utf-8")
        generation = json.loads(text)["lane_generation"]
        receipt.write_text(text.replace(f'"lane_generation": {generation}', f'"lane_generation": {deep}'), "utf-8")
    result = _eval(store, _final(store))
    assert result["status"] == "unverified", result
    assert "the completion receipt is not in a supported format (it is nested too deeply)" in result["reason"], result


@pytest.mark.skipif(sys.platform != "win32", reason="a case alias of the same file exists on Windows")
def test_1006_another_spelling_of_the_same_final_keeps_its_receipt(lanes2, capsys):
    root, store = lanes2
    assert _deliver_l1(root) == 0
    path = _final(store)
    alias = path.with_name(path.name.upper())
    assert os.path.samefile(path, alias) and alias.name != path.name
    assert _eval(store, path)["status"] == "verified"
    assert _eval(store, alias)["status"] == "verified"


def test_1006_close_check_and_its_json_hold_a_final_without_its_receipt(lanes2, capsys):
    root, store = lanes2
    assert _deliver_l1(root) == 0
    for receipt in _receipts(store):
        receipt.unlink()
    code, result = _close_check(root, _final(store), capsys)
    assert code != 0 and result["verdict"] != "GO"
    assert result["worktree_isolation"]["status"] == "unverified"
    assert any(
        h["code"] == "worktree_isolation_unverified" and "completion receipt" in h["detail"] for h in result["holds"]
    ), result["holds"]


def test_1006_a_missing_key_is_a_hold_and_no_check_creates_one(lanes2, capsys):
    """P2-A: the verifier reads the key; it never makes one."""
    root, store = lanes2
    assert _deliver_l1(root) == 0
    _key(store).unlink()
    code, result = _close_check(root, _final(store), capsys)
    assert code != 0 and result["verdict"] != "GO"
    assert result["worktree_isolation"]["status"] == "unverified"
    assert "integrity key is missing" in result["worktree_isolation"]["reason"], result["worktree_isolation"]
    assert not _key(store).exists()


# ------------------------------------------------------------------ older evidence (P3-2 census, owner decision 4)


@pytest.mark.parametrize("version", [3, 2, None])
def test_1006_older_finals_are_held_for_a_fresh_delivery(lanes2, capsys, version):
    """v3 used to pass at the point-in-time path, v2 and unversioned ones at the branch-tip path."""
    root, store = lanes2
    assert _deliver_l1(root) == 0
    path = _final(store)
    _as_version(store, path, version)
    lanes.validate_delivery_artifact(
        path, lane_id="l1", head_sha=json.loads(path.read_text(encoding="utf-8"))["delivered_head"], store=store
    )  # still well-formed, signed evidence of its version
    result = _eval(store, path)
    assert result["status"] == "unverified", result
    assert "predates completion receipts" in result["reason"], result


def test_1006_a_v3_final_keeps_its_own_signed_fields_and_snapshot_version(lanes2):
    """The version bump must not read v3 as v2 (signed fields) or as legacy (evaluation snapshot)."""
    root, store = lanes2
    assert _deliver_l1(root) == 0
    path = _final(store)
    _as_version(store, path, 3)
    data = json.loads(path.read_text(encoding="utf-8"))
    checked = lanes.validate_delivery_artifact(
        path, lane_id="l1", head_sha=data["delivered_head"], store=store, require_isolation=True
    )
    assert checked["integrity_version"] == 3
    tampered = dict(data, lane_generation=data["lane_generation"] + 1)  # a v3-only signed field
    assert not lanes.verify_integrity_token(store, tampered)


def test_1006_a_v3_prepared_copy_is_never_consumable(lanes2):
    root, store = lanes2
    assert _deliver_l1(root) == 0
    path = _final(store)
    _resign(store, path, drop=("completion_protocol",), integrity_version=3, artifact_state="prepared")
    with pytest.raises(lanes.LaneError, match="nonconsumable"):
        lanes.validate_delivery_artifact(
            path, lane_id="l1", head_sha=json.loads(path.read_text(encoding="utf-8"))["delivered_head"], store=store
        )


def test_1006_a_v4_final_that_claims_a_non_release_lane_cannot_satisfy_a_release_close(lanes2):
    root, store = lanes2
    assert _deliver_l1(root) == 0
    path = _final(store)
    _resign(store, path, release_class=False)
    with pytest.raises(lanes.LaneError, match="non-release advisory"):
        lanes.validate_delivery_artifact(
            path,
            lane_id="l1",
            head_sha=json.loads(path.read_text(encoding="utf-8"))["delivered_head"],
            store=store,
            require_isolation=True,
        )


def test_1006_an_unknown_integrity_version_fails_closed(lanes2):
    root, store = lanes2
    assert _deliver_l1(root) == 0
    path = _final(store)
    _resign(store, path, integrity_version=5)
    result = _eval(store, path)
    assert result["status"] == "unverified" and "integrity version is unsupported" in result["reason"], result


# ------------------------------------------------------------------ a proven completion stays proven


def test_1006_a_receipt_survives_reset(lanes2, capsys):
    root, store = lanes2
    assert _deliver_l1(root) == 0
    path = _final(store)
    assert len(_receipts(store)) == 1
    assert _run_raw(["reset"], root) == 0
    assert len(_receipts(store)) == 1
    assert _eval(store, path)["status"] == "verified"


def test_1006_recover_refuses_to_quarantine_a_final_whose_receipt_exists(lanes2, capsys):
    """P3-7: a row put back into an unfinished state must not move a proven final aside."""
    root, store = lanes2
    assert _deliver_l1(root) == 0
    path = _final(store)
    data = _rows(store)
    data["lanes"]["l1"]["publish_pending"] = True
    _write_rows(store, data)
    before = lanes.lanes_path(store).read_bytes()
    capsys.readouterr()
    assert _run_raw(["lane", "recover", "--id", "l1", "--reason", "test"], root) == 2
    assert "completion receipt" in capsys.readouterr().err
    assert path.exists() and len(_receipts(store)) == 1
    assert not list(_deliveries(store).glob(".recovery-quarantine/*"))
    assert lanes.lanes_path(store).read_bytes() == before
    assert _eval(store, path)["status"] == "verified"  # the refused recovery left the proof usable for close


def test_1006_the_abort_refuses_to_quarantine_a_final_whose_receipt_exists(lanes2, capsys):
    """P3-7: the terminal-binding abort quarantines a rejected final; a proven one is refused instead."""
    root, store = lanes2
    assert _deliver_l1(root) == 0
    path = _final(store)
    pending = _pending_marker(store, path)
    data = _rows(store)
    data["lanes"]["l1"]["publish_pending"] = dict(pending)  # the row an abort would see
    _write_rows(store, data)
    with pytest.raises(lanes.LaneError, match="completion receipt"):
        cli._lane_abort_terminal_binding(store, "l1", pending, artifact=path)
    assert path.exists() and len(_receipts(store)) == 1
    assert _eval(store, path)["status"] == "verified"  # the refused abort left the proof usable for close
