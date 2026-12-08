"""Block 3: label isolation, explicit async evidence, bounded exports, ranking."""

import json
from datetime import datetime
from pathlib import Path

import pytest

from serverless_rca.dataset import build_case, export_case, load_feature, validate_case
from serverless_rca.faults import FaultConfig, FaultScenario
from serverless_rca.graph import build_graph
from serverless_rca.rca import rank_components, save_prediction
from serverless_rca.storage import StorageLimitError
from serverless_rca.workload import run_workload


def _case(database: Path, *, fault: FaultConfig | None = None):
    summary = run_workload(count=1, concurrency=1, seed=17, fault=fault)
    experiment_id = json.loads(summary.read_text(encoding="utf-8"))["experiment_id"]
    return experiment_id, build_case(
        experiment_id, database_path=database, log_path=database.parent / "application.log"
    )


def test_feature_label_separation_and_no_overwrite(local_database: Path, tmp_path: Path):
    experiment_id, (feature, label) = _case(
        local_database, fault=FaultConfig(scenario=FaultScenario.IAM_DENIAL, seed=17)
    )
    assert label["fault_scenario"] == "iam-denial"
    assert label["fault_target"] == "worker.order:process"
    assert label["label_schema_version"] == "ground-truth-2"
    assert label["seed"] == 17
    assert label["injection_timing_available"] is True
    assert len(label["injection_intervals"]) == 1
    interval = label["injection_intervals"][0]
    assert datetime.fromisoformat(interval["started_at"]) <= datetime.fromisoformat(
        interval["completed_at"]
    )
    assert "fault_target" not in json.dumps(feature)
    assert "fault_scenario" not in json.dumps(feature)
    assert "fault_config" not in json.dumps(feature)
    assert "mode" not in json.dumps(feature)
    paths = export_case(
        experiment_id,
        database_path=local_database,
        log_path=local_database.parent / "application.log",
        output_dir=tmp_path / "exports",
    )
    assert load_feature(paths[0]) == feature
    assert json.loads(paths[1].read_text())["fault_target"] == label["fault_target"]
    with pytest.raises(ValueError, match="invalid case schema"):
        load_feature(paths[1])
    assert "fault_target" not in paths[2].read_text()
    with pytest.raises(FileExistsError):
        export_case(
            experiment_id,
            database_path=local_database,
            log_path=local_database.parent / "application.log",
            output_dir=tmp_path / "exports",
        )


def test_graph_requires_explicit_handoff(local_database: Path):
    _, (feature, _) = _case(local_database)
    graph = build_graph(feature)
    kinds = {edge["kind"] for edge in graph["edges"]}
    assert {"enqueue", "consume", "publish", "deliver"} <= kinds
    span_nodes = [node for node in graph["nodes"] if node["kind"] == "span"]
    assert span_nodes and all(node["trace_id"] and node["timestamp"] for node in span_nodes)
    assert all(
        edge["evidence"].get("message_id")
        for edge in graph["edges"]
        if edge["kind"] in {"enqueue", "consume"}
    )
    assert all(
        edge["evidence"].get("event_id")
        for edge in graph["edges"]
        if edge["kind"] in {"publish", "deliver"}
    )
    feature["handoffs"] = []
    assert not {"enqueue", "consume", "publish", "deliver"} & {
        edge["kind"] for edge in build_graph(feature)["edges"]
    }


def test_ranker_is_deterministic_and_blind(local_database: Path, tmp_path: Path):
    experiment_id, (feature, _) = _case(
        local_database, fault=FaultConfig(scenario=FaultScenario.POISON_MESSAGE, seed=17)
    )
    first = rank_components(feature)
    assert first == rank_components(feature)
    assert first["ranking"][0]["component"] == "command-validator"
    assert first["ranking"][0]["evidence"]
    feature["fault_target"] = "order-worker"
    with pytest.raises(ValueError, match="invalid case schema"):
        rank_components(feature)
    paths = export_case(
        experiment_id,
        database_path=local_database,
        log_path=local_database.parent / "application.log",
        output_dir=tmp_path / "exports",
    )
    prediction_path = save_prediction(paths[0], output_dir=tmp_path / "exports")
    prediction = json.loads(prediction_path.read_text())
    assert prediction["case_id"] == experiment_id
    assert "fault_target" not in prediction_path.read_text()
    with pytest.raises(FileExistsError):
        save_prediction(paths[0], output_dir=tmp_path / "exports")


def test_healthy_abstention_and_recursive_label_rejection(local_database: Path):
    _, (feature, label) = _case(local_database)
    assert label["fault_scenario"] is None
    assert label["injection_intervals"] == []
    assert rank_components(feature)["status"] == "no-observed-incident"
    feature["handoffs"][0]["fault_scenario"] = "hidden"
    with pytest.raises(ValueError, match="hidden injector label"):
        validate_case(feature)
    del feature["handoffs"][0]["fault_scenario"]
    feature["handoffs"][0]["kind"] = "outbox-event"
    with pytest.raises(ValueError, match="invalid handoff record"):
        validate_case(feature)


def test_case_validation_rejects_broken_joins_and_time(local_database: Path):
    _, (feature, _) = _case(local_database)
    feature["work_messages"][0]["order_id"] = "ord-unknown"
    with pytest.raises(ValueError, match="unknown order"):
        validate_case(feature)
    feature["work_messages"][0]["order_id"] = feature["orders"][0]["order_id"]
    second_order = dict(feature["orders"][0])
    second_order["order_id"] = "ord-other"
    feature["orders"].append(second_order)
    feature["handoffs"][0]["order_id"] = "ord-other"
    with pytest.raises(ValueError, match="association is inconsistent"):
        validate_case(feature)
    feature["handoffs"][0]["order_id"] = feature["orders"][0]["order_id"]
    feature["logs"][0]["timestamp"] = "not-a-timestamp"
    with pytest.raises(ValueError, match="invalid log timestamp"):
        validate_case(feature)


@pytest.mark.parametrize(
    ("scenario", "expected_component"),
    [
        (FaultScenario.THROTTLING, "worker-admission"),
        (FaultScenario.TIMEOUT, "downstream-call"),
        (FaultScenario.COLD_START_STORM, "worker-initialization"),
        (FaultScenario.DOWNSTREAM_5XX, "payment-dependency"),
        (FaultScenario.IAM_DENIAL, "permission-policy"),
        (FaultScenario.POISON_MESSAGE, "command-validator"),
    ],
)
def test_six_faults_rank_observed_stage(
    local_database: Path, scenario: FaultScenario, expected_component: str
):
    _, (feature, label) = _case(local_database, fault=FaultConfig(scenario=scenario, seed=17))
    assert label["root_component"] == expected_component
    assert label["injection_timing_available"] is True
    assert len(label["injection_intervals"]) == 1
    assert rank_components(feature)["ranking"][0]["component"] == expected_component
    assert label["fault_target"] not in json.dumps(feature)


def test_preflight_rejects_export_before_writing(
    local_database: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    experiment_id, _ = _case(local_database)
    from serverless_rca import dataset

    def reject(**_):
        raise StorageLimitError("projected output exceeds cap")

    monkeypatch.setattr(dataset, "preflight_run", reject)
    target = tmp_path / "export-rejected"
    with pytest.raises(StorageLimitError):
        export_case(
            experiment_id,
            database_path=local_database,
            log_path=local_database.parent / "application.log",
            output_dir=target,
        )
    assert not target.exists()


def test_missing_logs_are_disclosed(local_database: Path, tmp_path: Path):
    experiment_id, _ = _case(local_database)
    feature, _ = build_case(
        experiment_id, database_path=local_database, log_path=tmp_path / "missing.log"
    )
    assert feature["logs"] == []
    assert feature["evidence_gaps"]
    assert build_graph(feature)["edges"] == []
