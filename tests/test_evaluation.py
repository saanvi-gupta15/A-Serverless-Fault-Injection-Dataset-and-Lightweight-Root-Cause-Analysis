"""Block 4 metric arithmetic, matched baselines, and prediction sealing."""

import hashlib
import json
from pathlib import Path

import pytest

from serverless_rca.baselines import BASELINE_METHODS, rank_baseline
from serverless_rca.dataset import OBSERVED_COMPONENTS, export_case, load_feature
from serverless_rca.evaluation import METHODS, run_evaluation, score_predictions
from serverless_rca.faults import FaultConfig, FaultScenario
from serverless_rca.rca import identify_fault, rank_components
from serverless_rca.storage import StorageLimitError
from serverless_rca.workload import run_workload


def _record(case_id: str, root: str, rank: int, scenario: str | None):
    candidates = sorted(OBSERVED_COMPONENTS)
    candidates.remove(root)
    candidates.insert(rank - 1, root)
    return (
        {
            "case_id": case_id,
            "rankings": {method: candidates for method in METHODS},
            "status": "ranked" if scenario else "no-observed-incident",
            "fault_identification": scenario,
        },
        {
            "schema_version": "case-1",
            "case_id": case_id,
            "root_component": root if scenario else None,
            "fault_scenario": scenario,
        },
    )


def test_metric_arithmetic_and_per_fault_reporting():
    pairs = [
        _record("a", "worker-admission", 1, "throttling"),
        _record("b", "downstream-call", 2, "timeout"),
        _record("c", "api-handler", 1, None),
    ]
    report = score_predictions(
        [prediction for prediction, _ in pairs],
        [label for _, label in pairs],
    )
    assert report["methods"]["proposed"]["top1"] == 0.5
    assert report["methods"]["proposed"]["top3"] == 1.0
    assert report["methods"]["proposed"]["mrr"] == 0.75
    assert report["per_fault"]["throttling"]["cases"] == 1
    assert report["per_fault"]["timeout"]["methods"]["proposed"]["top1"] == 0
    assert report["per_fault"]["poison-message"]["cases"] == 0
    assert report["identification"]["fault_class_accuracy"] == 1
    assert report["identification"]["healthy_specificity"] == 1


def test_baselines_share_candidate_set_and_are_deterministic(local_database: Path):
    summary = run_workload(
        count=1,
        concurrency=1,
        seed=19,
        fault=FaultConfig(scenario=FaultScenario.POISON_MESSAGE, seed=19),
    )
    case_id = json.loads(summary.read_text())["experiment_id"]
    paths = export_case(
        case_id,
        database_path=local_database,
        log_path=local_database.parent / "application.log",
        output_dir=local_database.parent / "exports",
    )
    feature = load_feature(paths[0])
    assert identify_fault(feature) == "poison-message"
    assert rank_components(feature, graph_support=False)["ranking"]
    for method in BASELINE_METHODS:
        ranking = rank_baseline(feature, method)
        assert ranking == rank_baseline(feature, method)
        assert len(ranking) == len(OBSERVED_COMPONENTS)
        assert set(ranking) == OBSERVED_COMPONENTS


def test_indirect_queue_wait_does_not_override_cold_initialization(local_database: Path):
    summary = run_workload(
        count=2,
        concurrency=1,
        seed=31,
        fault=FaultConfig(scenario=FaultScenario.COLD_START_STORM, seed=31),
    )
    case_id = json.loads(summary.read_text())["experiment_id"]
    paths = export_case(
        case_id,
        database_path=local_database,
        log_path=local_database.parent / "application.log",
        output_dir=local_database.parent / "exports",
    )
    feature = load_feature(paths[0])
    for metric in feature["metrics"]:
        if metric["component"] == "work-queue" and metric["metric_name"] == "queue_wait_ms_sum":
            metric["value"] = 100_000.0
    assert rank_components(feature)["ranking"][0]["component"] == "worker-initialization"


def test_evaluation_seals_predictions_before_opening_labels(
    local_database: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    output_dir = tmp_path / "cases"
    case_ids = []
    for scenario in (None, FaultScenario.IAM_DENIAL):
        fault = FaultConfig(scenario=scenario, seed=23) if scenario else None
        summary = run_workload(count=1, concurrency=1, seed=23, fault=fault)
        case_id = json.loads(summary.read_text())["experiment_id"]
        export_case(
            case_id,
            database_path=local_database,
            log_path=local_database.parent / "application.log",
            output_dir=output_dir,
        )
        case_ids.append(case_id)
    from serverless_rca import evaluation

    original_load = evaluation._load_label

    def require_sealed_prediction(path: Path, case_id: str):
        assert len(list(output_dir.glob("*.predictions.jsonl"))) == 1
        return original_load(path, case_id)

    monkeypatch.setattr(evaluation, "_load_label", require_sealed_prediction)
    predictions_path, report_path, csv_path, chart_path = run_evaluation(
        case_ids, output_dir=output_dir
    )
    prediction_bytes = predictions_path.read_bytes()
    report = json.loads(report_path.read_text())
    assert report["prediction_sha256"] == hashlib.sha256(prediction_bytes).hexdigest()
    assert "fault_target" not in prediction_bytes.decode()
    assert report["case_count"] == 2
    assert csv_path.read_text().startswith("fault,method,cases,top1,top3,mrr")
    assert chart_path.read_text().startswith("<svg")
    with pytest.raises(ValueError, match="distinct"):
        run_evaluation([case_ids[0], case_ids[0]], output_dir=output_dir)


def test_evaluation_preflight_rejects_before_output(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    from serverless_rca import evaluation

    def reject(**_):
        raise StorageLimitError("projected evaluation exceeds storage limit")

    monkeypatch.setattr(evaluation, "preflight_run", reject)
    target = tmp_path / "not-created"
    with pytest.raises(StorageLimitError):
        run_evaluation(["exp-1111111111111111", "exp-2222222222222222"], output_dir=target)
    assert not target.exists()
