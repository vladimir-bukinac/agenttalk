"""Failing-first evidence checks for the two xdist group-ID protocols."""

from __future__ import annotations

import json
import inspect
import shutil
from pathlib import Path

import pytest
import test_experiment_record as recorder_tests

from test_experiment_record import (
    CONFTEST,
    GROUPED,
    KILLED_GROUP,
    _crash_report,
    collected_ids,
    kinds,
    read_journals,
    records,
    run_parallel,
    write_journal,
)

er = recorder_tests.er
project = recorder_tests.project

pytest_plugins = ["pytester"]

LEGACY = Path(__file__).parent / "fixtures" / "experiment_record" / "legacy-xdist-3.8"


def _read(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def _write(path, rows):
    path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8", newline="\n")


def _resequenced_write(path, rows):
    for seq, row in enumerate(rows, 1):
        row["seq"] = seq
    rows[-1]["records"] = len(rows) - 1
    _write(path, rows)


def _copy_legacy(tmp_path, protocol=None):
    folder = tmp_path / "journals"
    shutil.copytree(LEGACY, folder)
    if protocol is not None:
        for path in folder.glob("journal-*.jsonl"):
            rows = _read(path)
            rows[0]["group_ids"] = protocol
            _write(path, rows)
    return folder


def _synthetic(tmp_path, protocol, raw, group, scheduler_id, *, expected, effective=None):
    folder = tmp_path / "synthetic"
    folder.mkdir()
    node = ("collection-manifest", {"source": "node", "source_worker": "gw0", "count": 1, "raw_ids": [raw]})
    sched = (
        "collection-manifest",
        {"source": "scheduler", "source_worker": "gw0", "count": 1, "raw_ids": [scheduler_id]},
    )
    write_journal(folder, "controller", 11, extra=(node, sched))
    write_journal(folder, "worker", 12, worker="gw0", starts=((raw, group),))
    for path in folder.glob("journal-*.jsonl"):
        rows = _read(path)
        rows[0]["group_ids"] = protocol
        if rows[0]["role"] == "controller":
            rows[0].update(dist="loadgroup", loadgroup=False)
        else:
            rows[0].update(dist="no", loadgroup=True)
        for row in rows:
            if row["kind"] == "collection-manifest" and row["source"] == "session":
                row["identities"][0].update(canonical_id=expected, effective_group=effective)
            if row["kind"] in {"item-start", "phase"}:
                row.update(canonical_id=expected, effective_group=effective)
                if row["kind"] == "item-start":
                    row["suffix_missing"] = group is not None and effective is None
        _write(path, rows)
    return folder


def test_k3_real_legacy_journals_still_reduce(er):
    expected = json.loads((LEGACY / "expected.json").read_text(encoding="utf-8"))
    baseline = json.loads((LEGACY / "summary.json").read_text(encoding="utf-8"))
    with_ids = er.reduce_journals(LEGACY, expected)
    without_ids = er.reduce_journals(LEGACY)
    assert with_ids["accepted"], with_ids["problems"]
    assert without_ids["accepted"], without_ids["problems"]
    assert with_ids["items"] == without_ids["items"]
    assert with_ids["groups"] == without_ids["groups"]
    assert {key: with_ids[key] for key in baseline} == baseline
    assert {key: without_ids[key] for key in baseline} == baseline


def test_s0_new_suffixed_run_without_scheduler_manifest_is_refused(er, tmp_path):
    folder = _copy_legacy(tmp_path, "suffixed")
    expected = json.loads((folder / "expected.json").read_text(encoding="utf-8"))
    summary = er.reduce_journals(folder, expected)
    assert "scheduler-manifest-missing" in kinds(summary["problems"]), summary["problems"]


@pytest.mark.parametrize(
    "mode,value,problem",
    [
        ("all", "unsupported", "group-ids-unsupported"),
        ("all", None, "group-ids-unsupported"),
        ("worker", "legacy", "group-ids-mismatch"),
        ("worker", "separate", "group-ids-mismatch"),
    ],
)
def test_f2_invalid_protocol_evidence_is_refused(er, tmp_path, mode, value, problem):
    folder = _copy_legacy(tmp_path, "suffixed" if mode == "worker" else None)
    paths = folder.glob("journal-*.jsonl") if mode == "all" else [next(folder.glob("journal-worker-*.jsonl"))]
    for path in paths:
        rows = _read(path)
        if mode == "worker" and value == "legacy":
            del rows[0]["group_ids"]
        else:
            rows[0]["group_ids"] = value
        _write(path, rows)
    summary = er.reduce_journals(folder)
    assert problem in kinds(summary["problems"]), summary["problems"]


def test_p1_every_process_records_group_protocol(project, er, tmp_path):
    from xdist.scheduler import LoadGroupScheduling

    expected = (
        "separate"
        if "group_names" in inspect.signature(LoadGroupScheduling.add_node_collection).parameters
        else "suffixed"
    )
    project.makepyfile(test_mod=GROUPED)
    folder = tmp_path / "records"
    run_parallel(project, folder).assert_outcomes(passed=3)
    for rows in read_journals(folder).values():
        start = next(row for row in rows if row["kind"] == "process-start")
        assert start["group_ids"] == expected


def test_p2_controller_records_scheduler_for_each_worker(project, er, tmp_path):
    project.makepyfile(test_mod=GROUPED)
    folder = tmp_path / "records"
    run_parallel(project, folder).assert_outcomes(passed=3)
    journals = read_journals(folder)
    controllers = [rows for rows in journals.values() if rows[0]["role"] == "controller"]
    assert len(controllers) == 1
    rows = controllers[0]
    node_workers = {r["source_worker"] for r in rows if r["kind"] == "collection-manifest" and r["source"] == "node"}
    sched_workers = {
        r["source_worker"] for r in rows if r["kind"] == "collection-manifest" and r["source"] == "scheduler"
    }
    assert node_workers and sched_workers == node_workers
    import xdist.scheduler

    separate = "group_names" in inspect.signature(xdist.scheduler.LoadGroupScheduling.add_node_collection).parameters
    nodes = {
        r["source_worker"]: r["raw_ids"] for r in rows if r["kind"] == "collection-manifest" and r["source"] == "node"
    }
    schedulers = [r for r in rows if r["kind"] == "collection-manifest" and r["source"] == "scheduler"]
    exit_seq = next(r["seq"] for r in rows if r["kind"] == "exit-status")
    for record in schedulers:
        raw_ids = nodes[record["source_worker"]]
        assert record["raw_ids"] == [raw + "@g1" if separate else raw for raw in raw_ids]
        assert record["seq"] < exit_seq


def test_s1_separate_ids_are_derived_from_scheduler(er, tmp_path):
    raw = "t.py::test_x"
    folder = _synthetic(tmp_path, "separate", raw, "g1", raw + "@g1", expected=raw, effective="g1")
    summary = er.reduce_journals(folder, [raw])
    assert summary["accepted"], summary["problems"]
    assert summary["groups"] == {"g1": ["gw0"]}


@pytest.mark.parametrize(
    "shape, answer",
    [
        ("old", "suffixed"),
        ("new", "separate"),
        ("extra", "unsupported"),
        ("keyword", "unsupported"),
        ("default", "unsupported"),
        ("variadic", "unsupported"),
        ("var_keyword", "unsupported"),
        ("bad_group_default", "unsupported"),
        ("renamed", "unsupported"),
        ("positional", "unsupported"),
        ("reordered", "unsupported"),
    ],
)
def test_f1_feature_check_distinguishes_signature_shapes(er, monkeypatch, shape, answer):
    def old(self, node, collection):
        pass

    def new(self, node, collection, group_names=None):
        pass

    def extra(self, node, collection, group_names=None, extra=None):
        pass

    def keyword(self, node, collection, *, group_names=None):
        pass

    def default(self, node, collection=None):
        pass

    def variadic(self, node, collection, *args):
        pass

    def var_keyword(self, node, collection, **kwargs):
        pass

    def bad_group_default(self, node, collection, group_names="missing"):
        pass

    def renamed(self, node, items):
        pass

    def positional(self, node, collection, /):
        pass

    def reordered(self, collection, node):
        pass

    shape_signature = inspect.signature(locals()[shape])
    monkeypatch.setattr(inspect, "signature", lambda _: shape_signature)
    assert er.group_ids_protocol() == answer


def test_f1_signature_introspection_failure_is_unsupported(er, monkeypatch):
    def fail(_):
        raise ValueError("signature unavailable")

    monkeypatch.setattr(inspect, "signature", fail)
    assert er.group_ids_protocol() == "unsupported"


@pytest.mark.parametrize("field", ["effective_group", "suffix_missing", "canonical_id"])
@pytest.mark.parametrize("protocol", ["suffixed", "separate"])
def test_s3_worker_claim_contradicting_scheduler_is_refused(er, tmp_path, field, protocol):
    canonical = "t.py::test_x"
    raw = canonical if protocol == "separate" else canonical + "@g1"
    folder = _synthetic(tmp_path, protocol, raw, "g1", canonical + "@g1", expected=canonical, effective="g1")
    path = next(folder.glob("journal-worker-*.jsonl"))
    rows = _read(path)
    record = next(row for row in rows if row["kind"] == "item-start")
    record[field] = {"effective_group": "other", "suffix_missing": True, "canonical_id": "wrong"}[field]
    _write(path, rows)
    summary = er.reduce_journals(folder, [canonical])
    assert "item-identity-mismatch" in kinds(summary["problems"]), summary["problems"]


@pytest.mark.parametrize("has_reference", [False, True])
@pytest.mark.parametrize("generation", ["legacy", "separate"])
def test_e1_serial_collision_generation_compatibility(er, tmp_path, generation, has_reference):
    raw, group = "t.py::test_x[a@g1]", "g1]"
    folder = tmp_path / "serial"
    folder.mkdir()
    path = write_journal(folder, "serial", 11, starts=((raw, group),), loadgroup=False)
    if generation != "legacy":
        rows = _read(path)
        rows[0]["group_ids"] = generation
        for row in rows:
            if row["kind"] == "collection-manifest" and row["source"] == "session":
                row["identities"][0].update(canonical_id=raw, effective_group=None)
            if row["kind"] in {"item-start", "phase"}:
                row.update(canonical_id=raw, effective_group=None)
                if row["kind"] == "item-start":
                    row["suffix_missing"] = True
        _write(path, rows)
    summary = er.reduce_journals(folder, [raw] if has_reference else None)
    if generation == "legacy" and has_reference:
        assert "collection-mismatch" in kinds(summary["problems"])
    else:
        assert summary["accepted"], summary["problems"]
        key = raw[: -len(group) - 1] if generation == "legacy" else raw
        assert key in summary["items"]


@pytest.mark.parametrize(
    "raw, group, effective, problem",
    [
        pytest.param("t.py::test_x[a@g1]", "g1]", None, "group-name-unsafe", id="unsafe-s4"),
        pytest.param("t.py::test_x", "t.py::test_x", "t.py::test_x", "suffix-missing", id="scope-coincidence"),
    ],
)
def test_unchanged_scheduler_id_is_not_proof(er, tmp_path, raw, group, effective, problem):
    folder = _synthetic(tmp_path, "separate", raw, group, raw, expected=raw, effective=effective)
    summary = er.reduce_journals(folder, [raw])
    assert problem in kinds(summary["problems"]), summary["problems"]


@pytest.mark.parametrize("suffix, accepted", [("g1", True), ("g2", False)])
def test_s5_only_the_schedulers_matching_group_is_effective(er, tmp_path, suffix, accepted):
    raw = "t.py::t[x@g1]"
    folder = _synthetic(
        tmp_path, "separate", raw, "g1", raw + "@" + suffix, expected=raw, effective="g1" if accepted else None
    )
    summary = er.reduce_journals(folder, [raw])
    if accepted:
        assert summary["accepted"], summary["problems"]
    else:
        assert "suffix-missing" in kinds(summary["problems"]), summary["problems"]


@pytest.mark.parametrize("protocol", ["suffixed", "separate"])
@pytest.mark.parametrize("group", ["g1", ""])
def test_d1_double_suffix_requires_serial_reference(er, tmp_path, group, protocol):
    canonical = "t.py::test_x@" + group
    raw = canonical if protocol == "separate" else canonical + "@" + group
    scheduler_id = canonical + "@" + group
    folder = _synthetic(tmp_path, protocol, raw, group, scheduler_id, expected=canonical, effective=group)
    with_reference = er.reduce_journals(folder, ["t.py::test_x"])
    without_reference = er.reduce_journals(folder)
    assert "suffix-doubled" in kinds(with_reference["problems"]), with_reference["problems"]
    assert "suffix-ambiguous" in kinds(without_reference["problems"]), without_reference["problems"]


@pytest.mark.parametrize("protocol", ["suffixed", "separate"])
def test_s6_empty_group_is_not_null(er, tmp_path, protocol):
    canonical = "t.py::test_x"
    raw = canonical if protocol == "separate" else canonical + "@"
    folder = _synthetic(tmp_path, protocol, raw, "", canonical + "@", expected=canonical, effective="")
    summary = er.reduce_journals(folder, [canonical])
    assert summary["accepted"], summary["problems"]
    assert summary["groups"] == {"": ["gw0"]}


@pytest.mark.parametrize("generation", ["legacy", "suffixed", "separate", "null"])
def test_k1_serial_group_without_collision_is_accepted(er, tmp_path, generation):
    folder = tmp_path / "serial"
    folder.mkdir()
    raw = "t.py::test_x"
    path = write_journal(folder, "serial", 11, starts=((raw, "g1"),), loadgroup=False)
    if generation != "legacy":
        rows = _read(path)
        rows[0]["group_ids"] = None if generation == "null" else generation
        _write(path, rows)
    summary = er.reduce_journals(folder, [raw])
    assert summary["accepted"], summary["problems"]


def test_k2_non_loadgroup_xdist_needs_no_scheduler_manifest(project, er, tmp_path):
    project.makepyfile(test_mod=GROUPED)
    expected = collected_ids(project)
    folder = tmp_path / "records"
    project.runpytest_subprocess(
        "-p", "xdist.plugin", "-n", "2", "--dist", "load", f"--experiment-record={folder}", timeout=180
    ).assert_outcomes(passed=3)
    summary = er.reduce_journals(folder, expected)
    assert summary["accepted"], summary["problems"]


@pytest.mark.parametrize("group", ["g1", ""])
def test_d2_real_id_ending_in_group_uses_serial_reference(er, tmp_path, group):
    raw = "t.py::test_x@" + group
    folder = _synthetic(tmp_path, "separate", raw, group, raw + "@" + group, expected=raw, effective=group)
    with_reference = er.reduce_journals(folder, [raw])
    without_reference = er.reduce_journals(folder)
    assert with_reference["accepted"], with_reference["problems"]
    assert "suffix-ambiguous" in kinds(without_reference["problems"]), without_reference["problems"]


@pytest.mark.parametrize("group", ["g1]", "g@1", "a]b"])
@pytest.mark.parametrize("protocol", ["suffixed", "separate"])
def test_d2a_unsafe_group_is_refused(er, tmp_path, protocol, group):
    canonical = "t.py::test_x[a@g1]"
    raw = canonical if protocol == "separate" else canonical + "@" + group
    folder = _synthetic(tmp_path, protocol, raw, group, canonical + "@" + group, expected=canonical, effective=group)
    summary = er.reduce_journals(folder, [canonical])
    assert "group-name-unsafe" in kinds(summary["problems"]), summary["problems"]
    assert group not in summary["groups"]


@pytest.mark.parametrize("canonical", ["t.py::t[a@g1]", "a@b/t.py::t", "c.py::item@g1"])
@pytest.mark.parametrize("protocol", ["suffixed", "separate"])
def test_d2b_safe_group_with_at_elsewhere_is_accepted(er, tmp_path, protocol, canonical):
    raw = canonical if protocol == "separate" else canonical + "@g1"
    folder = _synthetic(tmp_path, protocol, raw, "g1", canonical + "@g1", expected=canonical, effective="g1")
    summary = er.reduce_journals(folder, [canonical])
    assert summary["accepted"], summary["problems"]
    assert summary["groups"] == {"g1": ["gw0"]}


@pytest.mark.parametrize(
    "sid",
    [
        "t.py::t@g1",
        "t.py::t[a@g1]@g1",
        "t.py::t[a@g1]@g1]",
        "t@g@1",
        "t@a]b",
        "t[x]@",
        "c.py::item@g1@g1",
        "a@b/t.py::t@g1",
        "t@a_b",
    ],
)
def test_x1_scope_matches_xdist(er, sid):
    from xdist.scheduler.loadgroup import LoadGroupScheduling

    assert er.xdist_scope(sid) == LoadGroupScheduling._split_scope(None, sid)


@pytest.mark.parametrize("changed_role", ["worker", "controller"])
def test_x2_loadgroup_flags_must_agree(er, tmp_path, changed_role):
    folder = _copy_legacy(tmp_path, "suffixed")
    path = next(folder.glob(f"journal-{changed_role}-*.jsonl"))
    rows = _read(path)
    if changed_role == "worker":
        rows[0]["loadgroup"] = False
    else:
        rows[0]["dist"] = "load"
    _write(path, rows)
    summary = er.reduce_journals(folder)
    assert "group-ids-mismatch" in kinds(summary["problems"]), summary["problems"]


def test_x2_real_controller_dist_and_workers_loadgroup(project, er, tmp_path):
    project.makepyfile(test_mod=GROUPED)
    folder = tmp_path / "records"
    run_parallel(project, folder).assert_outcomes(passed=3)
    journals = read_journals(folder)
    controller = next(rows for rows in journals.values() if rows[0]["role"] == "controller")
    workers = [rows for rows in journals.values() if rows[0]["role"] == "worker"]
    assert controller[0]["dist"] == "loadgroup"
    assert workers and all(rows[0]["loadgroup"] is True for rows in workers)
    assert any(row.get("source") == "scheduler" for row in controller)


@pytest.mark.parametrize("change", ["missing", "length", "other_worker", "unrelated_id", "duplicate"])
def test_s2_scheduler_manifest_defects_are_refused(er, tmp_path, change):
    raw = "t.py::test_x"
    folder = _synthetic(tmp_path, "separate", raw, "g1", raw + "@g1", expected=raw, effective="g1")
    path = next(folder.glob("journal-controller-*.jsonl"))
    rows = _read(path)
    index = next(i for i, row in enumerate(rows) if row.get("source") == "scheduler")
    if change == "missing":
        rows.pop(index)
    elif change == "length":
        rows[index].update(raw_ids=[], count=0)
    elif change == "other_worker":
        rows[index]["source_worker"] = "gw99"
    elif change == "unrelated_id":
        rows[index]["raw_ids"] = ["other.py::test_y@g1"]
    else:
        other = dict(rows[index])
        other["raw_ids"] = ["t.py::test_x@g2"]
        rows.insert(index + 1, other)
    _resequenced_write(path, rows)
    summary = er.reduce_journals(folder, [raw])
    expected = "scheduler-manifest-missing" if change == "missing" else "manifest-disagreement"
    assert expected in kinds(summary["problems"]), summary["problems"]


def test_k3b_legacy_plain_grouped_ids_are_refused(er, tmp_path):
    folder = tmp_path / "legacy"
    folder.mkdir()
    raw = "t.py::test_x"
    node = ("collection-manifest", {"source": "node", "source_worker": "gw0", "count": 1, "raw_ids": [raw]})
    write_journal(folder, "controller", 11, extra=(node,))
    write_journal(folder, "worker", 12, worker="gw0", starts=((raw, "g1"),))
    summary = er.reduce_journals(folder, [raw])
    assert "suffix-missing" in kinds(summary["problems"])


def test_s6_legacy_empty_group_is_a_group(er, tmp_path):
    folder = tmp_path / "legacy"
    folder.mkdir()
    raw = "t.py::test_x@"
    node = ("collection-manifest", {"source": "node", "source_worker": "gw0", "count": 1, "raw_ids": [raw]})
    write_journal(folder, "controller", 11, extra=(node,))
    write_journal(folder, "worker", 12, worker="gw0", starts=((raw, ""),))
    summary = er.reduce_journals(folder, ["t.py::test_x"])
    assert summary["accepted"], summary["problems"]
    assert summary["groups"] == {"": ["gw0"]}


def test_d2a_real_unsafe_group_is_refused(project, er, tmp_path):
    project.makepyfile(
        test_mod="""
import pytest
@pytest.mark.xdist_group("g1]")
@pytest.mark.parametrize("v", ["a@g1", "b"])
def test_x(v):
    assert v
"""
    )
    expected = collected_ids(project)
    folder = tmp_path / "records"
    run_parallel(project, folder).assert_outcomes(passed=2)
    summary = er.reduce_journals(folder, expected)
    assert "group-name-unsafe" in kinds(summary["problems"]), summary["problems"]
    assert "g1]" not in summary["groups"]


def test_d2b_real_safe_group_with_parameter_at_sign(project, er, tmp_path):
    project.makepyfile(
        test_mod="""
import pytest
@pytest.mark.xdist_group("g1")
@pytest.mark.parametrize("v", ["a@g1", "b"])
def test_x(v):
    assert v
"""
    )
    expected = collected_ids(project)
    folder = tmp_path / "records"
    run_parallel(project, folder).assert_outcomes(passed=2)
    starts = [row for _, row in records(folder, "item-start")]
    assert len({row["worker"] for row in starts}) == 1
    summary = er.reduce_journals(folder, expected)
    assert summary["accepted"], summary["problems"]


def test_d1_real_double_suffix_is_refused(project, er, tmp_path):
    project.makeconftest(
        CONFTEST
        + """
@pytest.hookimpl(tryfirst=True)
def pytest_collection_finish(session):
    if getattr(session.config.option, "loadgroup", False):
        for item in session.items:
            base = getattr(item, "_nodeid", item.nodeid)
            grouped = base + "@g1"
            item._nodeid = grouped
            if hasattr(item, "_id"):
                item._id = type(item.id).parse(grouped)
"""
    )
    project.makepyfile(test_mod=GROUPED)
    expected = collected_ids(project)
    folder = tmp_path / "records"
    run_parallel(project, folder).assert_outcomes(passed=3)
    summary = er.reduce_journals(folder, expected)
    assert "suffix-doubled" in kinds(summary["problems"]), summary["problems"]


@pytest.mark.parametrize("group", ["", "g1", "a_b"])
def test_s9_marker_name_matches_xdist(er, request, group):
    from xdist.remote import WorkerInteractor

    if not hasattr(WorkerInteractor, "_group_name"):
        pytest.skip("xdist has no separate group-name helper")
    request.node.add_marker(pytest.mark.xdist_group(group))
    assert er._requested_group(request.node) == WorkerInteractor._group_name(request.node)


def test_p_old_canonical_suffix_rule(er):
    assert er.canonical_id("t.py::t[x@g]@g", "g") == "t.py::t[x@g]"
    assert er.canonical_id("t.py::t[v]@other", "g") == "t.py::t[v]@other"


@pytest.mark.parametrize("late", [True, False])
def test_l1_l2_group_marker_order(project, er, tmp_path, late):
    if late:
        hook = """
@pytest.hookimpl(hookwrapper=True)
def pytest_collection_finish(session):
    yield
    for item in session.items:
        item.add_marker(pytest.mark.xdist_group("g1"))
"""
        # Keep the gate repair in a separate plugin so it is not overwritten by this hook.
        project.makepyfile(
            repair="""
import pytest
@pytest.hookimpl(tryfirst=True)
def pytest_collection_finish(session):
    if getattr(session.config.option, "loadgroup", False):
        for item in session.items:
            grouped = getattr(item, "_nodeid", item.nodeid)
            if hasattr(item, "_id") and grouped != item.nodeid:
                item._id = type(item.id).parse(grouped)
"""
        )
        project.makeconftest(CONFTEST + '\npytest_plugins = ["repair"]\n' + hook)
    else:
        project.makeconftest(
            CONFTEST
            + """
def pytest_collection_modifyitems(items):
    for item in items:
        item.add_marker(pytest.mark.xdist_group("g1"))
"""
        )
    project.makepyfile(test_mod="def test_a(): pass\ndef test_b(): pass\n")
    expected = collected_ids(project)
    folder = tmp_path / "records"
    run_parallel(project, folder).assert_outcomes(passed=2)
    summary = er.reduce_journals(folder, expected)
    from xdist.scheduler import LoadGroupScheduling

    separate = "group_names" in inspect.signature(LoadGroupScheduling.add_node_collection).parameters
    if late or not separate:
        assert "suffix-missing" in kinds(summary["problems"]), summary["problems"]
    else:
        assert summary["accepted"], summary["problems"]
    if late:
        workers = [rows for rows in read_journals(folder).values() if rows[0]["role"] == "worker"]
        for rows in workers:
            manifest = next(row for row in rows if row.get("source") == "session")
            assert all(identity["requested_group"] is None for identity in manifest["identities"])
            assert all(row["requested_group"] == "g1" for row in rows if row["kind"] == "item-start")


def test_c1_crash_id_joins_scheduler_manifest(project, er, tmp_path):
    project.makepyfile(test_mod=KILLED_GROUP)
    expected = collected_ids(project)
    folder = tmp_path / "records"
    run_parallel(project, folder, "--max-worker-restart=0")
    summary = er.reduce_journals(folder, expected)
    crashes = [row for _, row in records(folder, "phase") if row["when"] == "???"]
    assert len(crashes) == 1 and crashes[0]["nodeid"] == expected[1] + "@g1"
    assert "crash-report-unknown-item" not in kinds(summary["problems"]), summary["problems"]
    assert "crash-unrecorded" not in kinds(summary["problems"]), summary["problems"]
    assert summary["first_failure"]["resolved"]["canonical_id"] == expected[1]
    assert any(row.get("source") == "scheduler" for _, row in records(folder, "collection-manifest"))


def test_c2_crash_id_not_in_scheduler_manifest_is_unknown(er, tmp_path):
    raw = "t.py::test_x"
    folder = _synthetic(tmp_path, "separate", raw, "g1", raw + "@g1", expected=raw, effective="g1")
    path = next(folder.glob("journal-controller-*.jsonl"))
    rows = _read(path)
    kind, fields = _crash_report("ghost.py::test_x@g1")
    new = {**rows[0], **fields, "kind": kind}
    rows.insert(-1, new)
    _resequenced_write(path, rows)
    summary = er.reduce_journals(folder, [raw])
    assert "crash-report-unknown-item" in kinds(summary["problems"]), summary["problems"]


def test_x2_controller_dist_requires_scheduler_manifest(er, tmp_path):
    folder = _copy_legacy(tmp_path, "suffixed")
    controllers = read_journals(folder)
    controller = next(rows for rows in controllers.values() if rows[0]["role"] == "controller")
    assert controller[0]["dist"] == "loadgroup" and controller[0]["loadgroup"] is False
    summary = er.reduce_journals(folder)
    assert "scheduler-manifest-missing" in kinds(summary["problems"]), summary["problems"]


def test_f1_missing_scheduler_class_is_unsupported(er, monkeypatch):
    import xdist.scheduler

    monkeypatch.delattr(xdist.scheduler, "LoadGroupScheduling")
    assert er.group_ids_protocol() == "unsupported"


def test_f1_missing_scheduler_method_is_unsupported(er, monkeypatch):
    import xdist.scheduler

    class MissingMethod:
        pass

    monkeypatch.setattr(xdist.scheduler, "LoadGroupScheduling", MissingMethod)
    assert er.group_ids_protocol() == "unsupported"


@pytest.mark.parametrize("blocked, expected", [("xdist", None), ("xdist.scheduler", "unsupported")])
def test_f1_import_failures_are_classified(er, monkeypatch, blocked, expected):
    import builtins

    real_import = builtins.__import__

    def controlled_import(name, *args, **kwargs):
        if name == blocked:
            raise ImportError("injected import failure")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", controlled_import)
    assert er.group_ids_protocol() == expected


@pytest.mark.parametrize("shape", ["none", "missing", "not_mapping", "bad_key", "bad_gateway_id", "bad_value"])
def test_s2w_scheduler_writer_cannot_use_malformed_scheduler(er, tmp_path, pytestconfig, monkeypatch, shape):
    from types import SimpleNamespace

    folder = tmp_path / "writer"
    folder.mkdir()
    monkeypatch.setattr(pytestconfig.option, "dist", "loadgroup", raising=False)
    monkeypatch.setattr(er, "group_ids_protocol", lambda: "suffixed")
    node = SimpleNamespace(gateway=SimpleNamespace(id="gw0"))

    # A hashable fake worker, as used by xdist's scheduler map.
    class Worker:
        gateway = SimpleNamespace(id="gw0")

    class InvalidWorker:
        gateway = SimpleNamespace(id=42)

    fake_worker = Worker()
    value = {
        "none": None,
        "missing": SimpleNamespace(),
        "not_mapping": SimpleNamespace(registered_collections=[]),
        "bad_key": SimpleNamespace(registered_collections={object(): ["t.py::test_x@g1"]}),
        "bad_gateway_id": SimpleNamespace(registered_collections={InvalidWorker(): ["t.py::test_x@g1"]}),
        "bad_value": SimpleNamespace(registered_collections={fake_worker: [42]}),
    }[shape]
    recorder = er.Recorder(pytestconfig, folder, "controller", None, None, None, distributed=True)
    recorder.start()
    wrapper = recorder.pytest_xdist_make_scheduler(pytestconfig, None)
    next(wrapper)
    try:
        wrapper.send(value)
    except StopIteration:
        pass
    recorder.pytest_xdist_node_collection_finished(node, ["t.py::test_x@g1"])
    recorder.pytest_sessionfinish(SimpleNamespace(exitstatus=0), 0)
    recorder.close()
    rows = next(iter(read_journals(folder).values()))
    assert not any(row.get("source") == "scheduler" for row in rows)
    assert not any(row["kind"] == "recorder-error" for row in rows)
    path = write_journal(folder, "worker", 12, worker="gw0", starts=(("t.py::test_x@g1", "g1"),))
    worker_rows = _read(path)
    worker_rows[0].update(group_ids="suffixed", dist="no")
    _write(path, worker_rows)
    summary = er.reduce_journals(folder, ["t.py::test_x"])
    assert "scheduler-manifest-missing" in kinds(summary["problems"]), summary["problems"]


@pytest.mark.parametrize("canonical", ["t.py::t[a@g1]", "a@b/t.py::t", "c.py::item@g1"])
def test_d2b_legacy_suffixed_id_is_a_positive_control(er, tmp_path, canonical):
    folder = tmp_path / "legacy"
    folder.mkdir()
    raw = canonical + "@g1"
    node = ("collection-manifest", {"source": "node", "source_worker": "gw0", "count": 1, "raw_ids": [raw]})
    write_journal(folder, "controller", 11, extra=(node,))
    write_journal(folder, "worker", 12, worker="gw0", starts=((raw, "g1"),))
    summary = er.reduce_journals(folder, [canonical])
    assert summary["accepted"], summary["problems"]
    assert summary["groups"] == {"g1": ["gw0"]}


def test_s2_scheduler_manifest_missing_for_one_of_two_workers(er, tmp_path):
    folder = _copy_legacy(tmp_path, "suffixed")
    controller = next(folder.glob("journal-controller-*.jsonl"))
    rows = _read(controller)
    node = next(row for row in rows if row.get("source") == "node")
    scheduler = {**node, "source": "scheduler"}
    rows.insert(-1, scheduler)
    _resequenced_write(controller, rows)
    summary = er.reduce_journals(folder)
    assert "scheduler-manifest-missing" in kinds(summary["problems"]), summary["problems"]


@pytest.mark.parametrize(
    "marks",
    [
        [((), {})],
        [((), {"name": "keyword"})],
        [(("z",), {}), (("a",), {}), (("z",), {})],
        [(("",), {})],
        [],
    ],
)
def test_s9_marker_arguments_defaults_and_sorted_names_match_xdist(er, marks):
    from types import SimpleNamespace

    from xdist.remote import WorkerInteractor

    if not hasattr(WorkerInteractor, "_group_name"):
        pytest.skip("xdist has no separate group-name helper")
    item = SimpleNamespace(iter_markers=lambda _: (SimpleNamespace(args=args, kwargs=kwargs) for args, kwargs in marks))
    assert er._requested_group(item) == WorkerInteractor._group_name(item)


# --- fix round 1 (review of 46bdec84): two different manifests for one worker are refused, whatever they hold ---


def _two_manifests(tmp_path, generation, ids, source):
    """A controller with two different `source` manifests for gw0, the conflicting one first, and a worker gw0 whose
    own collection is `ids` (an empty collection must not hide the conflict)."""
    folder = tmp_path / "two"
    folder.mkdir()

    def manifest(kind, raw_ids):
        return (
            "collection-manifest",
            {"source": kind, "source_worker": "gw0", "count": len(raw_ids), "raw_ids": raw_ids},
        )

    other = ["other.py::test_x@g"]
    extra = [manifest("node", other if source == "node" else ids)]
    extra += [manifest("node", ids)] if source == "node" else []
    if generation != "legacy":
        extra += [manifest("scheduler", other)] if source == "scheduler" else []
        extra += [manifest("scheduler", ids)]
    write_journal(folder, "controller", 11, extra=extra)
    write_journal(folder, "worker", 12, worker="gw0", starts=tuple((raw, None) for raw in ids))
    if generation != "legacy":
        for path in folder.glob("journal-*.jsonl"):
            rows = _read(path)
            controller = rows[0]["role"] == "controller"
            rows[0].update(group_ids=generation, dist="loadgroup" if controller else "no", loadgroup=not controller)
            _write(path, rows)
    return folder


@pytest.mark.parametrize("ids", [[], ["t.py::test_x"]], ids=["empty", "one-item"])
@pytest.mark.parametrize("generation", ["suffixed", "separate"])
def test_two_different_scheduler_manifests_for_one_worker_are_refused(er, tmp_path, generation, ids):
    summary = er.reduce_journals(_two_manifests(tmp_path, generation, ids, "scheduler"), ids)
    assert "manifest-disagreement" in kinds(summary["problems"]), summary["problems"]
    assert not summary["accepted"]


@pytest.mark.parametrize("ids", [[], ["t.py::test_x"]], ids=["empty", "one-item"])
@pytest.mark.parametrize("generation", ["legacy", "separate"])
def test_two_different_node_manifests_for_one_worker_are_refused(er, tmp_path, generation, ids):
    summary = er.reduce_journals(_two_manifests(tmp_path, generation, ids, "node"), ids)
    assert "manifest-disagreement" in kinds(summary["problems"]), summary["problems"]
    assert not summary["accepted"]


@pytest.mark.parametrize("ids", [[], ["t.py::test_x"]], ids=["empty", "one-item"])
@pytest.mark.parametrize("generation", ["legacy", "suffixed", "separate"])
def test_one_manifest_of_each_kind_is_accepted(er, tmp_path, generation, ids):
    """The control: the same journals with no conflicting manifest are accepted."""
    folder = _two_manifests(tmp_path, generation, ids, "none")
    summary = er.reduce_journals(folder, ids)
    assert summary["accepted"], summary["problems"]
